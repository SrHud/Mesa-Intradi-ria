"""Canais públicos da V4. Cada item orienta a apuração e nunca libera uma tese.

Só endereços fixos são requisitados. Não seguem links de manchetes, cookies ou
redirecionamentos. Os calendários são apenas restrições de janela.
"""

import html
import json
import re
import ssl
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree

import cobertura4 as apoio
import cotacoes
import fontes
from motor import hora, iso, link

# O RSS do Fed, a Coinbase e os calendários do Fed, Copom e IBGE já estão em fontes.
CANAIS = {
    "Agência Brasil": "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml",
    "InfoMoney": "https://www.infomoney.com.br/feed/",
    "Money Times": "https://www.moneytimes.com.br/feed/",
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "Kraken · blog": "https://blog.kraken.com/rss.xml",
    "BoE · comunicados": "https://www.bankofengland.co.uk/rss/news",
    "Kraken · incidentes": "https://status.kraken.com/api/v2/incidents.json",
    "Solana · incidentes": "https://status.solana.com/api/v2/incidents.json",
    "Agenda BEA": "https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics",
    "Agenda BLS": "https://www.bls.gov/schedule/news_release/bls.ics",
    "Agenda EIA": "https://www.eia.gov/petroleum/supply/weekly/schedule.php",
    "Agenda BoE": "https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates",
    "Agenda BCE": apoio.BCE,
    "Fed · discursos": apoio.FALAS,
    "Agenda Fed NY": apoio.NY,
}

_VIDEO = {"YouTube · BCB": "UC_Y9Mf8o6gGAAw8eBrn3SOw", "YouTube · Fed": "UCAzhpt9DmG6PnHXjmJTvRGQ"}
_RELEASE = {
    "GitHub · Bitcoin": ("bitcoin/bitcoin", "BTC-USD"),
    "GitHub · Geth": ("ethereum/go-ethereum", "ETH-USD"),
    "GitHub · Agave": ("anza-xyz/agave", "SOL-USD"),
}
CANAIS.update(
    {k: "https://www.youtube.com/feeds/videos.xml?channel_id=" + v for k, v in _VIDEO.items()}
)
CANAIS.update(
    {k: f"https://api.github.com/repos/{v[0]}/releases/latest" for k, v in _RELEASE.items()}
)


def _video(nome, bruto, agora):
    if b"<!DOCTYPE" in bruto.upper() or b"<!ENTITY" in bruto.upper():
        raise ValueError
    raiz = ElementTree.fromstring(bruto)
    if raiz.findtext("{*}channelId") not in {_VIDEO[nome], _VIDEO[nome][2:]}:
        raise ValueError
    out = []
    for entry in raiz.findall("{*}entry"):
        idv = entry.findtext("{*}videoId", "")
        if entry.findtext("{*}channelId") != _VIDEO[nome] or not re.fullmatch(
            r"[A-Za-z0-9_-]{11}", idv
        ):
            continue
        t = hora(entry.findtext("{*}published"))
        titulo = entry.findtext("{*}title")
        if t and titulo and timedelta(0) <= agora - t <= timedelta(hours=48):
            doc = fontes.evento(
                nome, titulo, "https://www.youtube.com/watch?v=" + idv, agora, instante=t
            )
            doc.update(canal="video")
            out.append(doc)
    return out[:5]


def _release(nome, bruto, agora):
    d = json.loads(bruto)
    repo, s = _RELEASE[nome]
    if not isinstance(d, dict):
        raise ValueError
    url = d["html_url"]
    t = hora(d["published_at"])
    if not t or not link(url) or not url.startswith(f"https://github.com/{repo}/releases/tag/"):
        raise ValueError
    if t > agora or agora - t > timedelta(hours=72) or d.get("draft") or d.get("prerelease"):
        return []
    e = fontes.evento(
        nome, "Versão publicada · " + str(d["tag_name"])[:64], url, agora, s, instante=t
    )
    e.update(canal="software")
    return [e]


