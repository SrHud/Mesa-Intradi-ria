"""Leitura pública de posicionamento. Toda medida conserva a data da fonte.

Importação complementar opcional em dados/sentimento.csv. Use UTF-8, vírgula,
ponto decimal e o cabeçalho exato simbolo,tipo,valor,instante,url
Use símbolo do universo (incluindo .SA). Para a B3 informe emprestimo em
ações inteiras ou taxa_aluguel em % a.a., carimbo ISO 8601 com fuso de até
7 dias. Para ações B3 e EUA admite-se iv_30d em pontos, até 24 horas.
A URL HTTPS da fonte deve ser pública no domínio b3.com.br ou cboe.com,
sem parâmetros de consulta. Os valores importados nunca são tratados como
comprovação independente. A mesa não faz acesso a nenhuma URL do CSV.

https://developer.finra.org/docs
https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-trades
https://docs.kraken.com/exchange/guides/general/historical-data
https://www.cboe.com/us/indices/indicesproducts
"""

import csv
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

import cotacoes as c

CSV = Path(__file__).with_name("dados") / "sentimento.csv"
_FINRA = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
_VOL = {
    "AAPL": "VXAPL",
    "IBM": "VXIBM",
    "GS": "VXGS",
    "AMZN": "VXAZN",
    "GOOGL": "VXGOG",
    "GLD": "GVZ",
    "USO": "OVX",
    "SLV": "VXSLV",
    "GDX": "VXGDX",
    "EEM": "VXEEM",
    "EWZ": "VXEWZ",
    "EFA": "VXEFA",
    "HYG": "VXHYG",
    "LQD": "VXLQD",
    "FXI": "VXFXI",
    "SMH": "VXSMH",
}
_FALHAS = (
    OSError,
    HTTPException,
    KeyError,
    TypeError,
    ValueError,
    ArithmeticError,
    AttributeError,
    IndexError,
    csv.Error,
    RecursionError,
)


def _momento(s):
    t = datetime.fromisoformat(s)
    if not t.tzinfo:
        raise ValueError("Data sem fuso.")
    return t.astimezone(UTC)


def _medida(s, origem, tipo, url, instante, v, unidade, fato, ref=None, local=False):
    if not math.isfinite(v) or v < 0 or v > 1e14:
        raise ValueError("Métrica fora da faixa.")
    return dict(
        simbolo=s,
        origem=origem,
        tipo=tipo,
        url=url,
        instante=instante.isoformat() if instante else None,
        referencia=(ref or instante.date()).isoformat(),
        consultado_em=datetime.now(UTC).isoformat(),
        valor=v,
        unidade=unidade,
        fato=fato,
        local=local,
    )


def _consultar_finra(s, agora):
    # POST apenas de consulta, com retorno filtrado no próprio provedor.
    filtros = [
        dict(compareType="equal", fieldName="symbolCode", fieldValue=s),
        dict(
            compareType="greater",
            fieldName="settlementDate",
            fieldValue=(agora.date() - timedelta(days=36)).isoformat(),
        ),
    ]
    c._ritmo(_FINRA)
    req = Request(
        _FINRA,
        data=json.dumps(dict(compareFilters=filtros, limit=6)).encode(),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Mesa-Pesquisa/3.0",
        },
    )
    with build_opener(c._SemRedirecionamento).open(req, timeout=5) as res:
        bruto = res.read(32001)
        if len(bruto) > 32000:
            raise ValueError("Resposta excessiva.")
    return json.loads(bruto)


