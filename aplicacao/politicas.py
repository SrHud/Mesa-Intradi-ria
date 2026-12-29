"""A camada de risco só pode restringir os tetos definidos na política."""

import json
from hashlib import sha256
from statistics import StatisticsError, correlation

import decisao5
import motor as m


def versoes(cfg):
    agentes = sorted((m.BASE / "agentes").glob("*.md"))
    lote = agentes + [
        m.BASE / (nome + ".py")
        for nome in (
            "motor",
            "analistas",
            "auditoria",
            "politicas",
            "quantitativo",
            "cotacoes",
            "radar",
            "fontes",
            "b3_cvm",
            "mesa",
            "aprendizado",
            "sentimento",
            "gatilhos",
            "contexto3",
            "treinamento",
            "social4",
            "canais4",
            "reserva_us",
            "cobertura4",
            "fluxo4",
            "apify4",
            "conector4",
            "observacao4",
            "integracao4",
            "memoria5",
            "series5",
            "evidencia5",
            "decisao5",
            "social5",
            "estrategia6",
            "operacao6",
            "ofertas6",
            "laboratorio6",
            "professor6",
            "inteligencia7",
            "repositorio7",
            "mt5xp",
            "atualidade7",
        )
    ]
    base = sha256(
        json.dumps({k: v for k, v in cfg.items() if k != "laboratorio"}, sort_keys=True).encode()
    )
    lote.extend([m.BASE / "universo.json", m.BASE / "stream_social.cjs"])
    for arq in lote:
        base.update(arq.read_bytes())
    oficial = "8." + base.hexdigest()[:9]
    base.update(json.dumps(cfg["laboratorio"], sort_keys=True).encode())
    return oficial, "B." + base.hexdigest()[:9]


def variante(ctx):
    texto = (m.BASE / "Experimento.md").read_text(encoding="utf-8")
    digest = sha256((ctx["versao_lab"] + texto).encode()).hexdigest()[:9]
    return {**ctx, "variante": texto, "versao_lab": "V." + digest}


def fatores(s):
    setores = {
        "tecnologia": {
            "MSFT",
            "NVDA",
            "AMD",
            "AAPL",
            "AVGO",
            "GOOG",
            "GOOGL",
            "META",
            "TSM",
            "ASML",
        },
        "bancos": {"BBAS3.SA", "ITUB4.SA", "BBDC4.SA", "SANB11.SA", "BAC", "C", "JPM", "GS", "WFC"},
        "energia": {"PETR3.SA", "PETR4.SA", "CL=F", "USO", "XOM", "CVX", "OXY", "XLE", "PRIO3.SA"},
        "cripto": {"COIN", "MSTR", "MARA", "RIOT", "IBIT", "ETHA"},
        "ouro": {"GLD", "IAU", "NEM", "GDX", "GC=F"},
    }
    lista = {m.grupo(s)}
    for k, ativos in setores.items():
        if s in ativos:
            lista.add(k)
    if s.endswith("=X"):
        lista.add("moedas_usd")
    return sorted(lista)


def _retornos(d):
    return decisao5.retornos(d)


def correlacionados(mercado, ativos):
    series = {s: _retornos(mercado.get(s, {})) for s in sorted(set(ativos))}
    resultado = {s: {} for s in series}
    for i, a in enumerate(series):
        for b in list(series)[i + 1 :]:
            comum = sorted(series[a].keys() & series[b].keys())
            if len(comum) < 36:
                continue
            try:
                r = correlation([series[a][t] for t in comum], [series[b][t] for t in comum])
            except StatisticsError:
                continue
            resultado[a][b] = resultado[b][a] = dict(r=round(r, 4), n=len(comum))
    return resultado


def sequencia(hist, agora):
    fechadas = []
    for r in hist:
        if r["modo"] != "simulacao":
            continue
        for e in r.get("estudos", []):
            t = m.hora(e.get("fim_observado"))
            if (
                t
                and t <= agora
                and t.astimezone(m.BR).date() == agora.astimezone(m.BR).date()
                and e.get("principal")
                and e.get("r") is not None
            ):
                fechadas.append((t, e["r"]))
    n = 0
    for _, resultado in sorted(fechadas, key=lambda x: (x[0], -x[1]), reverse=True):
        if resultado >= 0:
            break
        n += 1
    return n