# Termos de busca, não confirmação de vínculo com o emissor. Siglas como
# ON, MA, SOL, LINK e ICE só valem com contexto explícito de mercado.
_NOMES = {
    r"bitcoin(?! cash)|btc": "BTC-USD",
    r"bitcoin cash|bch": "BCH-USD",
    r"ethereum(?! classic)|ether|eth": "ETH-USD",
    "solana": "SOL-USD",
    "chainlink": "LINK-USD",
    "dogecoin": "DOGE-USD",
    "avax": "AVAX-USD",
    "cardano": "ADA-USD",
    "litecoin": "LTC-USD",
    "xrp": "XRP-USD",
    "polkadot": "DOT-USD",
    "uniswap": "UNI-USD",
    "sui network": "SUI-USD",
    "petrobras": "PETR4.SA PETR3.SA PBR",
    "banco do brasil": "BBAS3.SA",
    "vale s a|mineradora vale": "VALE3.SA VALE",
    "itau unibanco": "ITUB4.SA ITUB",
    "embraer": "EMBJ3.SA EMBJ",
    "bradesco": "BBDC3.SA BBDC4.SA BBD",
    "itausa": "ITSA4.SA",
    "banco btg pactual": "BPAC11.SA",
    "banco santander brasil|santander brasil": "SANB11.SA",
    "magazine luiza|magalu": "MGLU3.SA",
    "localiza rent a car|localiza aluguel de carros": "RENT3.SA",
    "klabin": "KLBN11.SA",
    "braskem": "BRKM5.SA",
    "sabesp": "SBSP3.SA",
    "eletrobras|axia energia": "AXIA3.SA",
    "equatorial energia": "EQTL3.SA",
    "engie brasil": "EGIE3.SA",
    "companhia siderurgica nacional": "CSNA3.SA",
    "ambev": "ABEV3.SA",
    "rede d or": "RDOR3.SA",
    "prio energia|petrorio": "PRIO3.SA",
    "nvidia": "NVDA",
    "microsoft": "MSFT",
    "tesla": "TSLA",
    "apple": "AAPL",
    "alphabet|google": "GOOG GOOGL",
    "amazon": "AMZN",
    "meta platforms": "META",
    "netflix": "NFLX",
    "micron technology": "MU",
    "advanced micro devices": "AMD",
    "nubank": "NU",
    "wti|west texas intermediate": "CL=F",
    "eur usd": "EURUSD=X",
    "gbp usd": "GBPUSD=X",
    "usd brl": "BRL=X",
}
_ENTIDADES = [(re.compile(r"\b(?:" + nome + r")\b"), ids.split()) for nome, ids in _NOMES.items()]
_MACRO = re.compile(
    r"\b(selic|ipca|copom|banco central|bc do brasil|juros|inflacao|inflation|tarifas|"
    r"pib|gdp|payrolls?|fomc|federal reserve|fed|interest rates?|tariffs?|petroleo|"
    r"crude oil|brent|opec|opep|gold|ouro|ibovespa|dolar|treasuries|nasdaq)\b"
)
_GRUPO = re.compile(r"\b(crypto|cripto|criptomoedas?|cryptocurrenc(?:y|ies)|stablecoins?)\b")
_COOLDOWN = {}
_LOCK = Lock()
_PRIMEIRO = OrderedDict()  # Primeira observação nesta execução do serviço, sem conteúdo externo.


def _marcar(chave, instante):
    with _LOCK:
        visto = _PRIMEIRO.setdefault(chave, instante)
        _PRIMEIRO.move_to_end(chave)
        if len(_PRIMEIRO) > 2048:
            _PRIMEIRO.popitem(last=False)
        return visto


def _texto(s):
    s = html.unescape(str(s or ""))[:1600]
    s = re.sub(r"<[^>]*>|[\x00-\x1f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", s)
    return " ".join(s.split())[:270]


def _termos(texto):
    simples = unicodedata.normalize("NFD", texto.casefold())
    return " ".join(
        re.findall(r"[a-z0-9]+", "".join(c for c in simples if not unicodedata.combining(c)))
    )


def entidades(titulo, universo):
    """Relaciona até quatro símbolos. Uma manchete genérica não escolhe uma empresa."""
    candidatos = set()
    texto = _termos(titulo)
    for padrao, ativos in _ENTIDADES:
        if padrao.search(texto):
            candidatos.update(ativos)
    mencionados = {x.upper() + ".SA" for x in re.findall(r"\b([A-Z0-9]{4}\d{1,2})\b", titulo, re.I)}
    candidatos.update(mencionados)
    for sigla in re.findall(r"(?:\$|\bNASDAQ:\s*|\bNYSE:\s*)([A-Z]{1,5})\b", titulo):
        candidatos.update([sigla, sigla + "-USD"])
    # Não propagar a todas as classes uma notícia que especifica uma delas.
    raizes = {s[:4] for s in mencionados}
    candidatos = {x for x in candidatos if not x.endswith(".SA") or x[:4] not in raizes or x in mencionados}
    ids = sorted(universo & candidatos)
    if ids:
        return ids[:4]
    if _MACRO.search(texto):
        return ["GLOBAL"]
    if _GRUPO.search(texto) and any(s.endswith("-USD") for s in universo):
        return ["CRIPTO"]
    return []


