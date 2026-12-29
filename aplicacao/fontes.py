"""Leitura de origens primárias fixas. Nenhuma URL fornecida pela IA é requisitada."""

import base64
import csv
import html
import io
import json
import re
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache, partial
from hashlib import sha256
from math import isfinite
from ssl import SSLError
from statistics import median
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from xml.etree import ElementTree

import b3_cvm
import cotacoes as c
import politicas
from motor import BR, hora, iso

# Identificadores públicos de roteamento dos emissores do universo padrão.
# Origem do índice de referência, em 28/12/2026
# https://raw.githubusercontent.com/jadchaar/sec-cik-mapper/master/mappings/stocks/ticker_to_cik.json
# IDs não são evidência. Exigir correspondência exata com submissions da SEC a cada uso.
CIK = {
    "AA": 1675149,
    "AAL": 6201,
    "AAPL": 320193,
    "ABBV": 1551152,
    "ABNB": 1559720,
    "ABT": 1800,
    "ACN": 1467373,
    "ADBE": 796343,
    "ADI": 6281,
    "AIG": 5272,
    "AJG": 354190,
    "ALL": 899051,
    "AMAT": 6951,
    "AMD": 2488,
    "AMGN": 318154,
    "AMT": 1053507,
    "AMZN": 1018724,
    "ANET": 1596532,
    "AON": 315293,
    "APD": 2969,
    "APP": 1751008,
    "APTV": 1521332,
    "ARM": 1973239,
    "ASML": 937966,
    "AVGO": 1730168,
    "AXP": 4962,
    "BA": 12927,
    "BABA": 1577552,
    "BAC": 70858,
    "BBD": 1160330,
    "BIDU": 1329099,
    "BKNG": 1075531,
    "BKR": 1701605,
    "BLK": 2012383,
    "BMY": 14272,
    "BRK-B": 1067983,
    "BSX": 885725,
    "BX": 1393818,
    "C": 831001,
    "CAT": 18230,
    "CB": 896159,
    "CCL": 815097,
    "CEG": 1868275,
    "CI": 1739940,
    "CL": 21665,
    "CMCSA": 1166691,
    "CME": 1156375,
    "CMG": 1058090,
    "COF": 927628,
    "COIN": 1679788,
    "COP": 1163165,
    "COST": 909832,
    "CPNG": 1834584,
    "CRM": 1108524,
    "CRWD": 1535527,
    "CSCO": 858877,
    "CSX": 277948,
    "CVS": 64803,
    "CVX": 93410,
    "DAL": 27904,
    "DDOG": 1561550,
    "DE": 315189,
    "DELL": 1571996,
    "DHR": 313616,
    "DIS": 1744489,
    "DUK": 1326160,
    "EA": 712515,
    "EMR": 32604,
    "EOG": 821189,
    "EQIX": 1101239,
    "EQT": 33213,
    "ETN": 1551182,
    "F": 37996,
    "FCX": 831259,
    "FDX": 1048911,
    "GD": 40533,
    "GE": 40545,
    "GILD": 882095,
    "GM": 1467858,
    "GOOGL": 1652044,
    "GS": 886982,
    "HAL": 45012,
    "HCA": 860730,
    "HD": 354950,
    "HLT": 1585689,
    "HOG": 793952,
    "HON": 773840,
    "HOOD": 1783879,
    "IBKR": 1381197,
    "IBM": 51143,
    "ICE": 1571949,
    "INTC": 50863,
    "INTU": 896878,
    "ISRG": 1035267,
    "ITUB": 1132597,
    "JD": 1549802,
    "JNJ": 200406,
    "JPM": 19617,
    "KKR": 1404912,
    "KLAC": 319201,
    "KMB": 55785,
    "KMI": 1506307,
    "KO": 21344,
    "KR": 56873,
    "LCID": 1811210,
    "LI": 1791706,
    "LIN": 1707925,
    "LLY": 59478,
    "LMT": 936468,
    "LNG": 3570,
    "LOW": 60667,
    "LRCX": 707549,
    "LULU": 1397187,
    "MA": 1141391,
    "MAR": 1048286,
    "MCD": 63908,
    "MCK": 927653,
    "MDLZ": 1103982,
    "MDT": 1613103,
    "MELI": 1099590,
    "MET": 1099219,
    "META": 1326801,
    "MRSH": 62709,
    "MMM": 66740,
    "MO": 764180,
    "MPC": 1510295,
    "MRK": 310158,
    "MS": 895421,
    "MSFT": 789019,
    "MSTR": 1050446,
    "MU": 723125,
    "NEE": 753308,
    "NEM": 1164727,
    "NET": 1477333,
    "NFLX": 1065280,
    "NIO": 1736541,
    "NKE": 320187,
    "NOC": 1133421,
    "NOW": 1373715,
    "NSC": 702165,
    "NU": 1691493,
    "NUE": 73309,
    "NVDA": 1045810,
    "O": 726728,
    "ON": 1097864,
    "ORCL": 1341439,
    "OXY": 797468,
    "PANW": 1327567,
    "PBR": 1119639,
    "PDD": 1737806,
    "PEP": 77476,
    "PFE": 78003,
    "PG": 80424,
    "PH": 76334,
    "PLD": 1045609,
    "PLTR": 1321655,
    "PM": 1413329,
    "PNC": 713676,
    "PSX": 1534701,
    "PYPL": 1633917,
    "QCOM": 804328,
    "RBLX": 1315098,
    "RCL": 884887,
    "REGN": 872589,
    "RIVN": 1874178,
    "ROK": 1024478,
    "ROST": 745732,
    "RTX": 101829,
    "SBUX": 829224,
    "SCHW": 316709,
    "SE": 1703399,
    "SHOP": 1594805,
    "SLB": 87347,
    "SMCI": 1375365,
    "SNOW": 1640147,
    "SO": 92122,
    "SPG": 1063761,
    "SPGI": 64040,
    "SPOT": 1639920,
    "STNE": 1745431,
    "SYK": 310764,
    "T": 732717,
    "TGT": 27419,
    "TJX": 109198,
    "TM": 1094517,
    "TMO": 97745,
    "TMUS": 1283699,
    "TRV": 86312,
    "TSLA": 1318605,
    "TSM": 1046179,
    "TXN": 97476,
    "UAA": 1336917,
    "UAL": 100517,
    "UBER": 1543151,
    "UNH": 731766,
    "UNP": 100885,
    "UPS": 1090727,
    "USB": 36104,
    "V": 1403161,
    "VALE": 917851,
    "VLO": 1035002,
    "VRTX": 875320,
    "VZ": 732712,
    "WFC": 72971,
    "WMB": 107263,
    "WMT": 104169,
    "XOM": 34088,
    "XP": 1787425,
    "XYZ": 1512673,
    "ZTS": 1555280,
}
# Códigos suplementares conferidos por papel exato na consulta pública GetDetail
# da B3 (CompanyCall), inclusive units e BDRs fora do FCA de companhias nacionais.
CVM = {
    "BPAC11.SA": "22616",
    "CSNA3.SA": "4030",
    "JBSS32.SA": "80233",
    "MBRF3.SA": "20788",
    "EMBJ3.SA": "20087",
    "PETR4.SA": "9512",
    "PETR3.SA": "9512",
    "VALE3.SA": "4170",
    "ITUB4.SA": "19348",
    "BBAS3.SA": "1023",
}
FED = "https://www.federalreserve.gov/feeds/press_monetary.xml"
FOMC = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
IBGE = "https://servicodados.ibge.gov.br/api/v3/calendario/?qtd=180"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2,DGS10"
COIN = "https://status.exchange.coinbase.com/api/v2/incidents.json"