def cenarios(dados, ambiente, docs, t, cfg):
    """Sinais locais descritivos, sem converter um extremo isolado em direção ou ordem."""
    ambiente.update(decisao5.entre_mercados(dados, t, cfg))
    for item in ambiente.get("locais", []):
        classe = item["classe"]
        ativos = [
            d
            for d in dados.values()
            if d.get("valido") and ("commodity" if d.get("proxy") else d.get("classe")) == classe
        ]
        extremos = []
        liquidez = []
        for d in ativos:
            atr = d.get("atr_14")
            preco = d.get("preco")
            r = d.get("variacao_15m_pct")
            vol = d.get("volume_horario") or d.get("volume_relativo")
            if (
                m.numero(atr)
                and m.numero(preco)
                and type(r) in (float, int)
                and abs(r) * preco >= 300 * atr
                and m.numero(vol)
                and vol >= 2
            ):
                extremos.append(1 if r > 0 else -1)
            bid, ask = d.get("bid"), d.get("ask")
            if (
                m.numero(bid)
                and m.numero(ask)
                and (ask - bid) * 10000 / preco > cfg["piso_custo_bps"][d["classe"]]
            ):
                liquidez.append(d["simbolo"])
        alertas = decisao5.alertas_europa(dados, docs, t, cfg) if classe == "forex" else []
        if len(extremos) >= 2 and abs(sum(extremos)) >= 0.75 * max(len(ativos), item["n"]):
            alertas.append("Possível euforia" if sum(extremos) > 0 else "Possível pânico")
        if liquidez:
            alertas.append("Spread acima do piso em " + ", ".join(liquidez[:5]))
        paises = {"BR", "US"} if classe in ("acao_br", "forex") else {"US"}
        abrangencia = {"GLOBAL", *(d["simbolo"] for d in ativos)}
        proximos = [
            (m.hora(e.get("agendado_em")), e["titulo"])
            for e in docs
            if e.get("agenda")
            and e.get("pais") in paises
            and m.hora(e.get("agendado_em"))
            and e.get("simbolo", "GLOBAL") in abrangencia
        ]
        proximos = [
            (ts, titulo)
            for ts, titulo in proximos
            if 0 <= (ts - t).total_seconds() <= 60 * cfg["janela_min"]
        ]
        if proximos:
            ts, titulo = min(proximos)
            alertas.append(f"Pré-evento · {titulo[:70]} às {ts.astimezone(m.BR):%H:%M} BRT")
        item["alertas"] = alertas
        if alertas:
            item["detalhe"] += " " + " · ".join(alertas) + "."
    return ambiente