def _data(valor):
    if not isinstance(valor, str):
        return None
    instante = hora(valor)
    if instante:
        return instante
    try:
        t = parsedate_to_datetime(valor)
        return t.astimezone(UTC) if t.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def _rss(nome, raw, agora, universo):
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", raw, re.IGNORECASE) or b"\x00" in raw:
        raise ValueError("XML externo")
    raiz = ElementTree.fromstring(raw)
    canal = raiz.find("channel")
    if canal is None:
        raise ValueError("RSS inesperado")
    host = urlsplit(CANAIS[nome]).hostname
    eventos = []
    itens = canal.findall("item")[:100]
    lidos = 0
    for item in itens:
        titulo = _texto(item.findtext("title"))
        t = _data(item.findtext("pubDate"))
        url = link((item.findtext("link") or "").strip())
        if not titulo or not t or urlsplit(url).hostname != host:
            continue
        lidos += 1
        if not agora - timedelta(hours=24) <= t <= agora:
            continue
        ids = entidades(titulo, universo)
        if (
            nome == "BoE · comunicados"
            and not ids
            and re.search(r"\b(MPC|monetary policy|bank rate)\b", titulo, re.IGNORECASE)
        ):
            ids = ["GBPUSD=X"] if "GBPUSD=X" in universo else []
        for s in ids:
            e = fontes.evento(nome, titulo, url, agora, s, t)
            e["canal"] = (
                "comunicado" if nome in ("BoE · comunicados", "Kraken · blog") else "imprensa"
            )
            eventos.append(e)
    if itens and not lidos:
        raise ValueError("RSS sem hora ou origem verificável")
    return sorted(eventos, key=lambda e: e["instante"], reverse=True)[:8]


def _incidentes(nome, raw, agora, universo):
    url = CANAIS[nome]
    corpo = json.loads(raw)
    itens = corpo["incidents"]
    if not isinstance(itens, list):
        raise TypeError("incidentes inválidos")
    eventos = []
    for x in itens[:100]:
        inicio = hora(x.get("created_at"))
        fim = hora(x.get("resolved_at"))
        if not inicio or inicio > agora:
            continue
        encerrado = bool(fim and inicio <= fim <= agora)
        critico = x.get("impact") in ("major", "critical") and not encerrado
        if not critico and agora - (fim if encerrado else inicio) > timedelta(hours=24):
            continue
        titulo = _texto(x.get("name"))
        codigo = str(x.get("id", ""))
        if not titulo or not re.fullmatch("[a-zA-Z0-9_-]{1,60}", codigo):
            continue
        status = "Resolvido" if encerrado else "Sem encerramento confirmado"
        # A Kraken é uma plataforma. Uma falha nela não comprova pane na rede.
        s = "SOL-USD" if nome.startswith("Solana") else "CRIPTO"
        ref = "https://" + urlsplit(url).hostname + "/incidents/" + codigo
        e = fontes.evento(nome, f"{status} · {titulo}", ref, agora, s, inicio)
        e.update(
            canal="incidente",
            critico=critico,
            fato_id=nome + "-" + codigo,
            resolvido_em=iso(fim) if encerrado else None,
        )
        eventos.append(e)
    return sorted(eventos, key=lambda e: (e["critico"], e["instante"]), reverse=True)[:5]


