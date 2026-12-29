"""Triagem observacional da Mesa V6. As velas fechadas começam no timestamp em UTC.

As anomalias são descritores de mercado, não probabilidades. As classificações
usam somente observações disponíveis até o instante atribuído a cada ativo.
Referências públicas dos provedores:
https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles
https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book
https://docs.kraken.com/api-reference/market-data/get-tickers
https://docs.kraken.com/api-reference/analytics/market-analytics
"""

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from functools import lru_cache
from http.client import HTTPException
from math import ceil, isfinite, log2
from statistics import fmean, median, pstdev
from time import sleep, time
from urllib.error import HTTPError
from urllib.parse import quote

import cotacoes as c
import series5
from contexto3 import locais
from contexto3 import selecionar as selecionar

_KRAKEN = "https://futures.kraken.com"
_TICKERS = _KRAKEN + "/derivatives/api/v3/tickers"
_FALHAS = (
    OSError,
    HTTPException,
    KeyError,
    ValueError,
    TypeError,
    IndexError,
    AttributeError,
    ArithmeticError,
    RecursionError,
)
_ANALITICAS = ("open-interest", "long-short-ratio", "liquidation-volume", "aggressor-differential")


def _ts(valor):
    try:
        dt = valor if isinstance(valor, datetime) else datetime.fromisoformat(valor)
        return int(dt.timestamp()) if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _sincronizar(respostas):
    """Espere diferenças pequenas entre relógios sem jamais reescrever a hora da fonte."""
    agora = time()
    espera = 0
    for url, resp in respostas.items():
        if not (url == _TICKERS or "/book?" in url) or not isinstance(resp, dict):
            continue
        try:
            instante = datetime.fromisoformat(resp.get("serverTime") or resp.get("time"))
            if instante.tzinfo and 0 < instante.timestamp() - agora <= 3:
                espera = max(espera, instante.timestamp() - agora)
        except _FALHAS:
            continue
    if espera > 0:
        sleep(espera)


def _pct(antes, fim):
    return round(100 * (fim / antes - 1), 5) if antes else None


def _medir(d):
    """Até 40 pontos de impulso, 30 de participação, 15 de aceleração e 15 de ruptura."""
    serie = d.get("serie_5m", [])
    resultado = dict(
        fase="Sem leitura",
        regime="Indeterminado",
        score=0.0,
        aceleracao_pp=None,
        volatilidade_5m_pct=None,
        rompimento_falso=None,
    )
    if len(serie) < 4 or d.get("erro_referencia", d.get("erro")):
        return resultado
    fechos = [v[3] for v in serie]
    retornos = [_pct(a, b) for a, b in zip(fechos, fechos[1:], strict=False)]
    if len(retornos) >= 6:
        resultado["volatilidade_5m_pct"] = round(pstdev(retornos), 5)
    amplitude = [max(b[1], a[3]) - min(b[2], a[3]) for a, b in zip(serie, serie[1:], strict=False)]
    escala = median(amplitude[:-1]) or fmean(amplitude) or fechos[-1] * 1e-5
    impulso = (fechos[-1] - fechos[-4]) / escala
    anterior = (fechos[-4] - fechos[-7]) / escala if len(serie) >= 7 else None
    if anterior is not None:
        resultado["aceleracao_pp"] = round(
            _pct(fechos[-4], fechos[-1]) - _pct(fechos[-7], fechos[-4]), 5
        )
    volume = d.get("volume_relativo")
    pico = d.get("max_20")
    piso = d.get("min_20")
    rompeu = falso = False
    if piso is not None and pico is not None:
        rompeu = not piso <= fechos[-1] <= pico
        falso = not rompeu and (serie[-1][1] > pico or serie[-1][2] < piso)
        resultado["rompimento_falso"] = falso
    pontos = min(40, 12 * abs(impulso)) + 15 * (rompeu or falso)
    if volume:
        pontos += min(30, 15 * max(0, log2(volume)))
    if anterior is not None:
        pontos += min(15, 6 * abs(impulso - anterior))
    resultado["score"] = round(pontos, 1)
    if len(serie) < 7:
        resultado["fase"] = "Início da amostra"
        return resultado
    if falso:
        fase = "Rompimento devolvido"
    elif impulso * anterior < 0 and min(abs(impulso), abs(anterior)) >= 1.15:
        fase = "Possível reversão"
    elif abs(anterior) >= 2 and abs(impulso) < 0.5 * abs(anterior):
        fase = "Possível exaustão"
    elif rompeu or abs(impulso) >= 1.8 and abs(anterior) < 1:
        fase = "Expansão"
    elif impulso * anterior > 0 and abs(impulso) >= 1:
        fase = "Continuação"
    else:
        fase = "Consolidação"
    resultado["fase"] = fase
    if len(serie) >= 13:
        recent = fmean(amplitude[-3:])
        base = median(amplitude[:-3])
        direcao = fechos[-1] - fechos[-13]
        eficiencia = abs(direcao) / (
            sum(abs(y - x) for x, y in zip(fechos[-13:], fechos[-12:], strict=False)) or 1
        )
        resultado["regime"] = (
            "Volatilidade elevada"
            if base > 0 and recent > 2.5 * base
            else "Tendência de alta"
            if eficiencia > 0.5 and direcao > 0
            else "Tendência de baixa"
            if eficiencia > 0.5
            else "Transição"
            if eficiencia > 0.25
            else "Lateral"
        )
    return resultado


