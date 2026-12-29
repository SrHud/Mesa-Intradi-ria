"""Geometria e relações entre mercados. Sem rede, ajuste automático ou voto.

Estes cálculos priorizam pesquisa. Preço válido, regra de entrada, fontes,
unanimidade e limites da execução continuam sob verificação independente.
"""

from math import floor, isfinite, log
from statistics import StatisticsError, correlation, median
from datetime import UTC, timedelta

import motor as m
import quantitativo as q


def _fechadas(d, n=21):
    """Confirmar o fechamento da última barra no instante da cotação."""
    ts, fim = q.instante(d.get("instante")), q.instante(d.get("fim_5m"))
    if not ts or not fim or fim % 300 or not 0 <= ts - fim < 300 or d.get("divergencia"):
        return {}
    curtas = (d.get("serie_5m") or [])[-n:]
    linhas = [
        [int(fim) - 300 * (len(curtas) - i), *v]
        for i, v in enumerate(curtas)
        if isinstance(v, (tuple, list))
    ]
    # O retrato curto acompanha a cotação. As séries ampliadas só preenchem
    # tempos anteriores ao recorte, sem fundir duas leituras da mesma vela.
    anteriores = (d.get("historico_5m") or [])[-n:]
    corte = int(fim) - 300 * len(curtas)
    barras = q.velas_fechadas(anteriores, 300, corte)
    barras.update(q.velas_fechadas(linhas, 300, int(fim)))
    if d.get("classe") != "cripto":
        abre = q.instante(d.get("inicio_sessao"))
        if abre:
            barras = {k: b for k, b in barras.items() if k >= abre}
    return {k: b for k, b in barras.items() if k >= fim - 300 * n}


def _niveis(d, entrada, sentido):
    """Pivôs de 5 min com um vizinho fechado de cada lado e extremos conhecidos."""
    barras = _fechadas(d)
    topo = q.instante(d.get("fim_5m"))
    if not barras or not topo:
        return None, None
    bloco = []
    for i in range(1, 22):
        b = barras.get(topo - i * 300)
        if not b:
            break
        bloco.append(b)
    if len(bloco) < 4:
        return None, None
    # O extremo de cada lado é o limite da faixa observada. Um pivô interno
    # confirmado pode constituir uma barreira mais próxima.
    altos = [max(x[1] for x in bloco)]
    baixos = [min(x[2] for x in bloco)]
    for a, b, c in zip(bloco, bloco[1:], bloco[2:]):
        if b[1] >= max(a[1], c[1]) and b[1] > min(a[1], c[1]):
            altos.append(b[1])
        if b[2] <= min(a[2], c[2]) and b[2] < max(a[2], c[2]):
            baixos.append(b[2])
    return max(
        (x for x in baixos if x < entrada or sentido < 0 and x == entrada), default=None
    ), min((x for x in altos if x > entrada or sentido > 0 and x == entrada), default=None)


def _pior(entrada, stop, sentido, cfg):
    return entrada + sentido * min(entrada * cfg["desvio_max_bps"] / 10000, abs(entrada - stop) / 4)


def _rr(preco, stop, alvo, sentido, custo):
    perda = sentido * (preco - stop) + preco * custo
    return (sentido * (alvo - preco) - preco * custo) / perda


def _max_custo(entrada, stop, alvo, sentido, rr):
    # Um valor negativo identifica um alvo insuficiente até com custo nulo.
    return 10000 * (sentido * (alvo - entrada) - rr * abs(entrada - stop)) / ((1 + rr) * entrada)