class Direto(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ler(url, limite=3_500_000):
    pedido = urllib.request.Request(url, headers={"User-Agent": "MesaIntradiaria-Pesquisa/4.0"})
    cliente = urllib.request.build_opener(Direto)
    for tentativa, timeout in enumerate((6, 3)):
        c._ritmo(url)
        try:
            with cliente.open(pedido, timeout=timeout) as r:
                b = r.read(limite + 1)
            break
        except HTTPError as exc:
            exc.close()
            raise
        except (URLError, ConnectionError, TimeoutError) as exc:
            if tentativa or isinstance(getattr(exc, "reason", None), SSLError):
                raise
            sleep(0.2)
    if len(b) > limite:
        raise ValueError("resposta grande")
    return b


def evento(
    fonte,
    titulo,
    url,
    agora,
    simbolo="GLOBAL",
    instante=None,
    referencia="",
    agenda=False,
    origem="",
):
    texto = " ".join(str(titulo).split())[:330]
    instante = iso(instante) if instante else ""
    chave = sha256(f"{fonte}|{texto}|{instante}|{simbolo}|{referencia}".encode()).hexdigest()[:14]
    return dict(
        id=chave,
        fato_id=chave,
        fonte=fonte,
        titulo=texto,
        url=url,
        instante=instante,
        simbolo=simbolo,
        referencia=referencia,
        consultado_em=iso(agora),
        agenda=agenda,
        origem=origem or fonte,
    )


def _url_sgs(codigo, data, dias):
    return (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
        f"&dataInicial={data - timedelta(days=dias):%d/%m/%Y}&dataFinal={data:%d/%m/%Y}"
    )


def sgs(agora, codigo):
    data = agora.astimezone(BR).date()
    url = _url_sgs(codigo, data, 120)
    alternativa = False
    try:
        bruto = ler(url)
    except HTTPError as exc:
        if codigo != 432 or exc.code != 304:
            raise
        # Sem uma cópia validada, HTTP 304 não contém uma observação. Solicitar
        # uma vez a mesma série diária com 120 datas inclusivas e o mesmo corte.
        alternativa = True
        url = _url_sgs(codigo, data, 119)
        bruto = ler(url)
    linhas = []
    por_dia = {}
    for x in json.loads(bruto):
        t = datetime.strptime(x["data"], "%d/%m/%Y").date()
        if t <= data and (codigo != 433 or t < data.replace(day=1)):
            if codigo == 432:
                if t < data - timedelta(days=119 if alternativa else 120):
                    continue
                valor = float(x["valor"])
                if isinstance(x["valor"], bool) or not isfinite(valor):
                    raise ValueError("Meta Selic com valor inválido.")
                if por_dia.setdefault(t, valor) != valor:
                    raise ValueError("Duas metas Selic para a mesma data.")
            linhas.append((t, float(x["valor"])))
    if not linhas:
        return []
    linhas.sort()
    dia, valor = linhas[-1]
    rotulo = "Meta Selic (% a.a.)" if codigo == 432 else "IPCA mensal (%)"
    mudou = next(
        (f" · valor anterior distinto {x:g} em {d}" for d, x in reversed(linhas) if x != valor), ""
    )
    if codigo == 432 and (data - dia).days > 1:
        return []
    registro = evento(
        "BCB",
        f"{rotulo} {valor:g} · referência {dia}{mudou}",
        url,
        agora,
        referencia=str(dia),
        origem="BCB" if codigo == 432 else "IBGE",
    )
    if alternativa:
        registro["consulta_alternativa"] = "SGS 432 · intervalo alternativo após HTTP 304"
    return [registro]


def curva(agora):
    # Somente pregões anteriores. No começo de mês pode ser preciso consultar o mês anterior.
    dia = agora.date() - timedelta(days=1)
    for data in (dia, dia.replace(day=1) - timedelta(days=1)):
        url = (
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
            f"?data=daily_treasury_yield_curve&field_tdr_date_value_month={data:%Y%m}"
        )
        try:
            xml = ler(url)
            if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                continue
            linhas = []
            for item in ElementTree.fromstring(xml).iterfind(".//{*}properties"):
                ref = item.findtext("{*}NEW_DATE", "")[:10]
                if not str(dia - timedelta(days=10)) <= ref <= str(dia):
                    continue
                a, b = item.findtext("{*}BC_2YEAR"), item.findtext("{*}BC_10YEAR")
                if a and b:
                    linhas.append((ref, float(a), float(b)))
            if linhas:
                ref, a, b = max(linhas)
                return [
                    evento(
                        "Tesouro EUA",
                        f"Em {ref} · 2 anos {a:g}% · 10 anos {b:g}% · diferença {(b - a) * 100:.0f} pb",
                        url,
                        agora,
                        referencia=ref,
                    )
                ]
        except (ValueError, OSError, ElementTree.ParseError):
            break
    return _fred(agora)


def liquidez(agora):
    url = "https://www.federalreserve.gov/releases/h41/current/h41.htm"
    texto = " ".join(html.unescape(re.sub("<[^>]+>", " ", ler(url).decode("utf8"))).split())
    data = re.search(r"H\.4\.1 - ([A-Za-z]+) (\d+), (\d{4})", texto)
    saldos = re.search(
        r"Reserve balances with Federal Reserve Banks ([\d,]+) ([+-]) ([\d,]+)", texto
    )
    if not (data and saldos and "Millions of dollars" in texto):
        return []
    meses = "January February March April May June July August September October November December".split()
    ref = datetime(int(data[3]), meses.index(data[1]) + 1, int(data[2])).date()
    if not 0 < (agora.date() - ref).days <= 17:
        return []
    direcao = "expansão" if saldos[2] == "+" else "contração"
    return [
        evento(
            "Fed",
            f"H.4.1 de {ref} · reservas médias semanais de US$ {saldos[1]} milhões · "
            f"{direcao} de US$ {saldos[3]} milhões. Indicador parcial de liquidez.",
            url,
            agora,
            referencia=str(ref),
        )
    ]


def focus(agora):
    encerrado = agora.date().replace(day=1) - timedelta(days=1)
    ref = encerrado.strftime("%m/%Y")
    url = (
        "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativaMercadoMensais"
        "?$top=60&$orderby=Data%20desc&$format=json&$filter=Indicador%20eq%20%27IPCA%27"
        f"%20and%20DataReferencia%20eq%20%27{ref}%27"
    )
    dados = json.loads(ler(url))["value"]
    validos = [
        e
        for e in dados
        if e["DataReferencia"] == ref
        and e["Indicador"] == "IPCA"
        and e["baseCalculo"] == 0
        and e["Data"] <= str(encerrado)
        and e["Mediana"] is not None
    ]
    if not validos:
        return []
    x = max(validos, key=lambda e: e["Data"])
    return [
        evento(
            "Focus",
            f"IPCA mensal de {ref} · mediana projetada {x['Mediana']:g}% em {x['Data']} · "
            f"{x['numeroRespondentes']} respondentes. Expectativa no fim do mês de referência.",
            url,
            agora,
            referencia=x["Data"],
            origem="BCB",
        )
    ]


def _fred(agora):
    rows = csv.reader(io.StringIO(ler(FRED).decode("utf-8-sig")))
    dados = [
        r
        for r in rows
        if len(r) == 3
        and r[0] < str(agora.date())
        and all(re.fullmatch(r"-?\d+\.?\d*", x) for x in r[1:])
    ]
    dia, dois, dez = dados[-1]
    return [
        evento(
            "FRED",
            f"Juros EUA em {dia} · 2 anos {dois}% · 10 anos {dez}% · diferença {(float(dez) - float(dois)) * 100:.0f} pb",
            FRED,
            agora,
            referencia=dia,
            origem="Fed",
        )
    ]


def fed(agora):
    data = ler(FED)
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data:
        raise ValueError
    out = []
    for item in ElementTree.fromstring(data).iter("item"):
        t = parsedate_to_datetime(item.findtext("pubDate"))
        url = item.findtext("link")
        if (
            t
            and agora - timedelta(days=55) <= t <= agora
            and url.startswith("https://www.federalreserve.gov/")
        ):
            out.append(evento("Fed", item.findtext("title"), url, agora, instante=t))
    return out[:3]


def reunioes(agora):
    meses = "January February March April May June July August September October November December".split()
    out = []
    partes = re.split(r">(\d{4}) FOMC Meetings<", ler(FOMC).decode("utf8"))
    for ano, trecho in zip(partes[1::2], partes[2::2], strict=False):
        for mes, dia in re.findall(
            r"fomc-meeting__month[^>]*><strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([\d-]+)",
            trecho,
            re.S,
        ):
            if mes not in meses or not dia:
                continue
            t = datetime(int(ano), meses.index(mes) + 1, int(dia.split("-")[-1])).date()
            if agora.date() <= t <= agora.date() + timedelta(days=90):
                out.append(
                    evento(
                        "Fed",
                        f"Fim previsto da reunião do FOMC em {t} · confirmar horário",
                        FOMC,
                        agora,
                        referencia=str(t),
                        agenda=True,
                    )
                )
    return sorted(out, key=lambda e: e["referencia"])[:2]


def ibge(agora):
    out = []
    for item in json.loads(ler(IBGE))["items"]:
        bruto = item["data_divulgacao"]
        carimbo = hora(bruto)
        t = (
            carimbo.astimezone(BR).date()
            if carimbo
            else datetime.strptime(bruto, "%d/%m/%Y %H:%M:%S").date()
        )
        if agora.astimezone(BR).date() <= t <= agora.astimezone(BR).date() + timedelta(
            days=35
        ) and re.search(
            r"IPCA|Consumidor|PNAD|Trimestrais|Industrial Mensal|Comércio|Serviços",
            item["titulo"],
            re.I,
        ):
            out.append(
                evento(
                    "IBGE",
                    f"{item['titulo']} · {t} · "
                    + (
                        f"{carimbo.astimezone(BR):%Hh%M} BRT"
                        if carimbo
                        else "hora sem fuso verificável"
                    ),
                    IBGE,
                    agora,
                    referencia=str(t),
                    agenda=True,
                )
            )
            out[-1].update(
                fuso="BRT" if carimbo else "Não informado",
                agendado_em=iso(carimbo) if carimbo else None,
            )
    return sorted(out, key=lambda e: e["referencia"])[:9]


@lru_cache(maxsize=1)
def _diretorio_sec():
    # O índice é só uma pista. Cada retorno de submissions é reconciliado por CIK e ticker.
    linhas = json.loads(ler("https://www.sec.gov/files/company_tickers.json", 5_000_000))
    pares = {}
    for item in linhas.values():
        s = item["ticker"]
        codigo = int(item["cik_str"])
        if s in c._ATIVOS and 0 < codigo < 10**10:
            pares.setdefault(s, set()).add(codigo)
    return {s: next(iter(ids)) for s, ids in pares.items() if len(ids) == 1}


def sec(agora, s, codigo=None):
    codigo = codigo or CIK[s]
    url = f"https://data.sec.gov/submissions/CIK{codigo:010d}.json"
    doc = json.loads(ler(url))
    if s not in doc["tickers"] or int(doc["cik"]) != codigo:
        raise ValueError
    a = doc["filings"]["recent"]
    out = []
    for form, t, acc, arq in zip(
        a["form"], a["acceptanceDateTime"], a["accessionNumber"], a["primaryDocument"], strict=False
    ):
        t = hora(t)
        if (
            not t
            or not agora - timedelta(days=60) <= t <= agora
            or form not in ("8-K", "8-K/A", "10-Q", "10-K", "6-K")
        ):
            continue
        if not re.fullmatch(r"[\w.-]+", arq) or not re.fullmatch(r"[\d-]+", acc):
            continue
        link = f"https://www.sec.gov/Archives/edgar/data/{codigo}/{acc.replace('-', '')}/{arq}"
        out.append(
            evento("SEC", f"{s} · {doc['name']} · {form} · protocolo {acc}", link, agora, s, t)
        )
        out[-1].update(fato_id=f"SEC-{acc}", protocolo=acc)
    return sorted(out, key=lambda e: e["instante"], reverse=True)[:3]


@lru_cache(maxsize=128)
def _codigo_b3(raiz):
    if not re.fullmatch(r"[A-Z0-9]{4}", raiz):
        raise ValueError("Código B3 inválido")
    pedido = json.dumps(
        dict(language="pt-br", pageNumber=1, pageSize=60, company=raiz), separators=(",", ":")
    )
    endereco = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetInitialCompanies/"
    dados = json.loads(ler(endereco + base64.b64encode(pedido.encode()).decode()))
    codigos = {
        str(int(x["codeCVM"]))
        for x in dados["results"]
        if x["issuingCompany"] == raiz and x["status"] == "A" and int(x["codeCVM"]) > 0
    }
    if len(codigos) != 1:
        raise ValueError("Identidade indisponível ou ambígua")
    return codigos.pop()


@lru_cache(maxsize=128)
def _papeis_b3(raiz):
    codigo = _codigo_b3(raiz)
    pedido = json.dumps({"language": "pt-br", "codeCVM": codigo}, separators=(",", ":"))
    url = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetDetail/"
    emissor = json.loads(ler(url + base64.b64encode(pedido.encode()).decode()))
    if (str(emissor.get("codeCVM", "")).lstrip("0") != codigo or emissor.get("issuingCompany") != raiz
            or emissor.get("status") != "A" or emissor.get("hasQuotation") != "S"):
        raise ValueError("Emissor sem negociação confirmada")
    codigos = [emissor.get("code"), *(x.get("code") for x in (emissor.get("otherCodes") or []))]
    return {s + ".SA": codigo for s in codigos
            if isinstance(s, str) and re.fullmatch(r"[A-Z0-9]{4}\d{1,2}", s)}


def cvm(agora, simbolos, mapa=None):
    mapa = CVM if mapa is None else mapa
    hoje = agora.astimezone(BR).date()
    out = {}
    for ano in sorted({hoje.year, (hoje - timedelta(days=40)).year}, reverse=True):
        dados, consultado = b3_cvm.arquivo("IPE", ano, agora, ler)
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            _documentos_cvm(z, ano, mapa, simbolos, agora, out, consultado)
    return [
        e
        for lista in out.values()
        for e in sorted(_normalizar(lista), key=lambda i: (i["referencia"], i["instante"]), reverse=True)[:3]
    ]


def _documentos_cvm(z, ano, mapa, simbolos, agora, out, consultado):
    por_emissor = {}
    for s in simbolos:
        if mapa.get(s):
            por_emissor.setdefault(mapa[s], []).append(s)
    hoje = agora.astimezone(BR).date()
    categorias = {"fato relevante", "comunicado ao mercado", "aviso aos acionistas",
                  "calendário de eventos corporativos"}
    for r in b3_cvm.linhas(z, f"ipe_cia_aberta_{ano}.csv"):
        codigo = r["Codigo_CVM"].lstrip("0")
        papeis = por_emissor.get(codigo)
        if not papeis or r["Categoria"].strip().casefold() not in categorias:
            continue
        ts = hora(r["Data_Entrega"])
        ref = str(ts.astimezone(BR).date()) if ts else r["Data_Entrega"][:10]
        if ((ts and ts > agora) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ref)
                or not str(hoje - timedelta(days=40)) <= ref <= str(hoje)):
            continue
        link = r["Link_Download"]
        if urlsplit(link).hostname != "www.rad.cvm.gov.br" or not link.startswith("https://"):
            continue
        incerto = not ts and ref == str(hoje)
        for s in papeis:
            doc = evento("CVM", ("Hora incerta · " if incerto else "")
                         + f"{s} · {r['Categoria']} · {ref} · {r['Assunto']}",
                         link, consultado, s, instante=ts, referencia=ref)
            protocolo = r.get("Protocolo_Entrega", "").strip()
            fato = "CVM-" + (protocolo or sha256(link.encode()).hexdigest()[:16])
            doc.update(
                id=sha256(f"{fato}|{s}".encode()).hexdigest()[:14], fato_id=fato,
                horario_incerto=incerto, precisao="instante" if ts else "dia", periodicidade="semanal",
                categoria_documento=r["Categoria"], emissor=r.get("Nome_Companhia", "")[:160],
                protocolo=protocolo, tickers_relacionados=sorted(papeis),
            )
            out.setdefault(s, []).append(doc)