def _ical(nome, texto, agora, universo):
    eventos = []
    if "BEGIN:VCALENDAR" not in texto or "END:VCALENDAR" not in texto:
        raise ValueError("iCalendar inválido")
    achou = False
    for bloco in re.findall(
        r"BEGIN:VEVENT(.*?)END:VEVENT", re.sub(r"\r?\n[ \t]", "", texto), re.DOTALL
    ):
        campos = {}
        for linha in bloco.splitlines():
            campo, _, valor = linha.partition(":")
            campos[campo.split(";")[0].upper()] = (campo.upper(), valor.strip())
        if campos.get("STATUS", ("", ""))[1].upper() == "CANCELLED":
            continue
        titulo = _texto(campos.get("SUMMARY", ("", ""))[1].replace(r"\,", ","))
        if not re.search(
            r"\b(GDP|Gross Domestic Product|Personal Income and Outlays|Employment Situation|"
            r"Consumer Price Index|Producer Price Index|Job Openings)\b",
            titulo,
            re.IGNORECASE,
        ):
            continue
        achou = True
        campo, inicio = campos["DTSTART"]
        if inicio.endswith("Z"):
            t = datetime.strptime(inicio, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        elif re.search(r'TZID="?(AMERICA/NEW_YORK|US/EASTERN|EASTERN STANDARD TIME)"?(;|$)', campo):
            t = fontes._ny_local(datetime.strptime(inicio, "%Y%m%dT%H%M%S"))
        else:
            raise ValueError("Fuso não verificável")
        if agora - timedelta(hours=1) <= t <= agora + timedelta(days=45):
            e = fontes._agenda(agora, nome[7:], titulo, t, CANAIS[nome], "US")
            if inicio.endswith("Z"):
                e["fuso"] = "UTC"
                e["titulo"] = e["titulo"].replace(" ET)", " UTC)")
            eventos.append(e)
    if not achou:
        raise ValueError("Calendário sem divulgação reconhecida")
    return sorted(eventos, key=lambda e: e["agendado_em"])[:10]


def _dia(ano, mes, dia):
    return datetime(int(ano), fontes._MESES.index(mes.title()) + 1, int(dia))


def _agenda_europa(nome, texto, agora, universo):
    # Apenas datas explicitamente confirmadas. Não presumir a hora de divulgação.
    if nome == "Agenda BoE":
        datas = set()
        for ano, tabela in re.findall(
            r"<h2>\s*(\d{4}) confirmed dates\s*</h2>\s*<table>(.*?)</table>",
            texto,
            re.IGNORECASE | re.DOTALL,
        ):
            for linha in re.findall(r"<tr[^>]*>(.*?)</tr>", tabela, re.DOTALL | re.IGNORECASE):
                linha = _texto(linha)
                m = re.search(r"\b(\d{1,2}) ([A-Za-z]+)\b", linha)
                if m and "MPC" in linha:
                    datas.add(_dia(ano, m[2], m[1]).date())
        simbolo, pais = "GBPUSD=X", "GB"
    else:
        linha = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto)).split())
        dias = re.findall(
            r"(\d\d/\d\d/\d{4}) Governing Council of the ECB: monetary policy meeting [^/]{0,130}?\(Day 2\)",
            linha,
        )
        datas = {datetime.strptime(d, "%d/%m/%Y").date() for d in dias}
        simbolo, pais = "EURUSD=X", "EU"
    if not datas:
        raise ValueError("Agenda não reconhecida")
    out = []
    for dia in sorted(datas):
        if agora.date() - timedelta(days=1) <= dia <= agora.date() + timedelta(days=60):
            e = fontes.evento(
                nome[7:],
                f"Decisão monetária · {dia:%d/%m/%Y} · conferir hora",
                CANAIS[nome],
                agora,
                simbolo,
                referencia=str(dia),
                agenda=True,
            )
            e.update(pais=pais, fuso="Hora não publicada", agendado_em=None, apos=False)
            out.append(e)
    return out


def _data_eia(celula):
    m = re.fullmatch(r"([A-Za-z]+) (\d{1,2}), (\d{4})", celula)
    if not m:
        raise ValueError("Data da EIA inválida")
    return _dia(m[3], m[1], m[2])