def _finra(s, agora):
    linhas = _consultar_finra(s, agora)
    candidatas = []
    for linha in linhas:
        if linha.get("symbolCode") != s:
            continue
        ref = date.fromisoformat(linha["settlementDate"])
        if not 0 <= (agora.date() - ref).days <= 35:
            continue
        saldo = linha["currentShortPositionQuantity"]
        if type(saldo) is int and saldo >= 0:
            candidatas.append((ref, saldo, linha))
    if not candidatas:
        return []
    ref, saldo, linha = max(candidatas, key=lambda x: x[0])
    if sum(dt == ref for dt, _, _ in candidatas) != 1:
        return []
    txt = f"{s} · FINRA · posição vendida em {ref} de {saldo} ações. Saldo defasado, sem horário de publicação."
    item = _medida(s, "FINRA", "short_interest", _FINRA, None, saldo, "ações", txt, ref)
    for k, novo in (
        ("previousShortPositionQuantity", "saldo_anterior"),
        ("daysToCoverQuantity", "dias_para_cobrir"),
    ):
        v = linha.get(k)
        if type(v) in (int, float) and 0 <= v < 1e14:
            item[novo] = v
    item["revisado"] = linha.get("revisionFlag") == "R"
    item["desdobramento"] = linha.get("stockSplitFlag") == "S"
    return [item]


def _vol(s, agora):
    idx = _VOL[s]
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/%5E{idx}?range=1mo&interval=1d&includePrePost=false"
    meta = c._ler(url)["chart"]["result"][0]["meta"]
    if meta.get("symbol") != "^" + idx or meta.get("instrumentType") != "INDEX":
        return []
    t = datetime.fromtimestamp(meta["regularMarketTime"], UTC)
    if not 0 <= (agora - t).total_seconds() <= 7 * 86400:
        return []
    valor = c._positivo(meta["regularMarketPrice"])
    txt = f"{s} · índice de volatilidade Cboe {idx} via Yahoo em {t.isoformat()} · {valor:g} pontos. Contexto de opções."
    return [_medida(s, "Cboe via Yahoo", "iv_30d", url, t, valor, "pontos", txt)]