def _recorte_cvm(docs, finalistas):
    # Manter toda a evidência dos finalistas, mais até quinze documentos de
    # observação. Duas classes de uma companhia compartilham o mesmo protocolo.
    foco = set(finalistas)
    saida = [e for e in docs if e["simbolo"] in foco]
    vistos = {e["fato_id"] for e in saida}
    extras = 0
    for e in sorted(docs, key=lambda e: (e["referencia"], e["instante"], e["fato_id"]), reverse=True):
        if e["fato_id"] in vistos:
            continue
        saida.append(e)
        vistos.add(e["fato_id"])
        extras += 1
        if extras == 15:
            break
    return saida


def cripto(agora):
    out = []
    for item in json.loads(ler(COIN))["incidents"]:
        t = hora(item["created_at"])
        resolucao = hora(item.get("resolved_at"))
        encerrado = bool(t and resolucao and t <= resolucao <= agora)
        critico = item.get("impact") in ("major", "critical") and not encerrado
        if t and t <= agora and (critico or agora - t <= timedelta(days=7)):
            rotulo = "encerrado" if encerrado else "sem encerramento confirmado"
            registro = evento(
                "Coinbase", f"Incidente {rotulo} · {item['name']}", COIN, agora, "CRIPTO", t
            )
            registro.update(critico=critico, resolvido_em=iso(resolucao) if encerrado else None)
            if item.get("id"):
                registro["fato_id"] = "Coinbase-" + str(item["id"])[:80]
            out.append(registro)
    return sorted(out, key=lambda e: (e["critico"], e["instante"]), reverse=True)[:4]