def _lado(d, cfg, plano, sentido):
    preco = d["preco"]
    lado = "ask" if sentido == 1 else "bid"
    entrada = d[lado] if plano["spread_bps"] is not None else preco
    baixo, alto = _niveis(d, entrada, sentido)
    stop, barreira = (baixo, alto) if sentido == 1 else (alto, baixo)
    rr, custo, atr = cfg["rr_min"], plano["custo_bps"] / 10000, d.get("atr_14")
    x = dict(
        entrada=entrada,
        stop=stop,
        barreira=barreira,
        alvo_min=None,
        espaco_pct=None,
        necessario_pct=None,
        necessario_atr=None,
        custo_max_bps=None,
        pior_entrada=None,
        rr_pior=None,
        rr_estresse=None,
        viavel=False,
        motivo="",
    )
    if barreira is not None:
        x["espaco_pct"] = round(100 * abs(barreira - entrada) / entrada, 6)
    if stop is not None:
        pior = _pior(entrada, stop, sentido, cfg)
        distancia = rr * abs(stop - entrada) + (1 + rr) * custo * entrada
        alvo = entrada + sentido * distancia
        x.update(
            alvo_min=float(f"{alvo:.12g}") if alvo > 0 else None,
            pior_entrada=float(f"{pior:.12g}"),
            necessario_pct=round(100 * distancia / entrada, 6),
            necessario_atr=round(distancia / atr, 3) if m.numero(atr) else None,
        )
        if barreira is not None:
            rr_pior = _rr(pior, stop, barreira, sentido, custo)
            custo_sob_choque = max(1.5 * custo, 2 * (plano["spread_bps"] or 0) / 10000)
            x.update(
                custo_max_bps=round(_max_custo(entrada, stop, barreira, sentido, rr), 4),
                rr_pior=round(rr_pior, 5),
                rr_estresse=round(_rr(pior, stop, barreira, sentido, custo_sob_choque), 5),
            )
    if not d.get("valido") or d.get("divergencia") or d.get("somente_referencia"):
        x["motivo"] = "Dados bloqueados ou de referência."
    elif plano["prazo_min"] < 2:
        x["motivo"] = "Menos de dois minutos disponíveis."
    elif plano["spread_bps"] is None:
        x["motivo"] = "Preço indicativo. Faltam compra e venda simultâneas."
    elif stop is None:
        x["motivo"] = "Sem suporte ou resistência verificável para o stop."
    elif barreira is None:
        x["motivo"] = "Primeira barreira desconhecida fora da faixa observada."
    elif not m.numero(atr):
        x["motivo"] = "ATR de cinco minutos indisponível."
    elif abs(barreira - entrada) + entrada * 1e-12 < distancia:
        x["motivo"] = "Espaço até a primeira barreira inferior ao mínimo líquido."
    elif rr_pior + 1e-10 < rr:
        x["motivo"] = "O desvio máximo de entrada consumiria a margem."
    elif distancia / atr > cfg["alcance_atr"]:
        x["motivo"] = "Alvo distante. Exigir análogos com desfecho verificável."
    else:
        x.update(
            viavel=True, motivo="O alvo mínimo cabe até a barreira. Confirmar gatilho e liquidez."
        )
    return x