def _eia(nome, texto, agora, universo):
    """Lê a regra e as exceções da própria EIA. Não extrapola os anos publicados."""
    plano = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto)).split())
    if "10:30 a.m. eastern time on Wednesday" not in plano or "Alternate release date" not in plano:
        raise ValueError("Regra da EIA mudou")
    excecoes = {}
    anos = set()
    for linha in re.findall(r"<tr\b[^>]*>(.*?)</tr>", texto, re.DOTALL | re.IGNORECASE):
        v = [
            _texto(x)
            for x in re.findall(r"<td\b[^>]*>(.*?)</td>", linha, re.DOTALL | re.IGNORECASE)
        ]
        if not v or not re.match(r"[A-Za-z]+ \d", v[0]):
            continue
        fim, divulgacao = map(_data_eia, v[:2])
        hora_local = re.fullmatch(r"(\d\d?):(\d\d) ([ap])\.m\.", v[3], re.IGNORECASE)
        if not hora_local or fim.weekday() != 4 or not 0 < (divulgacao - fim).days <= 10:
            raise ValueError("Exceção da EIA não verificável")
        h = int(hora_local[1]) % 12 + (12 if hora_local[3].lower() == "p" else 0)
        excecoes[fim] = divulgacao.replace(hour=h, minute=int(hora_local[2]))
        anos.add(fim.year)
    if agora.year not in anos:
        raise ValueError("Exceções da EIA sem cobertura anual")
    out = []
    for dias in range(-10, 16):
        sexta = datetime.combine(agora.date() + timedelta(days=dias), datetime.min.time())
        if sexta.weekday() != 4 or sexta.year not in anos:
            continue
        t = fontes._ny_local(excecoes.get(sexta, sexta + timedelta(days=5, hours=10, minutes=30)))
        if agora - timedelta(hours=1) <= t <= agora + timedelta(days=15):
            for s in sorted({"USO", "CL=F"} & universo):
                e = fontes._agenda(
                    agora, "EIA", "Estoques semanais de petróleo", t, CANAIS[nome], "US"
                )
                e["simbolo"] = s
                e["id"] = fontes.evento(
                    "EIA", e["titulo"], e["url"], agora, s, referencia=e["referencia"], agenda=True
                )["id"]
                out.append(e)
    return out


_CACHE_CD = {}


def _ler(nome):
    """Janela curta por origem, sem repetir 403, 429 ou falha de TLS na mesma coleta."""
    url = CANAIS[nome]
    cotacoes._ritmo(url)
    req = Request(url, headers={"User-Agent": "MesaIntradiaria-Pesquisa/4.0"})
    try:
        with build_opener(fontes.Direto).open(req, timeout=4.5) as resposta:
            dados = resposta.read(2_500_001)
    except URLError as exc:
        if nome != "Agenda BCE":
            raise
        dados = apoio.bce_windows(exc)
    if len(dados) > 2_500_000:
        raise ValueError("Resposta muito grande")
    return dados


def _consultar(nome, agora, universo):
    with _LOCK:
        prazo, detalhe = _COOLDOWN.get(nome, (0, ""))
    if prazo > monotonic():
        return [], f"Indisponível ({detalhe} · pausa de consultas)"
    if codigo := apoio.pausa(nome):
        return [], f"Indisponível (HTTP {codigo} · pausa de consultas)"
    try:
        estado = ""
        with _LOCK:
            cache = _CACHE_CD.get(nome)
        if cache and cache[0] > monotonic() and hora(cache[2]) <= agora:
            _, bruto, visto = cache
            estado = " · RSS em cache de " + visto
        else:
            bruto = _ler(nome)
            visto = iso(datetime.now(UTC))
        if nome == "Agenda Fed NY":
            itens, resumo = apoio.calendario_ny(bruto, agora)
        elif nome == "Fed · discursos":
            itens = apoio.discursos(bruto, agora, _texto, _data)
        elif nome in _VIDEO:
            itens = _video(nome, bruto, agora)
        elif nome in _RELEASE:
            itens = _release(nome, bruto, agora)
        elif nome.startswith("Agenda "):
            parser = {"Agenda BEA": _ical, "Agenda BLS": _ical, "Agenda EIA": _eia}.get(
                nome, _agenda_europa
            )
            itens = parser(nome, bruto.decode("utf-8-sig"), agora, universo)
        elif nome.endswith("incidentes"):
            itens = _incidentes(nome, bruto, agora, universo)
        else:
            itens = _rss(nome, bruto, agora, universo)
        for x in itens:
            x.setdefault("canal", "agenda")
            x.update(
                pista=True,
                elegivel_como_evidencia=False,
                publicado_em=x["instante"] or None,
                consultado_em=visto,
                primeira_observacao=_marcar(x["id"], visto),
            )
        if nome == "Agenda Fed NY":
            return itens, resumo
        if nome == "CoinDesk" and not estado:
            with _LOCK:
                _CACHE_CD[nome] = monotonic() + 180, bruto, visto
        return itens, (f"{len(itens)} registros" if itens else "Sem registro no recorte") + estado
    except HTTPError as exc:
        detalhe = "HTTP " + str(exc.code)
        pausa = 300 if exc.code in (403, 429, 503) else 60
        if exc.code in (429, 503):
            espera = exc.headers.get("Retry-After", "") if exc.headers else ""
            if re.fullmatch(r"\d{1,9}", espera):
                pausa = max(pausa, int(espera))
            elif t := _data(espera):
                pausa = max(pausa, (t - datetime.now(UTC)).total_seconds())
            apoio.pausa(nome, pausa, exc.code)
        exc.close()
    except (TimeoutError, ConnectionError, URLError) as exc:
        tls = isinstance(getattr(exc, "reason", exc), ssl.SSLError)
        detalhe, pausa = ("certificado TLS", 300) if tls else ("conexão ou tempo esgotado", 15)
    except (ValueError, KeyError, IndexError, TypeError, ElementTree.ParseError):
        detalhe, pausa = "formato ou horário não verificável", 45
    with _LOCK:
        _COOLDOWN[nome] = monotonic() + pausa, detalhe
    return [], f"Indisponível ({detalhe})"