_MESES = (
    "January February March April May June July August September October November December".split()
)
# Comunicados 43.383/2025 e 45.452/2026. Não extrapolar datas para outros anos.
_COPOM = {
    2026: (43383, "0128 0318 0429 0617 0805 0916 1104 1209"),
    2027: (45452, "0127 0317 0428 0616 0804 0922 1027 1208"),
}


def _ny_local(t):
    """Eventos diurnos do Fed. Regra ET desde 2007, inclusive no Windows sem tzdata.
    https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst
    """
    if t.tzinfo or t.year < 2007 or not 6 <= t.hour <= 20:
        raise ValueError("Hora local não verificável.")
    marco = datetime(t.year, 3, 8)
    novembro = datetime(t.year, 11, 1)
    a = marco + timedelta(days=(6 - marco.weekday()) % 7)
    b = novembro + timedelta(days=(6 - novembro.weekday()) % 7)
    return t.replace(tzinfo=timezone(timedelta(hours=-4 if a <= t < b else -5)))


def _agenda(agora, fonte, tema, t, url, pais, apos=False):
    br = t.astimezone(BR)
    fuso = "ET" if pais == "US" else "BRT"
    texto = f"{tema} · {'a partir de ' if apos else ''}{br:%d/%m/%Y %Hh%M} BRT"
    if fuso == "ET":
        texto += f" ({t:%Hh%M} ET)"
    x = evento(fonte, texto, url, agora, referencia=str(t.date()), agenda=True)
    x.update(agendado_em=iso(t), fuso=fuso, pais=pais, apos=apos)
    return x