def plano(d, cfg, agora):
    """Hipótese local nos dois sentidos, sem tomar máximas e mínimas por garantias."""
    preco = d["preco"]
    bid, ask = d.get("bid"), d.get("ask")
    # Usar a maior taxa do par bid/ask para não arredondar o custo para baixo.
    spread = 10000 * (ask - bid) / bid if m.numero(bid) and m.numero(ask) and bid <= ask else None
    taxa = max(spread or 0, cfg["piso_custo_bps"][d["classe"]])
    atr = d.get("atr_14")
    prazo = max(0, int((m.limite(d, agora, cfg) - agora).total_seconds() // 60))
    r = dict(
        estado="Observação",
        motivo="",
        prazo_min=prazo,
        spread_bps=spread,
        custo_bps=taxa,
        limite_atr=cfg["alcance_atr"],
        piso_atr=round((1 + cfg["rr_min"]) * taxa * preco / 10000 / atr, 3)
        if m.numero(atr)
        else None,
    )
    ts = m.hora(d.get("instante"))
    fim = m.hora(d.get("fim_5m"))
    if not (
        ts
        and fim
        and 0 <= (agora - ts).total_seconds() <= cfg["idade_max_s"]
        and 0 <= (agora - fim).total_seconds() < 300
    ):
        d = dict(d, valido=False)
    r["compra"] = _lado(d, cfg, r, 1)
    r["venda"] = _lado(d, cfg, r, -1)
    r["spread_bps"] = round(spread, 5) if spread is not None else None
    r["custo_bps"] = round(taxa, 5)
    lados = [k for k in ("compra", "venda") if r[k]["viavel"]]
    if lados:
        r.update(
            estado="Investigar",
            motivo="Espaço estrutural para pesquisar " + " e ".join(lados) + ".",
        )
    elif r["compra"]["motivo"] == r["venda"]["motivo"]:
        r["motivo"] = r["compra"]["motivo"]
    else:
        r["motivo"] = "As duas direções têm impedimentos distintos. Verificar os níveis."
    return r


def _tolerancia(p, d, teto, cfg, abertas):
    """Margem adversa contínua em pb. Não autoriza nem modifica uma execução."""
    e, stop, alvo, exp = p["entrada"], p["stop"], p["alvo"], p["exposicao_pct"]
    sentido = 1 if p["lado"] == "compra" else -1
    c = p["custo_bps"] / 10000
    bid, ask = d.get("bid"), d.get("ask")
    friccao = (ask - bid) if m.numero(ask) and m.numero(bid) and ask >= bid else 0

    def avaliar(v):
        ex = e + sentido * v
        giro = abs(stop - ex) / ex
        spread = friccao / ex
        rr = _rr(ex, stop, alvo, sentido, c)
        choque = exp * (2 * giro + max(1.5 * c, 2 * spread))
        perda = exp * (giro + c)
        ok = (
            rr >= cfg["rr_min"]
            and c >= spread
            and perda <= teto
            and perda + abertas <= cfg["risco_dia_pct"]
            and choque <= cfg["estresse_max_pct"]
        )
        return ok, choque, perda, _rr(ex, stop, alvo, sentido, max(1.5 * c, 2 * spread))

    # O limite original é o menor entre os pontos-base e 1/4 do stop.
    # Bisseção sobre o movimento adverso, preservando o último limite viável.
    baixo, alto = 0.0, min(e * cfg["desvio_max_bps"] / 10000, abs(e - stop) / 4)
    ok, choque, perda, rr_choque = avaliar(alto)
    if ok:
        baixo = alto
    elif avaliar(0)[0]:
        for _ in range(32):
            meio = (baixo + alto) / 2
            if avaliar(meio)[0]:
                baixo = meio
            else:
                alto = meio
    else:
        baixo = None
    return dict(
        desvio_viavel_bps=floor(1e8 * baixo / e) / 10000 if baixo is not None else None,
        risco_pior_ok=ok,
        choque_pior_pct=round(choque, 7),
        perda_conjunta_pior_pct=round(perda + abertas, 7),
        rr_choque=round(rr_choque, 5),
    )


def execucao(p, d, ctx, teto, correlatos):
    """Hipóteses de derrapagem e choques. Apenas violações observadas produzem veto."""
    cfg = ctx["cfg"]
    entrada, stop, alvo = p["entrada"], p["stop"], p["alvo"]
    sentido = 1 if p["lado"] == "compra" else -1
    custo = p["custo_bps"] / 10000
    pior = _pior(entrada, stop, sentido, cfg)
    baixo, alto = _niveis(d, entrada, sentido)
    barreira = alto if sentido == 1 else baixo
    r = cfg["rr_min"]
    # Resolva s*(alvo-e) - e*c >= r*(s*(e-stop)+e*c), separadamente para vendas.
    preco_limite = (alvo + r * stop) / ((1 + r) * (1 + sentido * custo)) if custo < 1 else None
    cenarios = dict(
        pior_entrada=float(f"{pior:.12g}"),
        rr_pior=round(_rr(pior, stop, alvo, sentido, custo), 5),
        custo_max_bps=round(_max_custo(entrada, stop, alvo, sentido, r), 4),
        barreira=barreira,
        barreira_antes_alvo=(sentido * (alvo - barreira) > 0 if barreira else None),
        limite_preco_rr=float(f"{preco_limite:.12g}") if preco_limite else None,
        perda_pior_pct=round(p["exposicao_pct"] * (abs(pior - stop) / pior + custo), 7),
    )
    falhas = []
    perdas = []
    for e in set(m.entradas_observadas(p, d)):
        if not m.numero(e):
            falhas.append("Sem entrada observada válida.")
            continue
        sim = dict(p, entrada=e)
        erros = m.risco(sim, d, cfg)
        if erros or sim["perda_pct"] > teto + 1e-10:
            falhas.append("Entrada observada fora do limite de risco ou retorno líquido.")
            continue
        perdas.append(sim["perda_pct"])
    momento = max(
        (h for h in (ctx.get("agora"), m.hora(d.get("instante")), ctx.get("inicio")) if h),
        default=None,
    )
    ativas = [
        (s, perda)
        for s, perda, validade in ctx.get("posicoes", [])
        if momento and m.hora(validade) and m.hora(validade) > momento and m.numero(perda)
    ]
    abertas = sum(perda for _, perda in ativas)
    conjunta = abertas + max(perdas, default=p["perda_pct"])
    cenarios.update(_tolerancia(p, d, teto, cfg, abertas))
    cenarios.update(
        perda_conjunta_pct=round(conjunta, 7),
        abertas=len(ativas),
        perda_correlata_pct=round(
            sum(perda for s, perda in ativas if s in correlatos or s == p["simbolo"]), 7
        ),
    )
    if conjunta > cfg["risco_dia_pct"] + 1e-10:
        falhas.append("Perdas simultâneas acima do orçamento diário.")
    return cenarios, list(dict.fromkeys(falhas))


# Pares de pesquisa predefinidos para evitar escolher a maior correlação encontrada
# entre todas as combinações. Todos os dados vêm da mesma coleta da mesa.
_PARES = (
    ("^TNX", ("QQQ", "GLD", "BTC-USD", "DX-Y.NYB")),
    ("DX-Y.NYB", ("BRL=X", "EURUSD=X", "GLD", "BTC-USD")),
    ("CL=F", ("PETR4.SA", "PBR", "XOM", "AAL", "USO")),
    ("USO", ("PETR4.SA", "XOM", "AAL")),
    ("BRL=X", ("BOVA11.SA", "EMBJ3.SA", "VALE3.SA", "PETR4.SA", "SUZB3.SA")),
    ("BTC-USD", ("QQQ", "SPY", "EURUSD=X", "ETH-USD", "SOL-USD", "COIN", "MSTR", "IBIT")),
    ("SPY", ("^VIX", "QQQ", "BOVA11.SA")),
    ("GC=F", ("GLD", "NEM")),
    ("EURUSD=X", ("GBPUSD=X",)),
)


def _serie_atual(d, agora, cfg):
    ts, fim = q.instante(d.get("instante")), q.instante(d.get("fim_5m"))
    referencia = d.get("somente_referencia") or d.get("classe") == "commodity"
    if not (
        ts
        and fim
        and 0 <= agora - ts <= cfg["idade_max_s"]
        and 0 <= agora - fim < 300
        and (d.get("valido") or referencia)
        and d.get("sessao") in ("regular", "continua")
        and not d.get("erro_referencia", d.get("erro"))
    ):
        return []
    aberturas = _fechadas(d, 49)
    ultimos = []
    for i in range(1, 50):
        if not (b := aberturas.get(fim - 300 * i)):
            break
        ultimos.append(b[3])
    return ultimos


def _variacao(fechamentos, minutos=15):
    k = minutos // 5
    if len(fechamentos) <= k:
        return None
    return round(100 * (fechamentos[0] / fechamentos[k] - 1), 6)


def _macro(series, dados, minutos):
    cestas = {}
    for s, precos in series.items():
        delta = _variacao(precos, minutos)
        if delta is None:
            continue
        d = dados[s]
        classe = d.get("classe")
        if d.get("somente_referencia") or classe == "indice":
            continue
        if d.get("proxy") or classe == "commodity":
            classe = "commodity"
            if (
                s in ("CL=F", "GC=F")
                and _variacao(series.get({"CL=F": "USO", "GC=F": "GLD"}[s], []), minutos)
                is not None
            ):
                continue
        if s in ("GBPUSD=X", "EURUSD=X"):
            delta = -delta  # Câmbio sempre expresso no sentido do dólar
        cestas.setdefault(classe, []).append(delta)
    classes = {k: round(median(v), 5) for k, v in cestas.items() if v}
    n = len(classes)
    mediana = round(median(classes.values()), 5) if n else None
    if n < 2:
        regime = "Indeterminado"
    elif min(classes.values()) > 0:
        regime = "Alta conjunta"
    elif max(classes.values()) < 0:
        regime = "Baixa conjunta"
    elif min(classes.values()) == max(classes.values()) == 0:
        regime = "Estável"
    else:
        regime = "Direções mistas"
    return dict(
        minutos=minutos,
        regime=regime,
        n=n,
        mediana_pct=mediana,
        classes=classes,
        leitura="Mediana por classe, com câmbio na direção do USD. Recorte de preços, sem inferência causal.",
    )


def _relacao(a, b, series):
    # Séries em ordem decrescente do mesmo fechamento UTC. Uma lacuna trunca
    # o par antes do cálculo e a janela curta fica contida na janela longa.
    x, y = series.get(a, []), series.get(b, [])
    n = min(len(x), len(y)) - 1
    if n < 12:
        return None

    def retornos(serie):
        return [log(serie[i] / serie[i + 1]) for i in range(n)]

    ra, rb = retornos(x), retornos(y)
    try:
        longa = correlation(ra, rb)
    except StatisticsError:
        return None
    if not isfinite(longa):
        return None
    try:
        curta = correlation(ra[:6], rb[:6])
    except StatisticsError:
        curta = None
    if curta is not None and not isfinite(curta):
        curta = None
    leitura = (
        "Mesma direção na amostra"
        if longa > 0
        else "Direções opostas na amostra"
        if longa < 0
        else "Sem associação linear"
    )
    if curta is not None and curta * longa < 0:
        leitura = "Sinais diferentes nas duas janelas"
    return dict(
        a=a,
        b=b,
        r=round(longa, 4),
        n=n,
        r_curta=round(curta, 4) if curta is not None else None,
        n_curta=6,
        variacao_a_pct=_variacao(x),
        variacao_b_pct=_variacao(y),
        leitura=leitura,
    )


def entre_mercados(dados, t, cfg):
    """Relações exploratórias de 5 min. Nunca alimentam o voto ou preço de execução."""
    agora = t.timestamp()
    series = {s: x for s, d in dados.items() if len(x := _serie_atual(d, agora, cfg)) >= 4}
    pares = [(a, b) for a, lista in _PARES for b in lista]
    for s, d in sorted(dados.items()):
        if s in series and (d.get("selecionado") or d.get("plano5")):
            if d.get("benchmark"):
                pares.append((d["benchmark"], s))
            if d.get("classe") == "cripto":
                pares.extend([("BTC-USD", s), ("EURUSD=X", s)])
    relacoes, vistos = [], set()
    for a, b in pares:
        chave = tuple(sorted((a, b)))
        if a == b or chave in vistos:
            continue
        vistos.add(chave)
        if r := _relacao(a, b, series):
            r["fim"] = m.iso(t.replace(second=0, microsecond=0, minute=t.minute // 5 * 5))
            relacoes.append(r)
            if len(relacoes) == 16:
                break
    choques = []
    for s, x in series.items():
        d = dados[s]
        atr = d.get("atr_14")
        if not m.numero(atr):
            continue
        amplitude = (x[0] - x[3]) / atr
        if abs(amplitude) >= 2:
            choques.append(
                dict(
                    simbolo=s,
                    variacao_pct=_variacao(x),
                    atr=round(amplitude, 3),
                    leitura="Alta de ao menos dois ATR em 15 min"
                    if amplitude > 0
                    else "Queda de ao menos dois ATR em 15 min",
                )
            )
    choques.sort(key=lambda v: (-abs(v["atr"]), v["simbolo"]))
    return dict(
        relacoes5=relacoes,
        choques5=choques[:8],
        macro5=[_macro(series, dados, m) for m in (15, 60)],
    )


def alertas_europa(dados, docs, t, cfg):
    """As agendas só de data precisam de janela conservadora, inclusive perto da meia-noite."""
    fim = t + timedelta(minutes=cfg["janela_min"])
    dia = str(t.astimezone(UTC).date())
    ate = str((fim.astimezone(UTC) + timedelta(hours=2)).date())
    avisos = []
    for e in docs:
        s = e.get("simbolo")
        if not e.get("agenda") or e.get("pais") not in ("EU", "GB", "UK") or s not in dados:
            continue
        hora = m.hora(e.get("agendado_em"))
        ref = e.get("referencia")
        if hora and t <= hora <= fim:
            avisos.append(f"Pré-evento · {s} · {e['titulo'][:75]}")
        if not hora and (not ref or dia <= ref <= ate):
            avisos.append(f"Hora a conferir · {s} · {e['titulo'][:75]}")
    return list(dict.fromkeys(avisos))


def retornos(d):
    """Apenas fechamentos confirmados pelo relógio da leitura, sem atravessar buracos."""
    ts = q.instante(d.get("instante"))
    if not ts or d.get("divergencia") or d.get("valido") is False:
        return {}
    serie = q.velas_fechadas((d.get("historico_5m") or [])[-241:], 300, ts)
    return {t: log(v[3] / serie[t - 300][3]) for t, v in serie.items() if t - 300 in serie}