def _dvol(s, agora):
    ativo = s.split("-")[0]
    final = int(agora.timestamp() // 60) * 60000
    url = (
        "https://www.deribit.com/api/v2/public/get_volatility_index_data"
        f"?currency={ativo}&resolution=60&start_timestamp={final - 600000}&end_timestamp={final}"
    )
    linhas = c._ler(url)["result"]["data"]
    fechadas = [x for x in linhas if x[0] == final - 60000]
    if len(fechadas) != 1:
        return []
    v = c._positivo(fechadas[0][4])
    t = datetime.fromtimestamp(final / 1000, UTC)
    txt = f"{s} · índice DVOL da Deribit em {t.isoformat()} · {v:g} pontos, janela de 1 min encerrada."
    return [_medida(s, "Deribit", "iv_30d", url, t, v, "pontos", txt)]


def _coinbase(s, agora):
    url = f"https://api.exchange.coinbase.com/products/{s}/trades?limit=100"
    amostra = {}
    for row in c._ler(url):
        t = _momento(row["time"])
        if not 0 <= (agora - t).total_seconds() <= 90 or row.get("side") not in ("buy", "sell"):
            continue
        # A Coinbase identifica o lado PASSIVO. Um vendedor passivo implica agressão compradora.
        amostra[row["trade_id"]] = (
            t,
            c._positivo(row["price"]),
            c._positivo(row["size"]),
            row["side"] == "sell",
        )
    if not amostra:
        return []
    t, preco, _, _ = max(amostra.values(), key=lambda x: x[0])
    txt = f"{s} · Coinbase · negócio em {t.isoformat()} a {preco:g} USD."
    out = [_medida(s, "Coinbase", "spot_usd", url, t, preco, "USD", txt)]
    if len(amostra) >= 10:
        total = sum(p * q for _, p, q, _ in amostra.values())
        agressao = round(100 * sum(p * q for _, p, q, b in amostra.values() if b) / total, 3)
        txt = (
            f"{s} · {agressao:g}% do volume em USD com agressão compradora em {len(amostra)} "
            f"negócios recentes da Coinbase até {t.isoformat()}. Amostra de até 90 segundos."
        )
        item = _medida(s, "Coinbase", "agressao_spot", url, t, agressao, "% em USD", txt)
        item.update(n=len(amostra), inicio=min(x[0] for x in amostra.values()).isoformat())
        out.insert(0, item)
    return out


def _kraken(s, agora):
    par = s.split("-")[0] + "USD"
    par = {"BTCUSD": "XBTUSD", "DOGEUSD": "XDGUSD"}.get(par, par)
    url = f"https://api.kraken.com/0/public/Trades?pair={par}&count=100"
    resp = c._ler(url)
    if resp.get("error"):
        return []
    chaves = set(resp["result"]) - {"last"}
    if len(chaves) != 1 or not chaves <= {par, "X" + par[:-3] + "ZUSD", par[:-3] + "ZUSD"}:
        return []
    linhas = resp["result"][chaves.pop()]
    transacoes = [(x[2], x[0]) for x in linhas if 0 <= agora.timestamp() - x[2] <= 90]
    if not transacoes:
        return []
    ts, raw = max(transacoes, key=lambda x: x[0])
    t = datetime.fromtimestamp(ts, UTC)
    preco = c._positivo(raw)
    txt = f"{s} · Kraken · negócio em {t.isoformat()} a {preco:g} USD."
    return [_medida(s, "Kraken", "spot_usd", url, t, preco, "USD", txt)]


def _importar(ativos, agora):
    if not CSV.is_file():
        return []
    if CSV.is_symlink() or CSV.stat().st_size > 512000:
        raise ValueError("Arquivo inválido.")
    aceitas = {}
    with CSV.open("r", encoding="utf-8-sig", newline="") as arq:
        leitor = csv.DictReader(arq)
        if leitor.fieldnames != ["simbolo", "tipo", "valor", "instante", "url"]:
            raise ValueError("Cabeçalho inválido.")
        for linha in leitor:
            s, k, url = linha["simbolo"], linha["tipo"], linha["url"]
            if s not in ativos:
                continue
            br = s.endswith(".SA")
            if (not br and c._ATIVOS[s][0] != "acao_us") or (not br and k != "iv_30d"):
                raise ValueError("Classe incompatível.")
            dominio = "b3.com.br" if br else "cboe.com"
            parsed = urlsplit(url)
            host = parsed.hostname or ""
            if (
                parsed.scheme != "https"
                or not (host == dominio or host.endswith("." + dominio))
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
                or "@" in parsed.netloc
                or parsed.port not in (None, 443)
                or not parsed.path.strip("/")
                or "\\" in url
                or any(x.isspace() for x in url)
            ):
                raise ValueError("Origem inválida.")
            t = _momento(linha["instante"])
            v = float(linha["valor"])
            unidade = {"emprestimo": "ações", "taxa_aluguel": "% a.a.", "iv_30d": "pontos"}[k]
            if (k == "emprestimo" and not v.is_integer()) or (k != "emprestimo" and v > 10000):
                raise ValueError("Unidade inválida.")
            if not 0 <= (agora - t).total_seconds() <= (1 if k == "iv_30d" else 7) * 86400:
                continue
            txt = f"{s} · {k} registrado em arquivo local em {t.isoformat()} · {v:g} {unidade}. Conteúdo sem validação externa."
            registro = _medida(s, "B3" if br else "Cboe", k, url, t, v, unidade, txt, local=True)
            anterior = aceitas.get((s, k))
            if anterior and _momento(anterior["instante"]) == t and anterior["valor"] != v:
                raise ValueError("Registros conflitantes.")
            if not anterior or _momento(anterior["instante"]) < t:
                aceitas[s, k] = registro
    return list(aceitas.values())


# https://publicreporting.cftc.gov/stories/s/TFF-Futures/98ig-3k9y/
# https://publicreporting.cftc.gov/stories/s/ubmb-6exi
_TFF = {
    "EURUSD=X": ("099741", "EURO FX"),
    "GBPUSD=X": ("096742", "BRITISH POUND"),
    "BRL=X": ("102741", "BRAZILIAN REAL"),
}
_DESAGREGADO = {"GLD": ("088691", "GOLD"), "USO": ("067651", "WTI-PHYSICAL")}


def _cot(agora, financeiro):
    """Uma consulta de estoque por categoria. Compara categorias reportadas, sem inferir intenção."""
    if financeiro:
        tipo, contratos = "gpe5-46if", _TFF
        segmentos = {
            "fundos": ("asset_mgr_positions_long", "asset_mgr_positions_short"),
            "alavancados": ("lev_money_positions_long", "lev_money_positions_short"),
            "nao_reportaveis": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
        }
        foco = "alavancados"
    else:
        tipo, contratos = "72hh-3qpy", _DESAGREGADO
        segmentos = {
            "gestores": ("m_money_positions_long_all", "m_money_positions_short_all"),
            "produtores": ("prod_merc_positions_long", "prod_merc_positions_short"),
            "nao_reportaveis": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
        }
        foco = "gestores"
    codigos = ",".join(repr(par[0]) for par in contratos.values())
    params = {
        "$where": f"cftc_contract_market_code IN ({codigos})",
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": 12,
    }
    url = f"https://publicreporting.cftc.gov/resource/{tipo}.json?" + urlencode(params)
    linhas = c._ler(url)
    registros = {}
    for s, (codigo, nome) in contratos.items():
        por_data = {}
        for row in linhas:
            if row["cftc_contract_market_code"] != codigo or row["contract_market_name"] != nome:
                continue
            ref = date.fromisoformat(row["report_date_as_yyyy_mm_dd"][:10])
            if not 0 <= (agora.date() - ref).days <= 14:
                continue
            if ref in por_data:
                por_data[ref] = None
                continue
            totais = {}
            for grupo, (chave_l, chave_s) in segmentos.items():
                if chave_l in row and chave_s in row:
                    longo, curto = int(row[chave_l]), int(row[chave_s])
                    if 0 <= longo < 1e14 and 0 <= curto < 1e14:
                        totais[grupo] = longo - curto
            por_data[ref] = totais
        if not por_data:
            continue
        ref = max(por_data)
        saldo = por_data[ref]
        if not saldo or foco not in saldo:
            continue
        obs = " Sentido invertido em relação a USD/BRL." if s == "BRL=X" else ""
        fato = (
            f"{s} · CFTC · futuro {nome} ({codigo}) em {ref} · saldo líquido de {foco} "
            f"{saldo[foco]:+d} contratos. Proxy defasada, sem evidência de fluxo intradiário." + obs
        )
        m = _medida(
            s,
            "CFTC",
            "cot_futuros",
            url,
            None,
            abs(saldo[foco]),
            "contratos líquidos em módulo",
            fato,
            ref,
        )
        m.update(saldos_liquidos=saldo, contrato=codigo, mercado=nome, segmento=foco)
        datas = sorted(por_data)
        if len(datas) > 1 and foco in (por_data[datas[-2]] or {}):
            m.update(
                referencia_anterior=str(datas[-2]),
                variacao_contratos=saldo[foco] - por_data[datas[-2]][foco],
            )
        registros[s] = m
    return registros


def classificar(d, agora):
    """Só negócios observados no prazo são marcados como pressão imediata."""
    categorias = set()
    for m in d["medidas"]:
        t = _momento(m["instante"]) if m.get("instante") else None
        idade = (agora - t).total_seconds() if t else None
        m["idade_s"] = int(idade) if idade is not None else None
        if m["local"]:
            classe = "Arquivo local"
        elif m["tipo"] in ("short_interest", "cot_futuros"):
            classe = "Posição defasada"
        elif m["tipo"] == "iv_30d":
            classe = "Volatilidade implícita"
        elif idade is None or not 0 <= idade <= 90:
            classe = "Leitura fora da janela"
        elif m["tipo"] == "agressao_spot":
            classe = "Fluxo imediato"
        else:
            classe = "Preço de referência"
        m["natureza"] = classe
        categorias.add(classe)
    d["cobertura"] = " · ".join(sorted(categorias)) or "Sem cobertura adicional"
    aviso = "Estoque reportado pode incluir proteção. Confirme a leitura com dados intradiários."
    if "Posição defasada" in categorias and aviso not in d.setdefault("avisos", []):
        d["avisos"].append(aviso)
    if "Leitura fora da janela" in categorias:
        d["diferenca_spot_pct"] = None


def extras(simbolos, agora):
    """Traz evidências contemporâneas no início da rodada, nunca para retroteste histórico."""
    if not isinstance(agora, datetime) or not agora.tzinfo:
        raise ValueError("A consulta requer data e hora com fuso.")
    agora = agora.astimezone(UTC)
    simbolos = list(dict.fromkeys(simbolos))
    if any(s not in c._ATIVOS for s in simbolos):
        return {}
    ativos = {
        s: dict(medidas=[], avisos=[], diferenca_spot_pct=None)
        for s in simbolos
        if s in c._ATIVOS
        and s not in c.REFERENCIAS
        and c._ATIVOS[s][0] in ("acao_br", "acao_us", "cripto", "forex")
    }
    if not ativos:
        return {}
    if abs((datetime.now(UTC) - agora).total_seconds()) > 300:
        return {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        chamadas = []
        relatorios = {
            pool.submit(_cot, agora, financeiro): ativos.keys() & mapa.keys()
            for financeiro, mapa in ((True, _TFF), (False, _DESAGREGADO))
            if ativos.keys() & mapa.keys()
        }
        for s in ativos:
            cls = c._ATIVOS[s][0]
            fontes = []
            if cls == "cripto":
                fontes = [_coinbase, _kraken]
                if s in ("BTC-USD", "ETH-USD"):
                    fontes.append(_dvol)
            if cls == "acao_us":
                fontes = [_finra] + ([_vol] if s in _VOL else [])
            for fn in fontes:
                chamadas.append((s, pool.submit(fn, s, agora)))
        for s, chamada in chamadas:
            try:
                ativos[s]["medidas"].extend(chamada.result())
            except _FALHAS:
                ativos[s]["avisos"].append("Fonte complementar sem resposta verificável.")
        for chamada, grupo in relatorios.items():
            try:
                registros = chamada.result()
            except _FALHAS:
                registros = {}
            for s in grupo:
                if s in registros:
                    ativos[s]["medidas"].append(registros[s])
                else:
                    ativos[s]["avisos"].append("Sem posição recente confirmada na CFTC.")
    try:
        for item in _importar(ativos, agora):
            ativos[item["simbolo"]]["medidas"].append(item)
    except _FALHAS:
        for d in ativos.values():
            d["avisos"].append("Arquivo de sentimento inválido. Dados locais descartados.")
    for s, d in ativos.items():
        if not d["medidas"]:
            d["avisos"].append("Sem medida complementar verificável.")
        if c._ATIVOS[s][0] == "cripto":
            spot = {i["origem"]: i for i in d["medidas"] if i["tipo"] == "spot_usd"}
            if (
                "Kraken" in spot
                and "Coinbase" in spot
                and abs(
                    (
                        _momento(spot["Kraken"]["instante"]) - _momento(spot["Coinbase"]["instante"])
                    ).total_seconds()
                )
                <= 15
            ):
                d["diferenca_spot_pct"] = round(
                    100 * (spot["Kraken"]["valor"] / spot["Coinbase"]["valor"] - 1), 5
                )
            else:
                d["avisos"].append("Sem preços comparáveis da Kraken e da Coinbase em até 15 s.")
        classificar(d, datetime.now(UTC))
    return ativos