def _fed_mensal(agora):
    # Fonte adicional para distinguir reunião, coletiva e divulgação da ata.
    t = agora.astimezone(timezone(timedelta(hours=-5)))
    meses = {(t.year, t.month), ((t + timedelta(days=2)).year, (t + timedelta(days=2)).month)}
    saida = []
    for ano, mes in sorted(meses):
        nome = _MESES[mes - 1]
        url = f"https://www.federalreserve.gov/newsevents/{ano}-{nome.lower()}.htm"
        pagina = ler(url).decode("utf-8-sig")
        if f"{nome} {ano}" not in pagina or 'class="panel-body"' not in pagina:
            raise ValueError("Calendário de outro mês.")
        for bloco in pagina.split('class="panel-body"')[1:]:
            colunas = re.findall(r'col-xs-([273])"[^>]*>(.*?)</div>', bloco[:3000], re.S)
            if len(colunas) < 3:
                continue
            col = {
                k: " ".join(html.unescape(re.sub("<[^>]*>", " ", v)).split())
                for k, v in colunas[:3]
            }
            nome_evento = next(
                (
                    v
                    for v in ("FOMC Meeting", "FOMC Minutes", "FOMC Press Conference")
                    if col.get("7", "").startswith(v)
                ),
                None,
            )
            if not nome_evento or not col.get("3", "").isdigit():
                continue
            dia = datetime(ano, mes, int(col["3"]))
            if dia.date() < t.date() - timedelta(days=1):
                continue
            hm = re.fullmatch(r"(\d{1,2}):(\d{2}) ([ap])\.m\.", col.get("2", ""))
            if not hm:
                saida.append(
                    evento(
                        "Fed",
                        f"{nome_evento} · horário incerto",
                        url,
                        agora,
                        referencia=str(dia.date()),
                        agenda=True,
                    )
                )
                continue
            horario = _ny_local(
                dia.replace(hour=int(hm[1]) % 12 + (12 if hm[3] == "p" else 0), minute=int(hm[2]))
            )
            saida.append(_agenda(agora, "Fed", nome_evento, horario, url, "US"))
    return saida


