"""Proveniência determinística. Afirmações livres ainda passam pelo auditor independente."""

import math
import re
from datetime import timedelta
from urllib.parse import urlsplit

METRICAS = {
    "preco",
    "bid",
    "ask",
    "variacao_15m_pct",
    "variacao_60m_pct",
    "volume_relativo",
    "atr_14",
    "max_20",
    "min_20",
    "volume_horario",
    "forca_relativa",
    "vwap",
    "score",
}
CAMPOS_COTACAO = {"preco", "bid", "ask"}
ALIAS = {
    "BTC": ["bitcoin", "btc"],
    "ETH": ["eth", "ethereum", "ether"],
    "SOL": ["solana", "sol"],
    "AAPL": ["apple"],
    "MSFT": ["microsoft"],
    "NVDA": ["nvidia"],
    "TSLA": ["tesla"],
    "PETR4": ["petrobras"],
    "ITUB4": ["itaú", "itau"],
    "BBAS3": ["banco do brasil"],
    "VALE3": ["vale"],
    "GLD": ["spdr gold"],
    "USO": ["united states oil fund"],
}


def base(url):
    h = (urlsplit(url).hostname or "").removeprefix("www.").lower().rstrip(".")
    for suf in ("gov.br", "com.br", "co.uk", "com.au", "org.br"):
        if h.endswith("." + suf):
            return ".".join(h.split(".")[-3:])
    return ".".join(h.split(".")[-2:])


def familia(url):
    h = base(url)
    return {
        "federalreserve.gov": "fed",
        "stlouisfed.org": "fed",
        "bcb.gov.br": "bcb",
        "ibge.gov.br": "ibge",
        "sec.gov": "sec",
        "cvm.gov.br": "cvm",
        "coinbase.com": "coinbase",
        "kraken.com": "kraken",
    }.get(h, h)


def normal(s):
    return " ".join(s.casefold().split())


