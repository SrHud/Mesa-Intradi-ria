"""Consultas opcionais e manuais via Codex MCP. Nenhuma chave passa pelo painel."""

from pathlib import Path
from datetime import datetime, UTC, timedelta
import json, re, math
import cotacoes as c
import fontes
import motor as m

DIR = Path(__file__).resolve().with_name("dados")
ATORES = {
    "agenda": ("apify-calendar", "superslowsloth/investingcom-calendar"),
    "noticias": ("apify-news", "one_dollar_store/google-news-articles-scraper"),
    "reddit": ("apify", "harshmaur/reddit-scraper"),
    "lite": ("apify-reddit-lite", "trudax/reddit-scraper-lite"),
}
NOMES = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "AVAX": "Avalanche",
    "XRP": "XRP",
    "NVDA": "NVIDIA",
    "AAPL": "Apple",
    "TSLA": "Tesla",
    "MSFT": "Microsoft",
    "PETR4": "Petrobras",
    "ITUB4": "Itaú",
    "BBDC4": "Bradesco",
    "BBAS3": "Banco do Brasil",
    "EMBJ3": "Embraer",
    "VALE3": "Vale SA",
    "GC=F": "gold futures",
    "CL=F": "WTI crude",
    "BRL=X": "USD/BRL",
    "EURUSD=X": "EUR/USD",
    "GBPUSD=X": "GBP/USD",
    "BCH": "Bitcoin Cash",
    "LINK": "Chainlink",
}


def consulta(tipo, s):
    if tipo not in ATORES or not isinstance(s, str) or s not in c._ATIVOS:
        raise ValueError("Escolha um serviço e um símbolo da V4.")
    base = s.removesuffix(".SA").removesuffix("-USD")
    termo = NOMES.get(base, base if s.endswith(".SA") else "$" + base)
    if tipo == "agenda":
        return dict(
            startDate="today",
            endDate="+1 days",
            currencies=["EUR", "GBP", "USD", "BRL"],
            minImportance="high",
            maxItems=20,
        )
    if tipo == "noticias":
        return dict(
            queries=[termo],
            topics=[],
            locations=[],
            timeRange="1h",
            edition="BR:pt-419" if s.endswith(".SA") else "US:en",
            maxItemsPerQuery=15,
            maxItems=15,
        )
    if tipo == "reddit":
        return dict(
            searchTerms=[termo],
            searchSort="new",
            searchTime="hour",
            searchPosts=True,
            searchComments=False,
            searchCommunities=False,
            startUrls=[],
            subredditUrls=[],
            maxPostsCount=20,
            crawlCommentsPerPost=False,
            aiAnalysis=False,
            includeNSFW=False,
        )
    return dict(
        searches=[termo],
        startUrls=[],
        ignoreStartUrls=True,
        sort="new",
        time="hour",
        maxItems=20,
        maxPostCount=20,
        searchPosts=True,
        searchUsers=False,
        searchCommunities=False,
        searchComments=False,
        skipComments=True,
        includeNSFW=False,
        skipUserPosts=True,
        maxRequestRetries=1,
    )