def _copom(agora):
    hoje = agora.astimezone(BR).date()
    saida = []
    for ano, (numero, datas) in _COPOM.items():
        if (ano == 2027 and hoje.isoformat() < "2026-06-24") or (
            ano == 2026 and hoje.isoformat() < "2025-06-25"
        ):
            continue
        url = f"https://bcb.gov.br/estabilidadefinanceira/exibenormativo?numero={numero}&tipo=Comunicado"
        for mmdd in datas.split():
            fim = datetime.strptime(f"{ano}{mmdd}", "%Y%m%d").replace(tzinfo=BR, hour=18, minute=30)
            ata = (fim + timedelta(days=7 if ano == 2027 and fim.month == 10 else 6)).replace(
                hour=8, minute=0
            )
            for t, tema, apos in ((fim, "Decisão do Copom", True), (ata, "Ata do Copom", False)):
                if hoje <= t.date() <= hoje + timedelta(days=90):
                    e = _agenda(agora, "BCB", tema + f" · calendário {numero}", t, url, "BR", apos)
                    e["calendario_fixo"] = True
                    saida.append(e)
    return saida


def _normalizar(itens):
    # Um calendário diário e o mensal podem trazer o mesmo encontro. A hora confirmada prevalece.
    reunioes_com_hora = {
        x["referencia"]
        for x in itens
        if x.get("agendado_em") and x["titulo"].startswith("FOMC Meeting")
    }
    vistos = set()
    saida = []
    for e in itens:
        if e["agenda"]:
            if e["url"] == FOMC and e["referencia"] in reunioes_com_hora:
                continue
            e.setdefault("pais", "BR" if e["fonte"] in ("IBGE", "BCB") else "US")
            e.setdefault("agendado_em", None)
            e.setdefault("fuso", "Não informado")
            e.setdefault("apos", False)
        chave = (e["simbolo"], e.get("fato_id", e["id"]))
        if chave not in vistos:
            vistos.add(chave)
            saida.append(e)
    return saida