def _referencia(s, d):
    if d["somente_referencia"]:
        return None
    if d["classe"] == "acao_br":
        return "BOVA11.SA"
    if d["classe"] == "acao_us":
        return (
            "QQQ"
            if s in {"AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "META", "GOOGL", "AMD", "AVGO"}
            else "SPY"
        )
    if d["classe"] == "cripto":
        return "ETH-USD" if s == "BTC-USD" else "BTC-USD"
    if d["classe"] == "forex":
        return "DX-Y.NYB"
    return None


def _util(d, agora):
    t = _ts(d.get("instante"))
    fim = _ts(d.get("fim_5m"))
    return bool(
        t
        and 0 <= agora - t <= 90
        and fim
        and fim <= t
        and 0 <= agora - fim < 300
        and not d.get("divergencia")
        and d.get("variacao_15m_pct") is not None
        and not d.get("erro_referencia", d.get("erro"))
    )


def escanear(amplo=False, progresso=None):
    """Varredura barata antes das séries longas. motor.checar ainda é obrigatório."""
    nomes = c.AMPLIADO if amplo else c.UNIVERSO + list(c.REFERENCIAS)
    return medir_mercado(c.coletar(nomes, progresso=progresso) if progresso else c.coletar(nomes))


def medir_mercado(mercado):
    agora = time()
    for s, d in mercado.items():
        d.update(_medir(d))
        d["benchmark"] = ref = _referencia(s, d)
        d["forca_relativa"] = None
        par = mercado.get(ref, {})
        if _util(d, agora) and _util(par, agora) and d["fim_5m"] == par["fim_5m"]:
            sinal = -1 if s in ("EURUSD=X", "GBPUSD=X") else 1
            d["forca_relativa"] = round(d["variacao_15m_pct"] - sinal * par["variacao_15m_pct"], 5)
            d["sentido_benchmark"] = sinal
    return mercado


def contexto(mercado):
    """Proxy intermercado, sem inferir política monetária de preços isolados."""
    agora = time()
    refs = []
    for s in c.REFERENCIAS:
        d = mercado.get(s)
        if not d:
            continue
        refs.append(
            dict(
                simbolo=s,
                instrumento=d.get("instrumento"),
                preco=d.get("preco"),
                instante=d.get("instante"),
                fim_5m=d.get("fim_5m"),
                url=d.get("url"),
                variacao_15m_pct=d.get("variacao_15m_pct"),
                disponivel=_util(d, agora),
            )
        )
    dados = {r["simbolo"]: r for r in refs if r["disponivel"]}
    principais = ("SPY", "QQQ", "^VIX")
    resultado = dict(
        regime="Indeterminado",
        referencias=refs,
        locais=locais(mercado, agora),
        detalhe="Faltam leituras recentes e simultâneas de SPY, QQQ e VIX.",
    )
    if (
        not all(s in dados for s in principais)
        or len({dados[s]["fim_5m"] for s in principais}) != 1
    ):
        return resultado
    spy, qqq, vix = (dados[s]["variacao_15m_pct"] for s in principais)
    if abs(vix) >= 5:
        regime = "Incerteza elevada"
    elif min(spy, qqq) > 0.1 and vix < -0.5:
        regime = "Apetite por risco"
    elif max(spy, qqq) < -0.1 and vix > 0.5:
        regime = "Aversão ao risco"
    elif spy * qqq < 0:
        regime = "Transição"
    else:
        regime = "Sem direção comum"
    resultado.update(
        regime=regime,
        detalhe=f"Leitura indicativa de 15 min · SPY {spy:+.2f}%, QQQ {qqq:+.2f}%, VIX {vix:+.2f}%.",
    )
    return resultado


def _barras(linhas, passo, corte, inicio=0, forex=False):
    """OHLCV de intervalos fechados e sem duplicatas. Nunca preenche buracos."""
    por_t, conflitos = {}, set()
    for linha in linhas:
        try:
            t, o, h, minima, c1, v = linha
            if (
                type(t) is not int
                or t < inicio
                or t + passo > corte
                or (passo < 86400 and t % passo)
            ):
                continue
            o, h, minima, c1 = map(c._positivo, (o, h, minima, c1))
            if not minima <= min(o, c1) <= max(o, c1) <= h:
                continue
            if forex or v is None:
                v = None
            else:
                v = 0.0 if v == 0 and not isinstance(v, bool) else c._positivo(v)
            barra = [t, o, h, minima, c1, v]
            if t in por_t and por_t[t] != barra:
                conflitos.add(t)
            por_t[t] = barra
        except (ValueError, TypeError, OverflowError):
            continue
    return [por_t[t] for t in sorted(por_t) if t not in conflitos]


def _yahoo(s, passo, inicio=None, fim=None):
    intervalo = {60: "1m", 300: "5m", 86400: "1d"}[passo]
    janela = "range=" + {60: "1d", 300: "32d", 86400: "3mo"}[passo]
    if inicio is not None:
        janela = f"period1={inicio}&period2={fim}"
    return (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + quote(s, safe="-.=")
        + f"?{janela}&interval={intervalo}&includePrePost=false"
    )


def _ler_yahoo(obj, s, passo, corte, inicio):
    serie = obj["chart"]["result"][0]
    meta = serie["meta"]
    cls, moeda, tipo, _ = c._ATIVOS[s]
    if (
        obj["chart"].get("error")
        or meta["symbol"] != s
        or meta["currency"] != moeda
        or meta["instrumentType"] != tipo
        or meta["dataGranularity"] != {60: "1m", 300: "5m", 86400: "1d"}[passo]
    ):
        raise ValueError("Identidade ou período divergente.")
    q = serie["indicators"]["quote"][0]
    tempos = serie["timestamp"]
    colunas = [
        tempos,
        q["open"],
        q["high"],
        q["low"],
        q["close"],
        q.get("volume") or [None] * len(tempos),
    ]
    if any(len(x) != len(tempos) for x in colunas):
        raise ValueError("Colunas de dados divergentes.")
    barras = _barras(zip(*colunas, strict=False), passo, corte, inicio, forex=cls == "forex")
    sessoes = {}
    if passo != 86400:
        for dia in meta.get("tradingPeriods", []):
            for parte in dia:
                a, b = parte["start"], parte["end"]
                if type(a) is int and type(b) is int and 0 < b - a <= 86400:
                    sessoes[a] = b
        if not sessoes:
            raise ValueError("Sem horários verificáveis.")
        chaves = sorted(sessoes)
        barras = [
            v
            for v in barras
            if (i := bisect_right(chaves, v[0]) - 1) >= 0 and v[0] + passo <= sessoes[chaves[i]]
        ]
    return barras, sessoes


def _coinbase(s, passo, inicio, fim):
    if not 0 < fim - inicio <= 300 * passo:
        raise ValueError("Janela Coinbase inválida.")
    return (
        f"https://api.exchange.coinbase.com/products/{s}/candles?granularity={passo}"
        + f"&start={c._iso(inicio)}&end={c._iso(fim)}"
    )


def _ler_coin(obj, passo, inicio, fim):
    return _barras(
        ((t, o, h, minima, fecho, v) for t, minima, h, o, fecho, v in obj), passo, fim, inicio
    )


def _consulta(url):
    try:
        return c._ler(url)
    except HTTPError as erro:
        erro.close()
        return None
    except _FALHAS:
        return None


@lru_cache(maxsize=384)
def _dia_anterior(url):
    """Cache em RAM de janelas históricas fechadas. Não guarda preço, book ou derivados.

    Cobre as 13 criptos da lista padrão por 20 dias + blocos concluídos de 1 min.
    O índice tem teto para o modo ampliado. Cada leitura volta a validar os candles.
    """
    valor = _consulta(url)
    if (
        not isinstance(valor, list)
        or not 1 <= len(valor) <= 300
        or any(not isinstance(b, list) or len(b) != 6 for b in valor)
    ):
        raise ValueError("Dia sem resposta.")
    return valor


def recuperar(simbolo, inicio, fim):
    """Barras completas de um minuto em [inicio,fim), UTC e sem projeção de preço."""
    if (
        simbolo not in c._ATIVOS
        or not isinstance(inicio, datetime)
        or not isinstance(fim, datetime)
    ):
        return []
    if inicio.tzinfo is None or fim.tzinfo is None:
        return []
    a = ceil(inicio.timestamp() / 60) * 60
    b = int(min(time(), fim.timestamp()) // 60) * 60
    if not 0 < b - a <= 7 * 86400:
        return []
    try:
        import mt5xp

        if c._ATIVOS[simbolo][0] == "acao_br" and mt5xp.ativo():
            return mt5xp.historico(simbolo, 60, a, b)
        if c._ATIVOS[simbolo][0] == "cripto":
            if b - a > 300 * 60:
                return []
            url = _coinbase(simbolo, 60, a, b)
            return _ler_coin(_consulta(url), 60, a, b)
        url = _yahoo(simbolo, 60, a, b)
        return _ler_yahoo(_consulta(url), simbolo, 60, b, a)[0]
    except _FALHAS:
        return []


def _agrupar(serie, sessoes, passo):
    """Alinha blocos de 5 minutos à abertura local da sessão, incluindo transições de fuso."""
    blocos = {}
    chaves = sorted(sessoes)
    for v in serie:
        i = bisect_right(chaves, v[0]) - 1
        if i < 0:
            continue
        abertura = chaves[i]
        inicio = abertura + ((v[0] - abertura) // passo) * passo
        if inicio + passo <= sessoes[abertura] and (v[0] - inicio) % 300 == 0:
            blocos.setdefault(inicio, []).append(v)
    saida = []
    for t, b in sorted(blocos.items()):
        if len(b) != passo // 300 or any(v[0] != t + i * 300 for i, v in enumerate(b)):
            continue
        vol = sum(v[5] for v in b) if all(v[5] is not None for v in b) else None
        saida.append([t, b[0][1], max(v[2] for v in b), min(v[3] for v in b), b[-1][4], vol])
    return saida


def _resumo(barras, passo):
    x = dict(
        n=len(barras),
        fim=None,
        variacao_pct=None,
        fechamento=None,
        maximo=None,
        minimo=None,
        atr_14=None,
        tendencia="Sem leitura",
    )
    if not barras:
        return x
    ultima = barras[-1]
    x.update(
        fim=c._iso(ultima[0] + passo), fechamento=ultima[4], maximo=ultima[2], minimo=ultima[3]
    )
    if len(barras) >= 2 and (ultima[0] - barras[-2][0] == passo or passo == 86400):
        x["variacao_pct"] = _pct(barras[-2][4], ultima[4])
    if len(barras) >= 15:
        tr = [
            max(a[4], b[2]) - min(a[4], b[3])
            for a, b in zip(barras[-15:], barras[-14:], strict=False)
        ]
        x["atr_14"] = round(fmean(tr), 8)
        mudanca = ultima[4] - barras[-6][4]
        x["tendencia"] = (
            "Lateral" if abs(mudanca) <= x["atr_14"] else "Alta" if mudanca > 0 else "Baixa"
        )
        x["max_14"] = max(b[2] for b in barras[-14:])
        x["min_14"] = min(b[3] for b in barras[-14:])
    return x


def _volume(serie, sessoes, corte):
    """HLC3 ponderado por volume. Perfil estima a distribuição por vela, não negócio por negócio."""
    saida = dict(vwap=None, perfil_volume=None, volume_horario=None, amostra_horario=0)
    if not serie or serie[-1][0] + 300 != corte // 300 * 300:
        return saida
    chaves = sorted(sessoes)
    i = bisect_right(chaves, serie[-1][0]) - 1
    if i < 0:
        return saida
    atual = chaves[i]
    dia = [b for b in serie if b[0] >= atual]
    deslocamento = serie[-1][0] - atual
    volume = {b[0]: b[5] for b in serie}
    ref = [
        volume[t + deslocamento]
        for t in chaves[max(0, i - 20) : i]
        if t + deslocamento + 300 <= sessoes[t] and volume.get(t + deslocamento) is not None
    ]
    saida["amostra_horario"] = len(ref)
    if len(ref) >= 5 and median(ref) > 0 and serie[-1][5] is not None:
        saida["volume_horario"] = round(serie[-1][5] / median(ref), 3)
    if any(v[5] is None or v[0] != atual + j * 300 for j, v in enumerate(dia)):
        return saida
    total = sum(v[5] for v in dia)
    if not total:
        return saida
    hlc3 = [(fmean(v[2:5]), v[5]) for v in dia]
    saida["vwap"] = round(sum(preco * q for preco, q in hlc3) / total, 8)
    lo, hi = min(v[3] for v in dia), max(v[2] for v in dia)
    if hi > lo and len(dia) >= 6:
        largura = (hi - lo) / 12
        bins = [0.0] * 12
        for preco, q in hlc3:
            bins[max(0, min(11, int((preco - lo) / largura)))] += q
        pico = bins.index(max(bins))
        saida["perfil_volume"] = dict(
            poc=round(lo + (pico + 0.5) * largura, 8),
            inicio=lo,
            largura=round(largura, 8),
            faixas_pct=[round(100 * q / total, 1) for q in bins],
            metodo="HLC3 de velas de 5 min, aproximação da sessão.",
        )
    return saida


def _finito(x):
    if isinstance(x, bool) or not isfinite(float(x)) or abs(float(x)) > 1e16:
        raise ValueError("Valor não finito.")
    return float(x)


def _livro(resp, url):
    """Profundidade dos dez melhores níveis de preço de cada lado da Coinbase."""
    dt = datetime.fromisoformat(resp["time"])
    if (
        not dt.tzinfo
        or not 0 <= time() - dt.timestamp() <= 30
        or resp.get("auction_mode") is not False
    ):
        return None
    compra, venda = [
        [(c._positivo(x[0]), c._positivo(x[1])) for x in resp[k][:10]] for k in ("bids", "asks")
    ]
    if not compra or not venda or compra[0][0] > venda[0][0]:
        return None
    if any(a[0] <= b[0] for a, b in zip(compra, compra[1:], strict=False)) or any(
        a[0] >= b[0] for a, b in zip(venda, venda[1:], strict=False)
    ):
        return None
    bid, ask = compra[0][0], venda[0][0]
    vb, va = (sum(preco * q for preco, q in lado) for lado in (compra, venda))
    return dict(
        instante=resp["time"],
        url=url,
        praca="Coinbase · à vista",
        bid=bid,
        ask=ask,
        spread_bps=round(20000 * (ask - bid) / (bid + ask), 4),
        niveis_bid=len(compra),
        niveis_ask=len(venda),
        demanda_usd=round(vb, 2),
        oferta_usd=round(va, 2),
        desequilibrio_pct=round(100 * (vb - va) / (vb + va), 3),
    )


def _perpetuo(s):
    base = s.split("-")[0]
    return "PF_" + ("XBT" if base == "BTC" else base) + "USD"


def _ticker(resp, s):
    agora = time()
    dt = datetime.fromisoformat(resp["serverTime"])
    if not dt.tzinfo or not 0 <= agora - dt.timestamp() <= 60 or resp["result"] != "success":
        return None
    for linha in resp["tickers"]:
        if (
            linha.get("symbol") == _perpetuo(s)
            and linha.get("tag") == "perpetual"
            and linha.get("suspended") is False
        ):
            return dict(
                instante=resp["serverTime"],
                url=_TICKERS,
                contrato=linha["symbol"],
                praca="Kraken · perpétuo USD",
                marca=c._positivo(linha["markPrice"]),
                indice=c._positivo(linha["indexPrice"]),
                contratos_abertos=c._positivo(linha["openInterest"]),
                funding_relativo_pct=round(_finito(linha["relativeFundingRate"]) * 100, 8),
                funding_previsto_pct=round(
                    _finito(linha["relativeFundingRatePrediction"]) * 100, 8
                ),
            )
    return None


def _posicionamento(resp, tipo, corte, url):
    bloco = resp["result"]
    timestamps = bloco["timestamp"]
    if (
        resp.get("errors")
        or len(timestamps) != len(bloco["data"])
        or len(set(timestamps)) != len(timestamps)
    ):
        return None
    por_t = dict(zip(timestamps, bloco["data"], strict=False))
    fim = corte // 300 * 300
    amostra = [por_t[t] for t in range(fim - 1800, fim, 300)]
    if tipo == "open-interest":
        valor = _pct(c._positivo(amostra[0][0]), c._positivo(amostra[-1][-1]))
        medida = "Variação de contratos em aberto em 30 min (%)"
    elif tipo == "long-short-ratio":
        valor = _finito(amostra[-1])
        medida = "Razão long/short no último intervalo de 5 min"
    elif tipo == "liquidation-volume":
        valor = round(sum(_finito(x) for x in amostra), 8)
        medida = "Volume liquidado em 30 min (unidade da fonte)"
    else:
        valor = round(sum(_finito(x) for x in amostra), 8)
        medida = "Diferencial de agressores em 30 min (unidade da fonte)"
    return dict(fim=c._iso(fim), medida=medida, valor=valor, url=url)


def _pedidos(s, corte):
    """Retorna (tipo, início, fim, URL). Nenhuma URL depende de texto da IA."""
    import mt5xp

    if c._ATIVOS[s][0] == "acao_br" and mt5xp.ativo():
        return
    if c._ATIVOS[s][0] != "cripto":
        for passo in (60, 300, 86400):
            yield passo, 0, corte, _yahoo(s, passo)
        return
    hoje = corte // 86400 * 86400
    for passo, inicio in ((60, hoje), (300, hoje - 20 * 86400), (86400, hoje - 90 * 86400)):
        limite = min(corte, hoje) if passo == 86400 else corte // passo * passo
        largura = {60: 295 * 60, 300: 86400, 86400: 90 * 86400}[passo]
        for a in range(inicio, limite, largura):
            b = min(a + largura, limite)
            yield passo, a, b, _coinbase(s, passo, a, b)
    fim = corte // 300 * 300
    for nome in _ANALITICAS:
        url = f"{_KRAKEN}/api/charts/v1/analytics/{_perpetuo(s)}/{nome}?since={fim - 1800}&interval=300&to={fim}"
        yield nome, fim - 1800, fim, url
    yield "livro", 0, corte, f"https://api.exchange.coinbase.com/products/{s}/book?level=2"
    yield "perpetuo", 0, corte, _TICKERS


def _historico_curto(d):
    fim = _ts(d.get("fim_5m"))
    serie = d.get("serie_5m", [])
    return [[fim - (len(serie) - i) * 300, *v] for i, v in enumerate(serie)] if fim else []


def _processar(s, d, pedidos, respostas):
    corte = min(_ts(d["instante"]), int(time()))
    cripto = d["classe"] == "cripto"
    series = {60: [], 300: [], 86400: []}
    fontes = []
    sessoes = {}
    extras = dict(livro=None, derivativos=None, posicionamento={})
    for tipo, a, b, url in pedidos:
        obj = respostas.get(url)
        if not obj:
            continue
        try:
            if tipo == "livro":
                extras["livro"] = _livro(obj, url)
                if not extras["livro"]:
                    continue
            elif tipo == "perpetuo":
                extras["derivativos"] = _ticker(obj, s)
                if not extras["derivativos"]:
                    continue
            elif tipo in _ANALITICAS:
                dado = _posicionamento(obj, tipo, corte, url)
                if not dado:
                    continue
                extras["posicionamento"][tipo] = dado
            else:
                if cripto:
                    barras = _ler_coin(obj, tipo, a, b)
                else:
                    barras, janelas = _ler_yahoo(obj, s, tipo, corte, 0)
                    if tipo == 300:
                        sessoes = janelas
                if not barras:
                    continue
                series[tipo].extend(barras)
            fontes.append(url)
        except _FALHAS:
            continue
    if d.get("fonte") == "XP MT5":
        import mt5xp

        series, sessoes = mt5xp.series(s, corte)
        fontes = [d.get("url_candles")]
    if cripto:
        hoje = corte // 86400 * 86400
        sessoes = {t: t + 86400 for t in range(hoje - 20 * 86400, hoje + 1, 86400)}
    # Se as consultas longa e curta divergirem, preserve apenas a leitura curta,
    # marque a divergência e não apresente a história como evidência quantitativa.
    curta = _historico_curto(d)
    por_t = {b[0]: b for b in series[300]}
    conflito = any(
        b[0] in por_t
        and any(
            abs(u - v) > max(1e-7, abs(v) * 1e-5)
            for u, v in zip(b[1:5], por_t[b[0]][1:5], strict=False)
        )
        for b in curta
    )
    if conflito:
        por_t.clear()
    por_t.update({v[0]: v for v in curta})
    serie = [por_t[t] for t in sorted(por_t)]
    tempos = {
        "1m": _resumo(series[60], 60),
        "5m": _resumo(serie, 300),
        "1d": _resumo(series[86400], 86400),
    }
    for nome, passo in (("15m", 900), ("1h", 3600), ("4h", 14400)):
        tempos[nome] = _resumo(_agrupar(serie, sessoes, passo), passo)
    avisos = []
    if conflito:
        avisos.append("Divergência OHLC entre leitura curta e longa. Série longa descartada.")
    if not series[60] or corte - series[60][-1][0] >= 120:
        avisos.append("Janela de 1 min ausente ou atrasada.")
    if len(serie) <= len(curta):
        avisos.append("Histórico ampliado de 5 min indisponível.")
    if not series[86400]:
        avisos.append("Histórico diário indisponível.")
    if cripto and not extras["livro"]:
        avisos.append("Profundidade atual da Coinbase indisponível.")
    if cripto and (not extras["derivativos"] or len(extras["posicionamento"]) < len(_ANALITICAS)):
        avisos.append("Cobertura parcial de derivativos da Kraken.")
    return dict(
        tempos=tempos,
        sessoes_5m=sorted(sessoes.items())[-40:],
        historico_5m=serie,
        historico_1m=series[60],
        fontes_radar=fontes,
        avisos_radar=avisos,
        divergencia=conflito,
        url_historico=d.get("url_candles")
        if d.get("fonte") == "XP MT5"
        else next(
            (url for tipo, a, b, url in reversed(pedidos) if tipo == 300 and url in fontes), None
        ),
        radar_em=d.get("fim_5m"),
        **_volume(serie, sessoes, corte),
        **extras,
    )


def enriquecer(mercado, simbolos, progresso=None):
    """Dados caros só para a lista priorizada. Chaves desconhecidas e bloqueadas ficam de fora."""
    trabalhos = {}
    for s in dict.fromkeys(simbolos):
        d = mercado.get(s, {})
        corte = _ts(d.get("instante"))
        if s not in c._ATIVOS or not corte or d.get("erro") or d.get("valido") is False:
            continue
        if s in c.REFERENCIAS or d.get("classe") == "commodity":
            continue
        trabalhos[s] = list(_pedidos(s, min(corte, int(time()))))
    agora = int(time())
    hoje = agora // 86400 * 86400
    respostas = {}
    paginas_cache = {}
    for s, pedidos in trabalhos.items():
        trecho = series5.paginas(s, pedidos, min(_ts(mercado[s]["instante"]), agora))
        respostas.update(trecho)
        paginas_cache[s] = len(trecho)
    with ThreadPoolExecutor(max_workers=10) as pool:
        # Intercale símbolos, reutilize a consulta única do mercado de perpétuos
        # e deixe os livros instantâneos para o fim da coleta.
        chamadas = {}
        roteiros = list(trabalhos.values())
        for etapa in ("historico", "agora"):
            for i in range(max(map(len, roteiros), default=0)):
                for lista in roteiros:
                    if i >= len(lista):
                        continue
                    tipo, a, b, url = lista[i]
                    live = tipo in ("livro", "perpetuo")
                    if live != (etapa == "agora") or url in chamadas or url in respostas:
                        continue
                    cache = a > 0 and (
                        tipo in (300, 86400)
                        and b <= hoje
                        or tipo == 60
                        and b - a == 17700
                        and b <= agora - 300
                    )
                    chamadas[url] = pool.submit(_dia_anterior if cache else _consulta, url)
        por_tarefa = {t: u for u, t in chamadas.items()}
        etiquetas = {
            url: f"{s} · {tipo // 60} min" if isinstance(tipo, int) else f"{s} · {tipo}"
            for s, itens in trabalhos.items()
            for tipo, _, _, url in itens
        }
        cache_local = sum(paginas_cache.values())
        total = len(chamadas) + int(series5.ativo())
        for tarefa in as_completed(por_tarefa):
            url = por_tarefa[tarefa]
            try:
                respostas[url] = tarefa.result()
            except _FALHAS:
                respostas[url] = None
            if progresso:
                progresso(len(respostas) - cache_local, total, etiquetas[url])
    _sincronizar(respostas)
    saidas = {s: _processar(s, mercado[s], pedidos, respostas) for s, pedidos in trabalhos.items()}
    if progresso and series5.ativo():
        progresso(len(chamadas), total, "Conferindo histórico e lacunas de um minuto")
    series5.completar(mercado, saidas, paginas_cache)
    if progresso and series5.ativo():
        pedidos = sum(x["cobertura_1m"]["pedidos"] for x in saidas.values())
        progresso(
            total, total, f"Histórico · {cache_local} páginas locais · {pedidos} buscas adicionais"
        )
    return saidas
