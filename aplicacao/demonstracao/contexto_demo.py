"""Calendário e noticiário públicos. As URLs são fixas, sem dados do terminal."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import json
import re
from time import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import fontes
import canais4
import social4

AGENDA = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
RSS = "https://www.fxstreet.com/rss/news"
_CACHE = {}
NOMES = {
    "USD": r"USD|US dollar|Fed|FOMC|greenback|US inflation|US GDP",
    "GBP": r"GBP|pound|sterling|BoE|Bank of England",
    "EUR": r"EUR|euro|ECB|Eurozone",
    "JPY": r"JPY|yen|BoJ|Bank of Japan",
    "CAD": r"CAD|Canadian dollar|Bank of Canada|loonie|BoC",
    "AUD": r"AUD|Australian dollar|Aussie|RBA",
    "NZD": r"NZD|New Zealand dollar|kiwi|RBNZ",
    "CHF": r"CHF|Swiss franc|SNB",
}


def _baixar(url):
    momento = time()
    item = _CACHE.get(url)
    if item and 0 <= momento - item[0] < (240 if url == AGENDA else 60):
        return item
    try:
        dados = fontes.ler(url, 2_000_000)
        if not dados:
            return (0, None)
        item = (time(), dados)
        _CACHE[url] = item
        return item
    except Exception:
        return (0, None)


def _fed():
    agora = datetime.now(UTC)
    try:
        docs = fontes._fed_mensal(agora)
        return time(), [doc for doc in docs if doc.get("agendado_em")]
    except Exception:
        return 0, None


def _oficial(nome, carregar):
    """Cache curto por fonte, sem renovar o carimbo de uma consulta anterior."""
    salvo = _CACHE.get(nome)
    if salvo and 0 <= time() - salvo[0] <= 180:
        return salvo
    try:
        resultado = carregar(datetime.now(UTC))
        _CACHE[nome] = time(), resultado
        return _CACHE[nome]
    except Exception:
        return 0, None


def _canal(nome):
    def ler(agora):
        universo = {s for s in fontes.c._ATIVOS if s.endswith(".SA")}
        itens, status = canais4._consultar(nome, agora, universo)
        if status.startswith("Indisponível"):
            raise ValueError
        return itens

    return _oficial(nome, ler)


def consultar():
    # Não há parâmetros relacionados à conta ou aos instrumentos visíveis nas URLs.
    with ThreadPoolExecutor(max_workers=5) as pool:
        fed = pool.submit(_fed)
        europa = {k: pool.submit(_canal, v) for k, v in
                  (("EUR", "Agenda BCE"), ("GBP", "Agenda BoE"))}
        return (*pool.map(_baixar, (AGENDA, RSS)), fed.result(),
                {k: v.result() for k, v in europa.items()})


def com_brasil(lotes):
    """Fontes brasileiras complementares, sempre com universo público fixo."""
    tarefas = {
        "CVM": lambda: _oficial("CVM", lambda t: fontes.cvm(t, sorted(fontes.CVM))),
        "IBGE": lambda: _oficial("IBGE", fontes.ibge),
        "Copom": lambda: _oficial("Copom", fontes._copom),
        "InfoMoney": lambda: _canal("InfoMoney"),
        "Agência Brasil": lambda: _canal("Agência Brasil"),
    }
    with ThreadPoolExecutor(max_workers=5) as pool:
        extras = dict(lotes[3] if len(lotes) > 3 else {})
        extras.update(zip(tarefas, pool.map(lambda fn: fn(), tarefas.values())))
        return (*lotes[:3], extras)


def _agenda(bruto, agora):
    if not bruto:
        return []
    itens = []
    try:
        for x in json.loads(bruto):
            t = datetime.fromisoformat(x["date"])
            if not t.tzinfo or x["impact"] not in (
                "High",
                "Medium",
                "Holiday",
                "Low",
                "Non-Economic",
            ):
                return []
            itens.append((x["country"], t.timestamp(), x["impact"], str(x["title"])[:135]))
    except (ValueError, TypeError, KeyError):
        return []
    # O recorte semanal tem de abranger a janela inteira. Não converter agenda vazia em confirmação.
    if (
        not itens
        or max(t for _, t, _, _ in itens) < agora + 1800
        or min(t for _, t, _, _ in itens) > agora
    ):
        return []
    return sorted(itens, key=lambda e: e[1])


def _noticias(bruto, agora):
    if not bruto or b"<!ENTITY" in bruto.upper() or b"<!DOCTYPE" in bruto.upper():
        return []
    try:
        root = ET.fromstring(bruto)
    except ET.ParseError:
        return []
    saida = []
    for x in root.findall(".//item")[:200]:
        try:
            d = parsedate_to_datetime(x.findtext("pubDate", ""))
            link = x.findtext("link", "").strip()
            titulo = " ".join(x.findtext("title", "").split())[:170]
            if (
                d.tzinfo
                and titulo
                and 0 <= agora - d.timestamp() <= 7200
                and urlsplit(link).scheme == "https"
                and urlsplit(link).hostname in ("www.fxstreet.com", "fxstreet.com")
            ):
                saida.append((d.timestamp(), titulo, link))
        except (ValueError, TypeError, OverflowError):
            continue
    return sorted(saida, reverse=True)


def _instante(valor):
    try:
        data = datetime.fromisoformat(valor)
        return data.timestamp() if data.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def _lote(extras, nome, agora):
    instante, docs = extras.get(nome, (0, None))
    if not 0 <= agora - instante <= 300 or not isinstance(docs, list):
        return None
    return docs


def _noticia(s, moedas, classe, feed, consultado, extras, agora):
    # Uma publicação sobre o dólar é contexto. Só o par exato ou ambas as moedas
    # identificadas permitem investigar uma notícia ligada diretamente à tese.
    itens, verificadas, incerta = [], [], False
    if classe == "forex":
        if feed:
            verificadas.append("FXStreet")
        for t, titulo, url in feed:
            if t > consultado:
                continue
            partes = sum(bool(re.search(r"\b(?:" + NOMES[m] + r")\b", titulo, re.I))
                         for m in moedas if m in NOMES)
            exato = re.search(r"\b" + s[:3] + r"[/\s-]?" + s[3:] + r"\b", titulo, re.I)
            if partes or exato:
                itens.append((bool(exato or partes == 2), t, titulo, url, "FXStreet", consultado))
    else:
        for fonte in ("CVM", "Agência Brasil", "InfoMoney"):
            if fonte == "CVM" and s + ".SA" not in fontes.CVM:
                continue
            docs = _lote(extras, fonte, agora)
            if docs is None:
                continue
            verificadas.append(fonte)
            for e in docs:
                if e.get("simbolo") != s + ".SA":
                    continue
                t = _instante(e.get("instante"))
                consulta = extras[fonte][0]
                if e.get("horario_incerto"):
                    incerta = True
                if t and 0 <= agora - t <= 7200 and t <= consulta:
                    itens.append((True, t, e["titulo"], e["url"], fonte, consulta))
        if s + ".SA" in fontes.CVM and "CVM" not in verificadas:
            incerta = True
        if verificadas:
            consultado = min(extras[k][0] for k in verificadas)
    vistos, eventos = set(), []
    for direta, t, titulo, url, fonte, consulta in sorted(itens, reverse=True):
        chave = re.sub(r"[\W_]+", "", titulo.casefold())[:130]
        if not chave or url in vistos or chave in vistos:
            continue
        vistos.update((url, chave))
        eventos.append(dict(fonte=fonte, titulo=titulo[:180], evento_s=t, url=url,
                            categoria="direta" if direta else "contexto", consulta_s=consulta))
        if len(eventos) == 4:
            break
    e = eventos[0] if eventos else {}
    ok = bool(verificadas) and not incerta
    motivo = e.get("titulo", "Consulta válida sem fato específico recente no recorte.")
    if not ok:
        motivo = ("CVM sem cobertura ou documento de hoje com horário incerto." if incerta
                  else "Sem noticiário verificável e recente para este mercado.")
    return dict(ok=ok, instante_s=e.get("consulta_s", consultado), bloqueio=not ok, lado="",
                fonte=" · ".join(verificadas) or ("FXStreet" if classe == "forex" else "CVM e imprensa"),
                categoria=e.get("categoria", "sem_evento") if ok else "indisponivel",
                motivo=motivo, url=e.get("url", RSS if classe == "forex" else "https://dados.cvm.gov.br/"),
                evento_s=e.get("evento_s"), eventos=eventos)


def montar(amostra, lotes, agora):
    (ta, bruto), (tn, feed), (tf, fed) = lotes[:3]
    extras = lotes[3] if len(lotes) > 3 else {}
    agenda = _agenda(bruto, agora) if 0 <= agora - ta <= 300 else []
    noticias = _noticias(feed, agora) if 0 <= agora - tn <= 300 else []
    macro, fluxo = {}, {}
    for d in amostra["instrumentos"]:
        s = d["simbolo"]
        fx = d["classe"] == "forex"
        moedas = (s[:3], s[3:]) if fx else ("BRL", "USD")
        paises = {m for m, _, _, _ in agenda}
        faltam = set(moedas) - paises
        risco, eventos, cobertura, avisos = [], [], ["Forex Factory"], []
        for moeda, t, impacto, nome in agenda:
            if moeda not in (*moedas, "ALL"):
                continue
            if -86400 <= t - agora <= 86400:
                eventos.append(dict(fonte="Forex Factory", moeda=moeda, titulo=nome,
                                    agendado_s=t, impacto=impacto))
            if impacto == "Holiday" and t - 1800 <= agora <= t + 86400:
                risco.append(f"{moeda} · {nome}")
            elif impacto in ("High", "Medium") and agora - 900 <= t <= agora + 1800:
                risco.append(f"{moeda} · {nome} · {datetime.fromtimestamp(t, UTC):%H:%M} UTC")
        oficiais = []
        if "USD" in moedas:
            if not isinstance(fed, list) or not 0 <= agora - tf <= 300:
                faltam.add("Fed")
            else:
                oficiais.append(("Fed", fed))
        for k in (("IBGE", "Copom") if not fx else [m for m in moedas if m in ("EUR", "GBP")]):
            docs = _lote(extras, k, agora)
            rotulo = {"EUR": "BCE", "GBP": "BoE"}.get(k, k)
            if docs is None or (k in ("IBGE", "Copom") and not docs):
                if not fx:
                    faltam.add(k)
                else:
                    avisos.append(rotulo + " sem verificação complementar")
                continue
            oficiais.append((rotulo, docs))
        if not fx and all(k in dict(oficiais) for k in ("IBGE", "Copom")):
            # A agenda local cobre o BRL mesmo quando o provedor semanal só lista USD.
            faltam.discard("BRL")
        for nome, docs in oficiais:
            cobertura.append(nome)
            for doc in docs:
                t = _instante(doc.get("agendado_em"))
                titulo = doc.get("titulo", "")[:130]
                if t and -900 <= t - agora <= 86400:
                    eventos.append(dict(fonte=nome, titulo=titulo, agendado_s=t))
                    if t <= agora + 1800:
                        risco.append(nome + " · " + titulo)
                elif not t and doc.get("referencia") in {
                    str(datetime.fromtimestamp(agora, fuso).date()) for fuso in (UTC, fontes.BR)
                }:
                    risco.append(nome + " · horário de hoje não confirmado")
        motivo = " · ".join(risco[:2]) if risco else (
            "Sem cobertura para " + ", ".join(sorted(faltam)) if faltam else
            "Sem evento médio ou alto no recorte consultado de 30 min."
        )
        macro[s] = dict(ok=not faltam, instante_s=ta, fonte=" · ".join(cobertura), url=AGENDA,
                        motivo=motivo, bloqueio=bool(risco or faltam), lado="", avisos=avisos,
                        eventos=sorted(eventos, key=lambda x:abs(x["agendado_s"]-agora))[:6])
        fluxo[s] = _noticia(s, moedas, d["classe"], noticias, tn, extras, agora)
    return dict(macro=macro, noticias=fluxo)


def social_local(amostra, agora):
    """Somente contagens agregadas locais. Sem consulta de perfis ou APIs pagas."""
    try:
        agregados, _ = social4._agregado(datetime.fromtimestamp(agora, UTC))
    except (TypeError, ValueError, KeyError, OSError, OverflowError):
        agregados = {}
    saida = {}
    for d in amostra["instrumentos"]:
        s = d["simbolo"]
        chaves = [s + ".SA"] if d["classe"] == "acao_br" else [s + "=X"]
        if s.startswith("USD"):
            chaves.append(s[3:] + "=X")
        item = next((agregados[k] for k in chaves if k in agregados), {})
        t = _instante(item.get("fim"))
        n, autores = item.get("mencoes", 0), item.get("autores") or 0
        ok = bool(t and 0 <= agora - t <= 300 and item.get("sentimento") is not None
                  and n >= 20 and autores >= max(5, n * 0.4) and not item.get("risco_repeticao"))
        saida[s] = dict(ok=ok, instante_s=t, mencoes=n, autores=autores, fontes=int(bool(item)),
                        saldo=item["sentimento"]/100 if ok else None,
                        motivo=(f"Reddit local · {n} menções de {autores} autores em agregado recente."
                                if ok else "Sem amostra social recente com diversidade verificável."))
    return saida