def citado(simbolo, trecho):
    ticker = simbolo.split(".")[0].split("-")[0].split("=")[0]
    if "-" not in simbolo and "=" not in simbolo and len(ticker) <= 3:
        # Palavras como O, ON ou DE e siglas de três letras não bastam para identificar uma empresa.
        exp = r"(?:\$|\b(?:NYSE|NASDAQ|AMEX|B3)\s*:\s*)" + re.escape(ticker) + r"(?!\w)"
        return bool(re.search(exp, trecho, re.I)) or any(
            re.search(r"(?<!\w)" + re.escape(nome) + r"(?!\w)", trecho, re.I)
            for nome in ALIAS.get(ticker, [])
            if nome.casefold() != ticker.casefold()
        )
    if simbolo.endswith("=X"):
        aliases = (
            [ticker, ticker[:3] + "/" + ticker[3:]] if len(ticker) == 6 else ["usd/brl", "usdbrl"]
        )
    else:
        aliases = [ticker, *ALIAS.get(ticker, [])]
    return any(re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", trecho, re.I) for k in aliases if k)


def provar(f, d, docs, web, agora, papel):
    from motor import hora, iso, link

    s = d.get("simbolo")
    chave = f["chave"].strip()
    if not s or f["simbolo"] != s or not d.get("valido"):
        raise ValueError("Símbolo ou cotação incompatível.")
    if chave.startswith("M:"):
        k = chave[2:]
        v = d.get(k)
        if k not in METRICAS or type(v) not in (int, float) or not math.isfinite(v):
            raise ValueError("Métrica ausente no retrato.")
        if f["trecho"] or f["url"] or f["instante"]:
            raise ValueError("Campos livres indevidos em métrica.")
        instante = d["instante"] if k in CAMPOS_COTACAO else d["fim_5m"]
        url = d["url"] if k in CAMPOS_COTACAO else d["url_candles"]
        oferta = d.get("oferta7") or d.get("oferta6")
        auxiliar = k in {"bid", "ask"} and isinstance(oferta, dict) and bool(oferta)
        if auxiliar:
            instante = oferta.get("instante")
            if not instante or not oferta.get("fonte") or oferta.get(k) != v:
                raise ValueError("Ponta sem fonte, hora ou valor verificável.")
            url = (
                "https://www.xpi.com.br/plataformas/"
                if d.get("oferta7")
                else (
                    "https://docs.alpaca.markets/us/reference/stocksnapshots-1"
                    if oferta.get("via") == "iex"
                    else None
                )
            )
        if k in {"volume_horario", "forca_relativa", "vwap", "score"}:
            instante = d.get("radar_em") or instante
            if k in {"volume_horario", "vwap"}:
                url = d.get("url_historico") or url
        local = auxiliar and oferta.get("via") == "arquivo" and url is None
        if not hora(instante) or hora(instante) > agora or not (local or link(url)):
            raise ValueError("Métrica sem origem ou com hora inválida.")
        return dict(
            chave=chave,
            simbolo=s,
            url=url,
            instante=instante,
            origem="mercado",
            familia="oferta · " + oferta["fonte"] if auxiliar else familia(url),
            fato=f"{s} · {k} = {v:g} em {instante}" + (" · " + oferta["fonte"] if auxiliar else ""),
        )
    if chave.startswith("D:"):
        doc = docs.get(chave[2:])
        if doc and (doc.get("pista") or doc.get("elegivel_como_evidencia") is False):
            raise ValueError("Pista de pesquisa sem comprovação primária.")
        if not doc or doc.get("horario_incerto") or f["trecho"] or f["url"] or f["instante"]:
            raise ValueError("Documento ausente ou alterado.")
        if doc["simbolo"] not in (s, "GLOBAL") and not (
            doc["simbolo"] == "CRIPTO" and d["classe"] == "cripto"
        ):
            raise ValueError("Documento de outro instrumento.")
        if papel == "sentimento" or (
            papel == "noticias" and doc["simbolo"] == "GLOBAL" and d["classe"].startswith("acao")
        ):
            raise ValueError("O documento não sustenta esta especialidade.")
        ts = hora(doc["instante"])
        if (
            not link(doc["url"])
            or not hora(doc["consultado_em"])
            or hora(doc["consultado_em"]) > agora
            or (ts and (ts > agora or agora - ts > timedelta(days=60)))
        ):
            raise ValueError("Documento sem procedência ou fora da janela.")
        if not ts:
            from datetime import date

            ref = date.fromisoformat(doc["referencia"])
            if not -90 <= (agora.date() - ref).days <= 75 or (
                ref > agora.date() and not doc["agenda"]
            ):
                raise ValueError("Referência fora da janela.")
        return dict(
            chave=chave,
            simbolo=s,
            url=doc["url"],
            instante=doc["instante"],
            referencia=doc["referencia"],
            origem="documento",
            familia=familia(doc["url"]),
            documento=doc["id"],
            fato_id=doc.get("fato_id", ""),
            fato=doc["titulo"],
            agenda=doc["agenda"],
        )
    if chave == "S" and papel == "sentimento":
        from datetime import date

        itens = d.get("sentimento_extra", {}).get("medidas", [])
        if f["trecho"] or f["url"] or f["instante"]:
            raise ValueError("Referência indevidamente alterada.")
        for x in itens:
            if (
                x["simbolo"] != s
                or x["local"]
                or not link(x["url"])
                or not hora(x["consultado_em"])
            ):
                continue
            if not 0 <= (agora - hora(x["consultado_em"])).total_seconds() <= 600:
                continue
            tipo = x["tipo"]
            if tipo == "short_interest" and x["origem"] == "FINRA":
                if not 0 <= (agora.date() - date.fromisoformat(x["referencia"])).days <= 35:
                    continue
            elif tipo == "cot_futuros" and x["origem"] == "CFTC":
                if (
                    urlsplit(x["url"]).hostname != "publicreporting.cftc.gov"
                    or not 0 <= (agora.date() - date.fromisoformat(x["referencia"])).days <= 14
                ):
                    continue
            elif tipo == "agressao_spot" and x["origem"] == "Coinbase":
                if (
                    not hora(x["instante"])
                    or not 0 <= (agora - hora(x["instante"])).total_seconds() <= 90
                ):
                    continue
            else:
                continue
            return dict(
                chave=chave,
                simbolo=s,
                url=x["url"],
                instante=x["instante"],
                referencia=x["referencia"],
                origem="documento",
                familia=familia(x["url"]),
                fato=x["fato"],
                consultado_em=x["consultado_em"],
                tipo=tipo,
                valor=x.get("valor"),
            )
        raise ValueError("Sem dado independente de posicionamento ou fluxo.")
    if chave == "P" and papel == "sentimento":
        book = d.get("derivativos") or {}
        instante = book.get("instante")
        url = book.get("url")
        if (
            f["trecho"]
            or f["url"]
            or f["instante"]
            or not hora(instante)
            or not link(url)
            or not 0 <= (agora - hora(instante)).total_seconds() <= 300
        ):
            raise ValueError("Derivativos sem horário verificável.")
        numeros = [
            f"{k}={v:g}" for k, v in book.items() if type(v) in (int, float) and math.isfinite(v)
        ]
        if not numeros:
            raise ValueError("Posicionamento indisponível.")
        return dict(
            chave=chave,
            simbolo=s,
            url=url,
            instante=instante,
            origem="documento",
            familia=familia(url),
            contrato=book.get("contrato"),
            funding=book.get("funding_relativo_pct"),
            fato=f"{s} · derivativo de referência · " + ", ".join(numeros),
        )
    if chave != "W":
        raise ValueError("Tipo de referência desconhecido.")
    url = link(f["url"])
    if url and (
        base(url)
        in {
            "reddit.com",
            "redd.it",
            "x.com",
            "twitter.com",
            "t.co",
            "bsky.app",
            "apewisdom.io",
            "facebook.com",
            "instagram.com",
            "stocktwits.com",
            "tiktok.com",
            "t.me",
            "telegram.org",
            "youtube.com",
            "youtu.be",
            "apify.com",
        }
        or urlsplit(url).hostname in {"news.google.com", "news.google.com.br"}
    ):
        raise ValueError("Rede social ou agregador é pista. Confirme no documento original.")
    if url and any(doc.get("pista") and link(doc.get("url")) == url for doc in docs.values()):
        raise ValueError("Manchete já marcada como pista. Confirme em outra origem.")
    trecho = normal(f["trecho"])
    t = hora(f["instante"])
    if not (url and t and timedelta(0) <= agora - t <= timedelta(hours=36)):
        raise ValueError("Publicação fora da janela de 36 horas ou sem data.")
    if not 30 <= len(trecho) <= 420 or len(trecho.split()) < 5 or not citado(s, trecho):
        raise ValueError("Trecho sem identificação verificável do ativo.")
    resultados = [
        item
        for item in web
        if link(item.get("url")) == url and trecho in normal(item.get("conteudo", ""))
    ]
    if not resultados or not any(hora(item.get("publicado")) == t for item in resultados):
        raise ValueError("Trecho ou hora sem correspondência na busca desta sessão.")
    return dict(
        chave="W",
        simbolo=s,
        url=f["url"],
        instante=iso(t),
        origem="web",
        familia=familia(url),
        fato=f["trecho"],
    )


def auditar(resposta, d, papel, web, contexto):
    refs = []
    for f in resposta["fontes"]:
        try:
            ref = provar(f, d, contexto["docs"], web, contexto["agora"], papel)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            ref = dict(
                origem="",
                fato="Bloqueada · " + str(exc),
                url="",
                familia="",
                chave=f.get("chave", ""),
            )
        refs.append(ref)
    ok = 1 <= len(refs) <= 4 and all(f["origem"] for f in refs)
    if papel in {"macro", "noticias", "sentimento"}:
        ok = ok and any(f["origem"] in {"documento", "web"} for f in refs)
    else:
        ok = ok and any(f["origem"] == "mercado" for f in refs)
    if papel == "sentimento":
        ok = (
            ok
            and any(f["chave"] in ("P", "S", "W") for f in refs)
            and any(f["origem"] == "mercado" for f in refs)
        )
    return refs, ok


def origens(fontes):
    """Cada documento, família ou relato duplicado representa no máximo uma origem."""
    from motor import link

    familias, textos, fatos, links = set(), set(), set(), set()
    resultados = set()
    for f in fontes:
        if f.get("origem") not in {"documento", "web"}:
            continue
        texto = normal(f["fato"])
        familia_fonte = f.get("familia")
        chave = f.get("fato_id") or f.get("documento")
        url = link(f.get("url"))
        palavras = frozenset(re.findall(r"[\w]+", texto))
        repetido = (
            familia_fonte in familias
            or not familia_fonte
            or (chave and chave in fatos)
            or (url and url in links)
            or any(
                palavras == outras
                or (
                    min(len(outras), len(palavras)) >= 6
                    and len(outras & palavras) / min(len(outras), len(palavras)) >= 0.85
                )
                for outras in textos
            )
        )
        familias.add(familia_fonte)
        textos.add(palavras)
        if url:
            links.add(url)
        if chave:
            fatos.add(chave)
        if not repetido:
            resultados.add(familia_fonte)
    return resultados


def obrigacoes(p):
    """O parecer pode apontar apenas para evidências previamente conferidas no seu item."""

    def chaves(prefixo, registro):
        return [
            f"{prefixo}{i}"
            for i, f in enumerate(registro.get("fontes", []), 1)
            if f.get("origem") and f.get("simbolo") == p.get("simbolo") and f.get("fato")
        ]

    autor = chaves("A", p)
    replica = chaves("R", p.get("contestacao", {}))
    obrigatorias = {"tese": autor, "regra": autor, "contestacao": replica, "alternativa": replica}
    for i, _ in enumerate(p.get("auditoria_inicial", {}).get("pendencias", []), 1):
        obrigatorias[f"pendencia_{i}"] = replica
    for i, v in enumerate(p.get("votos", []), 1):
        obrigatorias[f"parecer_{i}"] = chaves(f"V{i}.", v)
    return obrigatorias


def conferir_itens(p, parecer):
    obrigatorias = obrigacoes(p)
    itens = parecer.get("verificacoes", [])
    if len(itens) != len(obrigatorias) or {x["item"] for x in itens} != set(obrigatorias):
        return ["Verificação incompleta ou duplicada na auditoria final."]
    falhas = []
    for x in itens:
        chave = x["item"]
        if not x["ok"] or x["prova"] not in obrigatorias[chave] or len(x["motivo"].strip()) < 15:
            falhas.append(f"Sem prova individual suficiente para {chave}.")
    return falhas