def deduplicar(itens):
    """Uma repetição ou republicação literal não passa a contar como outra fonte."""
    vistos, saida = {}, []
    for e in sorted(itens, key=lambda x: (x["instante"], x["fonte"], x["id"])):
        chaves = [(e["simbolo"], "fato", e["fato_id"])]
        if e.get("canal") in ("imprensa", "comunicado"):
            titulo = re.sub(r"[^\w%+-]+", " ", e["titulo"].casefold()).strip()
            chaves.extend([(e["simbolo"], "url", link(e["url"])), (e["simbolo"], "titulo", titulo)])
        original = next((vistos[k] for k in chaves if k in vistos), None)
        if original:
            original["repeticoes"] = original.get("repeticoes", 0) + 1
        else:
            saida.append(e)
        for k in chaves:
            vistos[k] = original or e
    return saida


def coletar(agora, simbolos, progresso=None):
    """Lê fontes gratuitas em paralelo. O corte de publicação é o início da amostra."""
    if agora.tzinfo is None:
        raise ValueError("Data sem fuso")
    universo = set(simbolos) & set(cotacoes._ATIVOS)
    cripto = any(s.endswith("-USD") for s in universo)
    tarefas = set(CANAIS) - {"Agenda Fed NY"}
    tarefas.difference_update(n for n, (_, s) in _RELEASE.items() if s not in universo)
    if not cripto:
        tarefas.difference_update(
            {"Kraken · blog", "Kraken · incidentes", "CoinDesk", "Cointelegraph", "Decrypt"}
        )
    if "SOL-USD" not in universo:
        tarefas.discard("Solana · incidentes")
    if "GBPUSD=X" not in universo:
        tarefas.difference_update({"Agenda BoE", "BoE · comunicados"})
    if "EURUSD=X" not in universo:
        tarefas.discard("Agenda BCE")
    if not {"USO", "CL=F"} & universo:
        tarefas.discard("Agenda EIA")
    status, itens = {}, []
    with ThreadPoolExecutor(max_workers=8) as pool:
        pendentes = {
            pool.submit(_consultar, n, agora.astimezone(UTC), universo): n for n in sorted(tarefas)
        }
        for job in as_completed(pendentes):
            nome = pendentes[job]
            try:
                grupo, status[nome] = job.result()
                itens.extend(grupo)
            except Exception as exc:  # noqa: BLE001 - isolar falhas de provedores externos
                status[nome] = f"Indisponível ({type(exc).__name__})"
            if progresso:
                progresso(nome)
    if status.get("Agenda BLS", "").startswith(("Indisponível", "Sem registro")):
        try:
            grupo, status["Agenda Fed NY"] = _consultar("Agenda Fed NY", agora, universo)
            itens.extend(grupo)
        except Exception:
            status["Agenda Fed NY"] = "Indisponível (agenda alternativa)"
        if progresso:
            progresso("Agenda Fed NY")
    for nome, canal in _VIDEO.items():
        if not apoio.api_ativa() or not status.get(nome, "").startswith("Indisponível"):
            continue
        chave = nome.split(" · ")[1] + " · API de vídeos"
        try:
            grupo = apoio.videos_api(canal, agora, nome)
            visto = iso(datetime.now(UTC))
            for x in grupo:
                x.update(
                    pista=True,
                    elegivel_como_evidencia=False,
                    publicado_em=x["instante"],
                    consultado_em=visto,
                    primeira_observacao=_marcar(x["id"], visto),
                )
            itens.extend(grupo)
            status[chave] = f"{len(grupo)} registros" if grupo else "Sem registro no recorte"
        except Exception:
            status[chave] = "Indisponível (consulta opcional)"
    return deduplicar(itens), dict(sorted(status.items()))