def vetos(simbolo, inicio, fim, docs, status):
    """Verifica toda a janela congelada, incluindo fatos surgidos durante a análise."""
    if not inicio or not fim or fim <= inicio:
        return ["Janela de eventos inválida."]
    brasil = simbolo.endswith(".SA") or simbolo in ("BRL=X", "EWZ", "PBR", "VALE", "ITUB", "BBD")
    fontes = {"Agenda Fed", "Fed mensal"}
    if brasil:
        fontes.add("Agenda IBGE")
    razoes = []
    for nome in sorted(fontes):
        verificado = nome == "Fed mensal" and status.get(nome) == "Sem registro no recorte"
        if not verificado and not str(status.get(nome, ""))[:1].isdigit():
            razoes.append(f"{nome} · cobertura de calendário não confirmada.")
    if brasil and fim.astimezone(BR).year not in _COPOM:
        razoes.append("Calendário do Copom fora do período verificado.")
    # Incluir o dia local americano, que pode divergir do dia de Brasília na virada.
    for doc in docs.values() if isinstance(docs, dict) else docs:
        s = doc["simbolo"]
        if s not in (simbolo, "GLOBAL") and not (s == "CRIPTO" and simbolo.endswith("-USD")):
            continue
        if not doc.get("agenda"):
            ts = hora(doc.get("instante"))
            if doc.get("horario_incerto"):
                razoes.append("Comunicado do emissor sem hora de divulgação verificável.")
            elif doc.get("critico") and (
                doc.get("fonte") == "Coinbase" or doc.get("canal") == "incidente"
            ):
                razoes.append("Incidente relevante sem encerramento confirmado na plataforma.")
            elif (
                ts and inicio <= ts <= fim and doc.get("fonte") in ("CVM", "SEC", "Coinbase", "Fed")
            ):
                razoes.append(f"Fato novo durante a rodada · {doc['titulo']}")
            continue
        br = doc.get("pais") == "BR" or doc.get("fonte") in ("BCB", "IBGE")
        if br and not brasil:
            continue
        t = hora(doc.get("agendado_em"))
        if t:
            if (
                inicio <= t <= fim
                or doc.get("apos")
                and inicio >= t
                and inicio.astimezone(BR).date() == t.astimezone(BR).date()
            ):
                razoes.append(f"Evento na janela · {doc['titulo']}")
        else:
            if doc.get("fonte") in ("BCE", "BoE", "ECB") or doc.get("pais") in ("GB", "EU", "UK"):
                # Limites UTC conservadores quando só o dia europeu é conhecido.
                if not doc.get("referencia") or str(inicio.astimezone(UTC).date()) <= doc[
                    "referencia"
                ] <= str((fim.astimezone(UTC) + timedelta(hours=2)).date()):
                    razoes.append(f"Evento europeu sem horário · {doc['titulo']}")
                continue
            a = inicio.astimezone(BR if br else timezone(timedelta(hours=-5))).date()
            b = fim.astimezone(BR if br else timezone(timedelta(hours=-4))).date()
            if not doc.get("referencia") or str(a) <= doc["referencia"] <= str(b):
                razoes.append(f"Evento com horário incerto · {doc['titulo']}")
    return list(dict.fromkeys(razoes))


def _fechamentos(d):
    data = hora(d.get("instante"))
    fim = hora(d.get("fim_5m"))
    if (
        not data
        or not fim
        or fim > data
        or d.get("divergencia")
        or d.get("erro_referencia", d.get("erro"))
    ):
        return {}
    serie = d.get("serie_5m", [])
    return {int(fim.timestamp()) - 300 * i: b[3] for i, b in enumerate(reversed(serie)) if b[3] > 0}


def _comparar_setor(s, dados, chaves, antes, depois, impulso):
    """Mediana dos pares do mesmo setor e da mesma moeda. Não inclui outra classe do emissor."""
    fatores = set(politicas.fatores(s)) & {"tecnologia", "bancos", "energia", "cripto", "ouro"}
    if not fatores:
        return None
    moeda = dados[s].get("moeda")
    pares = {}
    for k, d in dados.items():
        if (
            d.get("moeda") != moeda
            or not d.get("valido")
            or not (set(politicas.fatores(k)) & fatores)
        ):
            continue
        if s == k or (s.endswith(".SA") and k[:4] == s[:4]) or {s, k} <= {"GOOG", "GOOGL"}:
            continue
        if k == "GOOGL" and "GOOG" in pares or k == "GOOG" and "GOOGL" in pares:
            continue
        base = _fechamentos(d)
        if all(t in base for t in chaves):
            pares[k] = 100 * (base[depois] / base[antes] - 1)
    if len(pares) < 2:
        return None
    valor = median(pares.values())
    return dict(
        simbolos=sorted(pares), mediana_pct=round(valor, 4), excesso_pp=round(impulso - valor, 4)
    )