def adaptar(p, d, ctx, correlacoes):
    s = p["simbolo"]
    cfg = ctx["cfg"]
    riscos = m.risco(p, d, cfg)
    falhas = []
    limites = []
    teto = cfg["risco_max_pct"]
    if ctx["perdas"] >= 2:
        teto *= 0.5
        limites.append("sequência negativa")
    local = next(
        (
            x
            for x in ctx["ambiente"].get("locais", [])
            if x["classe"] == ("commodity" if d.get("proxy") else d.get("classe"))
        ),
        {},
    )
    if any(x.startswith(("Possível pânico", "Possível euforia")) for x in local.get("alertas", [])):
        teto *= 0.5
        limites.append("extremo de participação e preço")
    if (
        local.get("regime") == "Volatilidade elevada"
        or d.get("regime") == "Volatilidade elevada"
        or ctx["ambiente"].get("regime")
        in (
            "Transição",
            "Incerteza elevada",
        )
    ):
        teto *= 0.7
        limites.append("volatilidade ou transição")
    if ctx["perdas"] >= 3:
        falhas.append("Pausa por três perdas simuladas consecutivas no dia.")
    if d.get("divergencia"):
        falhas.append("Séries conflitantes.")
    if p.get("depende_historico") and not p["quantitativo"]["suficiente"]:
        falhas.append("Tese histórica sem amostra suficiente.")
    if not riscos and p["perda_pct"] > teto + 1e-10:
        falhas.append("Perda acima do teto adaptativo.")
    if p.get("entrada") and m.numero(p["entrada"]) and m.numero(d.get("atr_14")):
        if m.numero(p["alvo"]) and m.numero(p["stop"]):
            atr = d["atr_14"]
            alcance = abs(p["alvo"] - p["entrada"]) / atr
            p["distancia_atr"] = round(alcance, 2)
            if alcance > cfg["alcance_atr"] and not (
                p["quantitativo"]["suficiente"]
                and (p["quantitativo"].get("taxa_alvo_pct") or 0) > 0
            ):
                falhas.append("Alvo extremo para a oscilação recente sem análogos que o sustentem.")
    cenarios = {}
    if not riscos:
        e = p["entrada"]
        spread = (
            (d["ask"] - d["bid"]) / e if m.numero(d.get("ask")) and m.numero(d.get("bid")) else 0
        )
        estresse = p["exposicao_pct"] * (
            2 * abs(e - p["stop"]) / e + max(1.5 * p["custo_bps"] / 10000, 2 * spread)
        )
        custo = p["custo_bps"] / 10000
        dist = abs(e - p["stop"]) / e
        ganho = abs(e - p["alvo"]) / e
        cenarios = dict(
            fonte="Compra e venda observadas"
            if spread > 0
            else "Custo estimado sem spread observado",
            spread_bps=round(spread * 10000, 3) if spread > 0 else None,
            rr_custo_duplo=round((ganho - 2 * custo) / (dist + 2 * custo), 3),
            perda_gap_pct=round(p["exposicao_pct"] * (3 * dist + 2 * custo), 6),
            oscilacao_min_pct=round(100 * (dist * cfg["rr_min"] + custo * (1 + cfg["rr_min"])), 5),
        )
        if estresse > cfg["estresse_max_pct"]:
            falhas.append("Estresse com deterioração de custos acima do teto.")
    else:
        estresse = None
    aliados = [
        outro
        for outro, item in correlacoes.get(s, {}).items()
        if abs(item["r"]) >= cfg["correlacao_limite"]
    ]
    for outro in set(correlacoes) | {pos[0] for pos in ctx["posicoes"]}:
        if outro != s and set(fatores(outro)) & set(fatores(s)):
            aliados.append(outro)
    if not riscos:
        adicionais, impedimentos = decisao5.execucao(p, d, ctx, teto, aliados)
        cenarios.update(adicionais)
        falhas.extend(impedimentos)
    p["vetos"].extend(falhas)
    return dict(
        ok=not (falhas or riscos),
        limite_pct=round(teto, 5),
        cenarios=cenarios,
        choque_pct=round(estresse, 6) if estresse is not None else None,
        correlatos=sorted(set(aliados)),
        correlacoes=correlacoes.get(s, {}),
        fatores=fatores(s),
        resumo=f"Teto de {teto:.3g}% do patrimônio fictício. "
        + (" · ".join(riscos + falhas + limites) or "Sem redução adicional."),
    )


def laboratorio(lista, ctx):
    """Executa os filtros de B sobre a matriz comum ou uma segunda cédula isolada."""
    regra = ctx["cfg"]["laboratorio"]
    motivos = {}
    for p in lista:
        if not p["simbolo"]:
            continue
        razoes = []
        if not p["aprovada"]:
            razoes.extend(
                p["vetos"] if ctx.get("variante") else ["Bloqueada pelas proteções comuns."]
            )
        else:
            q = p.get("quantitativo_final") or p["quantitativo"]
            if p["rr"] < regra["rr_min"]:
                razoes.append("Razão líquida abaixo do piso experimental.")
            if not q["suficiente"] or (q.get("expectativa_r") or 0) <= regra["expectativa_min_r"]:
                razoes.append("Sem confirmação de expectativa nos análogos anteriores.")
            if p["regime"] in regra["regimes_excluidos"]:
                razoes.append("Regime excluído na política experimental.")
        motivos[p["id"]] = razoes
    return dict(
        versao=ctx["versao_lab"],
        regra=regra,
        aprovadas=[i for i, v in motivos.items() if not v],
        motivos=motivos,
        segunda_votacao=bool(ctx.get("variante")),
        placares={
            p["id"]: sum(v["decisao"] == "aprovar" for v in p.get("votos", [])) for p in lista
        },
        descricao=(
            "Votos independentes com instruções experimentais sobre o mesmo retrato e as mesmas teses."
            if ctx.get("variante")
            else "Mesmo retrato e votos, com filtros adicionais de regime, retorno e analogia."
        ),
    )