def _hora(v):
    if isinstance(v, str) and not v.isdigit():
        try:
            return m.hora(v)
        except (ValueError, TypeError, OverflowError):
            return None
    try:
        n = float(v)
        if not math.isfinite(n):
            return None
        return datetime.fromtimestamp(n / 1000 if n > 1e12 else n, UTC)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _bater(s, t):
    b = s.removesuffix(".SA").removesuffix("-USD")
    nome = NOMES.get(b)
    palavras = [nome] if nome else []
    if (
        b
        not in {
            "NOW",
            "ON",
            "IT",
            "ALL",
            "SO",
            "ICE",
            "AI",
            "META",
            "SOL",
            "LINK",
            "NET",
            "APP",
            "CAT",
            "ARM",
            "COST",
            "A",
            "BA",
            "COIN",
            "GE",
            "MA",
            "MO",
            "C",
            "AA",
            "T",
        }
        and len(b) >= 3
    ):
        palavras.append(b)
    return bool(
        re.search(r"(?<!\w)\$" + re.escape(b) + r"\b", t, re.I)
        or any(re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", t, re.I) for f in palavras)
    )


def _texto(v, n=224):
    return " ".join(v.split())[:n] if type(v) is str else ""


def normalizar(tipo, s, itens, agora):
    docs, textos, vistos = [], [], set()
    nomes = set()
    identificados = 0
    for x in itens[:20]:
        if type(x) is not dict:
            continue
        if tipo == "agenda":
            t = _hora(x.get("occurrence_time"))
            moeda = x.get("currency")
            nome = _texto(x.get("name") or x.get("calendar_name"))
            if (
                not t
                or not nome
                or not agora - timedelta(hours=2) <= t <= agora + timedelta(days=2)
            ):
                continue
            if x.get("importance") != "high" or moeda not in ("BRL", "USD", "EUR", "GBP"):
                continue
            alvo = {"EUR": "EURUSD=X", "GBP": "GBPUSD=X"}.get(moeda, "GLOBAL")
            doc = fontes.evento(
                "Investing.com",
                moeda + " · " + nome,
                "https://www.investing.com/economic-calendar/",
                agora,
                alvo,
                referencia=str(t.date()),
                agenda=True,
            )
            doc.update(
                agendado_em=m.iso(t),
                pais={"BRL": "BR", "EUR": "EU", "GBP": "GB", "USD": "US"}[moeda],
                canal="agenda",
            )
            for campo in ("actual", "forecast", "previous", "revised"):
                v = x.get(campo)
                if (
                    type(v) in (int, float)
                    and math.isfinite(v)
                    and (campo != "actual" or t <= agora)
                ):
                    doc[campo] = v
        elif tipo == "noticias":
            t = _hora(x.get("publishedAt"))
            url = x.get("url") or x.get("link") or x.get("articleUrl") or x.get("googleNewsUrl")
            titulo = _texto(x.get("title"))
            if (
                not t
                or not timedelta(0) <= agora - t <= timedelta(hours=2)
                or not _bater(s, titulo)
            ):
                continue
            if not isinstance(url, str) or not m.link(url) or len(url) > 1600:
                continue
            doc = fontes.evento(
                "Google News", titulo, url, agora, s, instante=t, origem=_texto(x.get("source"), 60)
            )
            doc.update(canal="imprensa")
        else:
            t = next(
                (
                    d
                    for k in (
                        "createdAt",
                        "createdUtc",
                        "created_utc",
                        "created",
                        "timestamp",
                        "date",
                        "createdAtISO",
                    )
                    if (d := _hora(x.get(k)))
                ),
                None,
            )
            texto = " ".join(_texto(x.get(k), 600) for k in ("title", "body", "text", "selftext"))
            if t and timedelta(0) <= agora - t <= timedelta(minutes=30) and _bater(s, texto):
                autor = x.get("author") or x.get("username") or x.get("userName")
                if isinstance(autor, dict):
                    autor = autor.get("name") or autor.get("username")
                if (
                    isinstance(autor, str)
                    and re.fullmatch(r"[a-zA-Z0-9_-]{2,35}", autor)
                    and autor.casefold() not in ("unknown", "deleted", "automoderator")
                ):
                    nomes.add(autor.casefold())
                    identificados += 1
                textos.append(
                    re.sub(r"\W+", " ", re.sub(r"https?://\S+", "", texto.lower())).strip()
                )
            continue
        doc.update(pista=True, elegivel_como_evidencia=False, primeira_observacao=m.iso(agora))
        if doc["id"] not in vistos:
            vistos.add(doc["id"])
            docs.append(doc)
    if tipo in ("reddit", "lite"):
        if not textos:
            return []
        # Rótulos explícitos em textos distintos. Não inferir intenção de autores, ironia ou preço.
        alta = baixa = 0
        for texto in set(textos):
            if re.search(r"\b(?:not|no|never|não|nao|sem|if|se|was|era|isn|aren|não sou)\b", texto):
                continue
            positivo = bool(
                re.search(
                    r"\b(?:i am bullish|i m bullish|sou otimista|estou otimista|estou comprado|i am long)\b",
                    texto,
                )
            )
            negativo = bool(
                re.search(
                    r"\b(?:i am bearish|i m bearish|sou pessimista|estou pessimista|estou vendido|i am short)\b",
                    texto,
                )
            )
            if positivo != negativo:
                alta += int(positivo)
                baixa += int(negativo)
        resultado = dict(
            simbolo=s, fim=m.iso(agora), mencoes=len(textos), originais=len(set(textos))
        )
        if len(textos) >= 10 and identificados == len(textos):
            resultado["autores"] = len(nomes)
        if alta + baixa >= 10:
            resultado.update(otimistas=alta, pessimistas=baixa)
        return [resultado]
    return docs


def gravar(tipo, s, itens, agora):
    from mesa import gravar_json

    normal = normalizar(tipo, s, itens, agora)
    DIR.mkdir(exist_ok=True)
    if tipo in ("reddit", "lite"):
        arq = DIR / "reddit_agregado.json"
        anterior = json.loads(arq.read_text(encoding="utf8")) if arq.exists() else []
        outros = [
            v
            for v in anterior
            if v.get("simbolo") != s
            and (t := _hora(v.get("fim")))
            and timedelta(0) <= agora - t <= timedelta(minutes=30)
        ]
        gravar_json(arq, outros + normal)
    else:
        arq = DIR / ("apify_agenda.json" if tipo == "agenda" else "apify_news_" + s + ".json")
        gravar_json(arq, dict(consulta=m.iso(agora), itens=normal))
    return len(normal)


def disponiveis(agora, nomes):
    docs, estados = [], {}
    caminhos = [DIR / "apify_agenda.json"] + [
        DIR / ("apify_news_" + s + ".json") for s in nomes if s in c._ATIVOS
    ]
    for arq in caminhos:
        if not arq.is_file():
            continue
        dados = json.loads(arq.read_text(encoding="utf8"))
        t = _hora(dados.get("consulta"))
        agenda = arq.name == "apify_agenda.json"
        nome = "Apify · agenda" if agenda else "Google News · " + arq.stem[11:]
        if not t or not timedelta(0) <= agora - t <= timedelta(minutes=30 if agenda else 15):
            estados[nome] = "Consulta vencida"
            continue
        relevantes = []
        for v in dados["itens"][:20]:
            if v["simbolo"] not in ("GLOBAL", *nomes):
                continue
            instante = _hora(v.get("agendado_em") if agenda else v.get("instante"))
            if not instante or not -timedelta(hours=2) <= instante - agora <= (
                timedelta(days=2) if agenda else timedelta(0)
            ):
                continue
            v.update(pista=True, elegivel_como_evidencia=False)
            relevantes.append(v)
        docs.extend(relevantes)
        estados[nome] = f"{len(relevantes)} pistas · consulta manual"
    return docs, estados


def executar(tipo, s):
    import conector4

    entrada = consulta(tipo, s)
    itens, run_id = conector4.executar(*ATORES[tipo], entrada)
    n = gravar(tipo, s, itens, datetime.now(UTC))
    return dict(recebidos=len(itens), aceitos=n, rodada=run_id)