def reacoes(docs, dados):
    """Mede reação em velas fechadas contínuas. Horário do protocolo não prova causalidade."""
    for e in docs:
        ts = hora(e.get("instante"))
        s = e.get("simbolo")
        if not ts or s not in dados or e.get("agenda"):
            continue
        d = dados[s]
        velas = _fechamentos(d)
        antes = int(ts.timestamp() // 300) * 300
        depois = antes + 300
        if not velas or antes - 900 < min(velas) or depois > max(velas):
            continue
        fim = max(velas)
        chaves = range(antes - 900, fim + 1, 300)
        if any(t not in velas for t in chaves):
            continue
        ref = d.get("benchmark")
        base = _fechamentos(dados.get(ref, {}))
        antes_pct = round(100 * (velas[antes] / velas[antes - 900] - 1), 4)
        impulso = round(100 * (velas[depois] / velas[antes] - 1), 4)
        residual = round(100 * (velas[fim] / velas[depois] - 1), 4) if fim > depois else None
        relativo = None
        if all(t in base for t in chaves):
            relativo = round(impulso - 100 * (base[depois] / base[antes] - 1), 4)
        setor = _comparar_setor(s, dados, chaves, antes, depois, impulso)
        e["reacao"] = dict(
            antes_pct=antes_pct,
            impulso_pct=impulso,
            residual_pct=residual,
            fim=c._iso(fim),
            benchmark=ref,
            setor=setor,
            impulso_relativo_pp=relativo,
            resumo=f"15 min antes {antes_pct:+.2f}% · vela do fato {impulso:+.2f}%"
            + (f" · depois {residual:+.2f}%" if residual is not None else "")
            + (f" · diferença para {ref} {relativo:+.2f} p.p." if relativo is not None else "")
            + (
                f" · diferença para {len(setor['simbolos'])} pares {setor['excesso_pp']:+.2f} p.p."
                if setor
                else ""
            )
            + ". A vela do fato pode incluir negócios anteriores ao protocolo.",
        )
    return docs


def coletar(agora, simbolos, progresso=None, *, acompanhar_b3=()):
    tarefas = {
        "Reservas Fed": partial(liquidez, agora),
        "Focus": partial(focus, agora),
        "Selic": partial(sgs, agora, 432),
        "IPCA": partial(sgs, agora, 433),
        "Fed": partial(fed, agora),
        "Agenda Fed": partial(reunioes, agora),
        "Fed mensal": partial(_fed_mensal, agora),
        "Agenda Copom": partial(_copom, agora),
        "Juros EUA": partial(curva, agora),
        "Agenda IBGE": partial(ibge, agora),
        "Coinbase": partial(cripto, agora),
    }
    universo = sorted(set(simbolos) & set(c._ATIVOS) - set(c.REFERENCIAS))
    br = [s for s in universo if c._ATIVOS[s][0] == "acao_br"]
    us = [s for s in universo if c._ATIVOS[s][0] == "acao_us" and c._ATIVOS[s][2] == "EQUITY"]
    if not any(s.endswith("-USD") for s in universo):
        tarefas.pop("Coinbase")
    mapas = {}
    if set(us) - set(CIK):
        mapas["SEC emissores"] = _diretorio_sec
    for s in br:
        if s not in CVM:
            mapas["B3 " + s[:4]] = partial(_papeis_b3, s[:4])
    observados = sorted(s for s in set(acompanhar_b3) if s in c._ATIVOS and
                       c._ATIVOS[s][0] == "acao_br" and s not in c.REFERENCIAS)
    if observados:
        mapas["CVM · cadastro B3"] = partial(b3_cvm.codigos_fca, agora, ler)
    total = len(tarefas) + len(mapas) + len(us) + bool(br or observados)
    feitos = 0
    status = {}
    itens = {}

    def publicar(nome):
        nonlocal feitos
        feitos += 1
        if progresso:
            progresso(feitos, total, nome)

    with ThreadPoolExecutor(max_workers=8) as pool:
        consultas = {pool.submit(fn): nome for nome, fn in mapas.items()}
        trabalhos = {pool.submit(fn): nome for nome, fn in tarefas.items()}
        sec_ids = dict(CIK)
        cvm_ids = dict(CVM)
        for f in as_completed(consultas):
            nome = consultas[f]
            try:
                x = f.result()
                if nome.startswith("B3 "):
                    cvm_ids.update({s: x[s] for s in br if s in x and s[:4] == nome[3:]})
                elif nome == "CVM · cadastro B3":
                    # O cadastro suplementa os emissores dos papéis em observação.
                    # Preserve as identidades B3 consultadas para os finalistas.
                    for s in observados:
                        if s in x and s not in cvm_ids:
                            cvm_ids[s] = x[s]
                else:
                    sec_ids.update(x)
                status[nome] = "Identificação consultada"
            except Exception as exc:
                status[nome] = f"Indisponível ({getattr(exc, 'code', type(exc).__name__)})"
            publicar(nome)
        if br or observados:
            papeis_cvm = sorted(set(br) | set(observados))
            trabalhos[pool.submit(cvm, agora, papeis_cvm, cvm_ids)] = "CVM"
        for s in us:
            if s in sec_ids:
                trabalhos[pool.submit(sec, agora, s, sec_ids[s])] = "SEC " + s
            else:
                status["SEC " + s] = "Emissor não verificado"
                publicar("SEC " + s)
        for f in as_completed(trabalhos):
            nome = trabalhos[f]
            try:
                grupo = f.result()
                if nome == "CVM" and observados:
                    grupo = _recorte_cvm(grupo, br)
                status[nome] = f"{len(grupo)} registros" if grupo else "Sem registro no recorte"
                if nome == "Selic":
                    status[nome] = (
                        "1 registro · referência " + grupo[0]["referencia"]
                        if grupo else "Sem referência diária recente da meta Selic"
                    )
                    if grupo and grupo[0].get("consulta_alternativa"):
                        status[nome] += " · " + grupo[0]["consulta_alternativa"]
                if nome == "Agenda Copom":
                    status[nome] += " · calendário publicado para 2026–27"
                itens[nome] = grupo
            except Exception as exc:
                status[nome] = f"Indisponível ({getattr(exc, 'code', type(exc).__name__)})"
                if nome == "Selic" and getattr(exc, "code", None) == 304:
                    status[nome] = "Indisponível (HTTP 304 sem dados nas duas consultas do BCB)"
            publicar(nome)
    if observados:
        identificados = sum(s in cvm_ids for s in observados)
        status["CVM · acompanhamento B3"] = (
            f"{identificados}/{len(observados)} papéis identificados · {status['CVM']} · IPE semanal"
        )
    return _normalizar([e for nome in sorted(itens) for e in itens[nome]]), dict(
        sorted(status.items())
    )
