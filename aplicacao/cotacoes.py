"""Retrato pontual para estudos locais. Todos os relógios são UTC.

O preço vem do último negócio ou da última observação comunicada pela fonte.
O relógio da máquina jamais substitui o da fonte. A mesa valida a idade de
`instante` a cada etapa. As URLs são públicas e fixas, sem contas ou ordens.

Referências
https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html
https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-ticker
https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles
"""

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from statistics import median
from threading import Lock
from time import monotonic, sleep, time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

# A classe dos ETFs segue a sessão e o dimensionamento por cota nos EUA.
# Seguir um ETF não equivale a observar um contrato futuro ou o preço à vista.
_ATIVOS = {
    **{
        s: ("acao_br", "BRL", "EQUITY", "Ação B3")
        for s in ("PETR4.SA", "VALE3.SA", "ITUB4.SA", "BBAS3.SA")
    },
    **{s: ("acao_us", "USD", "EQUITY", "Ação EUA") for s in ("AAPL", "MSFT", "NVDA", "TSLA")},
    "GLD": ("acao_us", "USD", "ETF", "ETF de ouro (proxy)"),
    "USO": ("acao_us", "USD", "ETF", "ETF de petróleo (proxy)"),
    **{
        s: ("cripto", "USD", "SPOT", "Cripto à vista na Coinbase")
        for s in ("BTC-USD", "ETH-USD", "SOL-USD")
    },
    "EURUSD=X": ("forex", "USD", "CURRENCY", "EUR/USD indicativo"),
    "GBPUSD=X": ("forex", "USD", "CURRENCY", "GBP/USD indicativo"),
    "BRL=X": ("forex", "BRL", "CURRENCY", "USD/BRL indicativo"),
    "GC=F": ("commodity", "USD", "FUTURE", "Futuro de ouro (série contínua indicativa)"),
    "CL=F": ("commodity", "USD", "FUTURE", "Futuro de petróleo WTI (série contínua indicativa)"),
}
UNIVERSO = list(_ATIVOS)
REFERENCIAS = {
    "SPY": ("acao_us", "USD", "ETF", "S&P 500 · ETF"),
    "QQQ": ("acao_us", "USD", "ETF", "Nasdaq-100 · ETF"),
    "BOVA11.SA": ("acao_br", "BRL", "EQUITY", "Ibovespa · ETF"),
    "^VIX": ("indice", "USD", "INDEX", "Volatilidade implícita · pontos"),
    "^TNX": ("indice", "USD", "INDEX", "Treasury de 10 anos · rendimento"),
    "DX-Y.NYB": ("indice", "USD", "INDEX", "Dólar global · índice"),
    "TLT": ("acao_us", "USD", "ETF", "Treasuries longos · ETF"),
    "SHY": ("acao_us", "USD", "ETF", "Treasuries curtos · ETF"),
}
_ATIVOS.update(REFERENCIAS)


def _registrar_universo():
    """Um arquivo local de símbolos, sem aceitar URLs, credenciais ou parâmetros de consulta."""
    config = json.loads(Path(__file__).with_name("universo.json").read_text(encoding="utf-8-sig"))
    grupos = {
        "b3": (r"[A-Z0-9]{4}\d{1,2}\.SA", ("acao_br", "BRL", "EQUITY", "Ação ou unit B3")),
        "eua": (r"[A-Z]{1,5}(?:-[AB])?", ("acao_us", "USD", "EQUITY", "Ação EUA")),
        "etf": (r"[A-Z]{2,5}", ("acao_us", "USD", "ETF", "ETF EUA")),
        "cripto": (r"[A-Z0-9]{2,10}-USD", ("cripto", "USD", "SPOT", "Cripto à vista na Coinbase")),
    }
    for grupo, (formato, linha) in grupos.items():
        nomes = config[grupo]
        if not isinstance(nomes, list) or not all(
            isinstance(s, str) and re.fullmatch(formato, s) for s in nomes
        ):
            raise ValueError(f"Lista inválida em universo.json ({grupo}).")
        if grupo == "cripto" and len(nomes) > 30:
            raise ValueError("O universo adicional de cripto aceita até 30 símbolos por coleta.")
        for s in nomes:
            _ATIVOS.setdefault(s, linha)
    if len(_ATIVOS) > 500:
        raise ValueError("Limite de 500 símbolos por coleta. Divida a lista.")
    return list(_ATIVOS)


AMPLIADO = _registrar_universo()
_LOCK = Lock()
_PROXIMA = {}


def _ritmo(url):
    """Limite compartilhado por todos os coletores, inclusive durante recuperação."""
    host = url.split("/", 3)[2]
    intervalo = 0.14 if host == "api.exchange.coinbase.com" else 0.115
    with _LOCK:
        agora = monotonic()
        vez = max(agora, _PROXIMA.get(host, 0))
        _PROXIMA[host] = vez + intervalo
    if vez > agora:
        sleep(vez - agora)


class _SemRedirecionamento(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _ler(url):
    _ritmo(url)
    pedido = Request(url, headers={"User-Agent": "Mesa-Pesquisa/4.0", "Accept": "application/json"})
    with build_opener(_SemRedirecionamento).open(pedido, timeout=6) as resposta:
        dados = resposta.read(2_000_001)
        if len(dados) > 2_000_000:
            raise ValueError
        return json.loads(dados)


def _iso(segundos):
    return datetime.fromtimestamp(segundos, UTC).isoformat().replace("+00:00", "Z")


def _positivo(valor):
    if isinstance(valor, bool):
        raise ValueError
    x = float(valor)
    if not math.isfinite(x) or not 1e-12 <= x < 1e15:
        raise ValueError
    return x


def _inicial(simbolo):
    classe, moeda, _, instrumento = _ATIVOS[simbolo]
    if classe == "cripto":
        base = "https://api.exchange.coinbase.com/products/" + simbolo
        fonte, url, candles = (
            "Coinbase Exchange",
            base + "/ticker",
            base + "/candles?granularity=300",
        )
    else:
        fonte = "Yahoo Finance"
        simbolo_url = quote(simbolo, safe="-=.")
        janela = "5d" if simbolo in REFERENCIAS else "1d"
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{simbolo_url}?range={janela}&interval=5m&includePrePost=false"
        candles = url
    return dict(
        simbolo=simbolo,
        classe=classe,
        moeda=moeda,
        instrumento=instrumento,
        somente_referencia=simbolo in REFERENCIAS,
        proxy={"GLD": "ouro", "USO": "petróleo"}.get(simbolo),
        fonte=fonte,
        via="REST",
        recebido_em=None,
        url=url,
        url_candles=candles,
        erro="",
        aviso="",
        sessao="indisponivel",
        inicio_sessao=None,
        fim_sessao=None,
        preco=None,
        instante=None,
        bid=None,
        ask=None,
        fim_5m=None,
        barras=0,
        serie_5m=[],
        ohlcv_5m=[],
        parcial_5m=None,
        variacao_15m_pct=None,
        variacao_60m_pct=None,
        min_20=None,
        max_20=None,
        volume_relativo=None,
        atr_14=None,
    )


def _coinbase(d):
    # Historicamente a Coinbase pode omitir períodos sem negócio. Só usamos
    # barras consecutivas, confirmadas pelo horário da última negociação.
    from fluxo4 import aplicar_fluxo

    if not aplicar_fluxo(d, time()):
        ticker = _ler(d["url"])
        t = datetime.fromisoformat(ticker["time"])
        if t.tzinfo is None:
            raise ValueError
        bid, ask = _positivo(ticker["bid"]), _positivo(ticker["ask"])
        if bid > ask:
            raise ValueError
        d.update(
            instante=_iso(t.timestamp()),
            recebido_em=_iso(time()),
            preco=_positivo(ticker["price"]),
            bid=bid,
            ask=ask,
        )
    ts = datetime.fromisoformat(d["instante"]).timestamp()
    d.update(
        sessao="continua",
        inicio_sessao=_iso(ts // 86400 * 86400),
    )
    # Sem a janela explícita, uma resposta em cache pode congelar a última
    # vela enquanto o ticker já avançou. Ancore a consulta no mesmo negócio.
    d["url_candles"] += f"&start={_iso(int(ts) - 7200)}&end={_iso(int(ts))}"
    candles = _ler(d["url_candles"])
    return ts, 0, ((t, o, h, minima, c, v) for t, minima, h, o, c, v in candles)


def _yahoo(d):
    dados = _ler(d["url"])["chart"]
    d["recebido_em"] = _iso(time())
    if dados.get("error"):
        raise ValueError
    serie = dados["result"][0]
    meta = serie["meta"]
    s = d["simbolo"]
    if (
        meta["symbol"] != s
        or meta["currency"] != d["moeda"]
        or meta["instrumentType"] != _ATIVOS[s][2]
        or meta["dataGranularity"] != "5m"
    ):
        raise ValueError
    # previousClose é da sessão anterior. chartPreviousClose se refere ao
    # início da janela consultada e só equivale ao diário na janela de um dia.
    fechamentos = [meta.get("previousClose")]
    if "range=1d&" in d["url"]:
        fechamentos.append(meta.get("chartPreviousClose"))
    for fechamento in fechamentos:
        if type(fechamento) in (float, int) and 0 < fechamento < 1e14:
            d["fechamento_anterior"] = fechamento
            break
    ts = _positivo(meta["regularMarketTime"])
    janela = meta["currentTradingPeriod"]["regular"]
    inicio, fim = _positivo(janela["start"]), _positivo(janela["end"])
    if not inicio < fim <= inicio + 86400:
        raise ValueError
    aberta = inicio <= time() < fim
    d.update(
        preco=_positivo(meta["regularMarketPrice"]),
        instante=_iso(ts),
        sessao="regular" if aberta else "fora",
        inicio_sessao=_iso(inicio),
        fim_sessao=_iso(fim),
    )
    if not aberta:
        d["erro"] = "Fora da sessão informada pela fonte."
    elif not inicio <= ts < fim:
        d["erro"] = "Preço fora da sessão vigente."
    if d["classe"] in {"forex", "commodity"}:
        # A janela diária de publicação do provedor pode atravessar feriados.
        d["aviso"] = "Janela indicativa da fonte. Verifique o calendário do mercado."
    if d["erro"]:
        return ts, inicio, ()
    q = serie["indicators"]["quote"][0]
    tempos = serie["timestamp"]
    colunas = (
        tempos,
        q["open"],
        q["high"],
        q["low"],
        q["close"],
        q.get("volume") or [None] * len(tempos),
    )
    if any(len(col) != len(tempos) for col in colunas):
        raise ValueError
    return ts, inicio, zip(*colunas, strict=False)


def _parcial(linhas, preco):
    """Aceita só uma barra OHLC válida cujo intervalo contenha a cotação."""
    if len(linhas) != 1:
        return None
    try:
        o, h, minima, c = (round(_positivo(x), 7) for x in linhas[0][:4])
    except (TypeError, ValueError, OverflowError):
        return None
    if 0 < minima <= min(o, c, preco) <= max(o, c, preco) <= h:
        return [o, h, minima, c]
    return None


def _resumir(d, ts, inicio, velas):
    """Calcula com até 21 velas consecutivas de 5min, excluindo a aberta.

    `fim_5m` marca o fim da última vela. `ohlcv_5m` traz até quatro exemplares
    em ordem cronológica. `serie_5m` permite a conferência posterior com
    todas as velas utilizadas. As variações usam fechamentos. Os extremos e a
    mediana de volume usam as 20 velas anteriores à última. ATR simples.
    `parcial_5m` é o OHLC provisório da vela iniciada em `fim_5m`, apenas
    para verificação de possível toque de níveis. Nenhum indicador a utiliza.
    """
    # Pequena diferença entre relógios. A marca da fonte permanece intacta.
    adiantamento = ts - time()
    if 0 < adiantamento <= 3:
        sleep(adiantamento)
    if ts > time():
        d["erro"] = "Horário futuro na cotação."
        return
    fim = int(ts // 300) * 300
    por_tempo = {}
    parciais = []
    for instante, *dados in velas:
        if type(instante) is int and instante == fim:
            parciais.append(dados)
            continue
        if (
            type(instante) is not int
            or instante % 300
            or not max(inicio, fim - 21 * 300) <= instante < fim
        ):
            continue
        if instante in por_tempo:
            raise ValueError
        por_tempo[instante] = dados
    barras = []
    for t in range(fim - 300, fim - 22 * 300, -300):
        if t not in por_tempo or None in por_tempo[t][:4]:
            break
        *ohlc, v = por_tempo[t]
        o, h, minima, c = map(_positivo, ohlc)
        if not minima <= min(o, c) <= max(o, c) <= h:
            raise ValueError
        if d["classe"] == "forex" or v is None:
            v = None
        elif v != 0 or isinstance(v, bool):
            v = _positivo(v)
        barras.append([o, h, minima, c, v])
    barras.reverse()
    n = d["barras"] = len(barras)
    if n:
        d["fim_5m"] = _iso(fim)
        d["serie_5m"] = [[round(x, 7) if x is not None else None for x in b] for b in barras]
        d["ohlcv_5m"] = d["serie_5m"][-4:]
    if n < 4:
        d["erro"] = d["erro"] or "Menos de quatro velas fechadas consecutivas na sessão."
        return
    if not d["erro"] and fim <= time() < fim + 300:
        d["parcial_5m"] = _parcial(parciais, d["preco"])
    for k in (3, 12):
        if n >= k + 1:
            d[f"variacao_{5 * k}m_pct"] = round(100 * (barras[-1][3] / barras[-1 - k][3] - 1), 5)
    if n >= 15:
        tr = [
            max(b[1], a[3]) - min(b[2], a[3])
            for a, b in zip(barras[-15:], barras[-14:], strict=False)
        ]
        d["atr_14"] = round(sum(tr) / 14, 8)
    if n == 21:
        anteriores = barras[:-1]
        d["min_20"] = round(min(b[2] for b in anteriores), 7)
        d["max_20"] = round(max(b[1] for b in anteriores), 7)
        if all(b[4] is not None for b in barras):
            base = median(b[4] for b in anteriores)
            if base > 0:
                d["volume_relativo"] = round(barras[-1][4] / base, 3)
    if d["volume_relativo"] is None:
        d["aviso"] = (d["aviso"] + " Volume relativo indisponível.").strip()


def _coletar_um(simbolo):
    d = _inicial(simbolo)
    try:
        import mt5xp

        if d["classe"] == "acao_br" and mt5xp.ativo():
            d = mt5xp.retrato(simbolo)
            if not d:
                d = _inicial(simbolo)
                d.update(fonte="XP MT5", erro="Terminal XP sem leitura.")
        else:
            ler = _coinbase if d["classe"] == "cripto" else _yahoo
            _resumir(d, *ler(d))
    except HTTPError as e:
        d["erro"] = f"Fonte indisponível (HTTP {e.code})."
        e.close()
    except (URLError, OSError, HTTPException):
        d["erro"] = "Fonte inacessível ou tempo esgotado."
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        d["erro"] = "Resposta incompleta ou inconsistente da fonte."
    if d["somente_referencia"]:
        d.setdefault("erro_referencia", d["erro"])
        d["erro"] = d["erro"] or "Referência de mercado. Não elegível a operação."
    return d


def coletar(simbolos=None, progresso=None):
    """Consulta o universo ou um subconjunto. Sempre confira `erro` e `instante`."""
    if isinstance(simbolos, str):
        simbolos = [simbolos]
    lista = list(dict.fromkeys(UNIVERSO if simbolos is None else simbolos))
    if any(s not in _ATIVOS for s in lista):
        raise ValueError("Símbolo fora do universo da mesa.")
    from fluxo4 import iniciar

    iniciar(lista)
    with ThreadPoolExecutor(max_workers=8) as pool:
        # Em consulta ampla, deixar os pares contínuos para o fim evita que
        # envelheçam enquanto são baixadas as séries das bolsas.
        ordem = (
            sorted(lista, key=lambda s: _ATIVOS[s][0] in ("cripto", "forex"))
            if len(lista) > 60
            else lista
        )
        tarefas = {pool.submit(copy_context().run, _coletar_um, s): s for s in ordem}
        resultados = {}
        for futuro in as_completed(tarefas):
            s = tarefas[futuro]
            resultados[s] = futuro.result()
            if progresso:
                progresso(len(resultados), len(lista), s)
    return {s: resultados[s] for s in lista}
