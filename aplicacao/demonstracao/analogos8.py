"""Frequências históricas descritivas de planos M5. Sem terminal, treino ou voto.

Amostras são blocos disjuntos de seis barras. O enquadramento usa somente as 15
velas anteriores. Comparam-se regime, sentido da última M5 e spread/ATR, sem
presumir que um catalisador, o sinal de 3 minutos ou uma estratégia se repetiu.
O spread atual em proporção ao preço é um cenário, não uma observação histórica.
"""

from collections import Counter
from math import isclose, isfinite
from statistics import fmean

from .carteira_demo import CFG


_PASSO = 300
_HORIZONTE = 6
_MAXIMO = 1800
_MINIMO = 30
_DIAS = 5
_FALHA = "Sem série M5 recente e consistente para comparar."
_METODO = "30 min · regime e direção M5 · spread atual proporcional estimado."


def _vazio(motivo):
    return dict(
        amostras=0,
        dias=0,
        alvos=0,
        stops=0,
        tempo=0,
        ambiguas=0,
        lacunas=0,
        alvo_pct=None,
        r_medio=None,
        motivo=motivo,
    )


def _numero(x):
    return type(x) in (int, float) and 1e-12 < x < 1e14 and isfinite(x)


def _serie(linhas, corte):
    """Exclui duplicatas inteiras, inclusive se uma das cópias estiver malformada."""
    mapa = {}
    for linha in linhas:
        if not isinstance(linha, (list, tuple)) or not linha:
            continue
        t = linha[0]
        if type(t) is not int or t <= 0 or t % _PASSO or t + _PASSO > corte:
            continue
        if t in mapa or len(linha) != 6:
            mapa[t] = None
            continue
        _, o, h, l, c, v = linha
        if not (
            _numero(o)
            and _numero(c)
            and _numero(h)
            and _numero(l)
            and _numero(v)
            and l <= min(o, c) <= max(o, c) <= h
        ):
            mapa[t] = None
            continue
        mapa[t] = (o, h, l, c)
    return mapa


def _contexto(mapa, inicio):
    """Mesmo ATR14 e tendência de radar._resumo, calculados antes da entrada."""
    anterior = mapa.get(inicio - 15 * _PASSO)
    if not anterior:
        return None
    tr = 0.0
    for t in range(inicio - 14 * _PASSO, inicio, _PASSO):
        vela = mapa.get(t)
        if not vela:
            return None
        tr += max(vela[1], anterior[3]) - min(vela[2], anterior[3])
        anterior = vela
    atr = round(tr / 14, 8)
    if not _numero(atr):
        return None
    delta = anterior[3] - mapa[inicio - 6 * _PASSO][3]
    regime = (
        "Lateral"
        if abs(delta) <= atr
        else "Tendência de alta"
        if delta > 0
        else "Tendência de baixa"
    )
    impulso = anterior[3] - mapa[inicio - 2 * _PASSO][3]
    return atr, regime, 1 if impulso > 0 else -1 if impulso < 0 else 0


def _preparar(d):
    """Calcula as janelas do ativo uma única vez para todos os autores."""
    tick = d.get("tick_utc_s")
    base = d.get("base_m5_utc")
    bid, ask = d.get("bid"), d.get("ask")
    if not (
        d.get("apto") is True
        and _numero(tick)
        and _numero(bid)
        and _numero(ask)
        and bid < ask
        and d.get("classe") in ("forex", "acao_br")
        and d.get("referencia_m5") in (None, "bid", "last")
        and isinstance(base, list)
        and base
    ):
        return None
    corte = int(tick // _PASSO) * _PASSO
    mapa = _serie(base, corte)
    if len(mapa) > _MAXIMO:
        mapa = {k: mapa[k] for k in sorted(mapa)[-_MAXIMO:]}
    atual = _contexto(mapa, corte)
    if not atual or ask - bid > 0.30 * atual[0]:
        return None
    recentes = d.get("m5_utc")
    if isinstance(recentes, list):
        confronto = _serie(recentes, corte)
        if any(mapa.get(k) != confronto.get(k) for k in range(corte - 15 * _PASSO, corte, _PASSO)):
            return None
    janelas = {1: [], -1: []}
    lacunas = 0
    primeiro = min(mapa) + 15 * _PASSO
    # Mesma fase do último M5 fechado. Não escolher outro ponto depois de ver o resultado.
    for inicio in mapa:
        if inicio < primeiro or (corte - inicio) % (_HORIZONTE * _PASSO):
            continue
        ctx = _contexto(mapa, inicio)
        velas = tuple(mapa.get(inicio + k * _PASSO) for k in range(_HORIZONTE))
        if not ctx or not all(velas):
            lacunas += 1
            continue
        atr, regime, sinal = ctx
        if regime == atual[1] and sinal:
            dia = (inicio - 10800) // 86400
            janelas[sinal].append((dia, atr, velas))
    return atual[0], atual[1], janelas, lacunas


def _desfecho(velas, sinal, spread, stop, alvo, extra):
    """Preços relativos à abertura. A saída já atravessa o spread uma vez."""
    abertura = velas[0][0]
    risco = stop + extra
    for o, h, l, c in velas:
        inicial = sinal * (o - abertura) - spread
        # Se a própria abertura atravessa o stop, conhece-se a ordem dos toques.
        if inicial <= -stop:
            return "stops", (inicial - extra) / risco
        if inicial >= alvo:
            return "alvos", (alvo - extra) / risco
        pior, melhor = (l, h) if sinal == 1 else (h, l)
        toca_stop = sinal * (pior - abertura) - spread <= -stop
        toca_alvo = sinal * (melhor - abertura) - spread >= alvo
        if toca_stop and toca_alvo:
            return "ambiguas", None
        if toca_stop:
            return "stops", -1.0
        if toca_alvo:
            return "alvos", (alvo - extra) / risco
    return "tempo", (sinal * (c - abertura) - spread - extra) / risco


def _medir(d, ctx, lado, e, stop, alvo, custo):
    atr, _, janelas, lacunas = ctx
    sinal = 1 if lado == "compra" else -1
    frac = (d["ask"] - d["bid"]) / e
    margem = frac * e / atr
    perda = abs(e - stop) / atr
    ganho = abs(alvo - e) / atr
    # As barras Forex representam o bid. Em gráficos de último negócio, aproximar
    # o preço médio é uma hipótese adicional explicitada no resultado.
    ref = d.get("referencia_m5") or ("bid" if d["classe"] == "forex" else "last")
    ajuste = (1 if sinal > 0 else 0) if ref == "bid" else sinal / 2
    if 1 - ajuste * frac <= 0:
        return _vazio("Spread incompatível com o preço histórico.")
    taxa = max(custo / 10000, CFG["piso_custo_bps"][d["classe"]] / 10000 - frac, 0.0)
    cont = Counter()
    dias = set()
    retornos = []
    for dia, atr_passado, velas in janelas[sinal]:
        entrada = velas[0][0] / (1 - ajuste * frac)
        spread = frac * entrada
        # A largura relativa ao ATR deve ser comparável àquela do plano.
        if (
            not 0.5 * margem <= spread / atr_passado <= min(2 * margem, 0.30)
            or perda * atr_passado <= spread
            or entrada <= atr_passado * (perda if sinal > 0 else ganho)
        ):
            continue
        evento, r = _desfecho(
            velas, sinal, spread, perda * atr_passado, ganho * atr_passado, taxa * entrada
        )
        cont[evento] += 1
        if r is not None:
            retornos.append(r)
            dias.add(dia)
    n = len(retornos)
    out = _vazio(_METODO)
    out.update(cont)
    out.update(amostras=n, dias=len(dias), lacunas=lacunas)
    if n < _MINIMO or len(dias) < _DIAS:
        out["motivo"] = "Amostra insuficiente. Exige 30 desfechos em 5 dias. " + _METODO
    elif cont["ambiguas"] * 5 > n + cont["ambiguas"]:
        out["motivo"] = "Mais de 20% das janelas têm toques ambíguos. " + _METODO
    else:
        out.update(alvo_pct=round(100 * cont["alvos"] / n, 2), r_medio=round(fmean(retornos), 5))
    if ref == "last":
        out["motivo"] += " Último negócio usado como aproximação do preço médio."
    return out


def _parametros(d, p, ctx, corte):
    if not ctx:
        return None
    lado = p.get("lado")
    e, stop, alvo = (p.get(k) for k in ("entrada", "stop", "alvo"))
    tick = d["tick_utc_s"]
    if (
        lado not in ("compra", "venda")
        or not all(map(_numero, (e, stop, alvo)))
        or p.get("regime", ctx[1]) != ctx[1]
        or p.get("classe", d["classe"]) != d["classe"]
        or p.get("tick_utc_s", tick) != tick
        or (corte is not None and (not _numero(corte) or not -0.001 <= corte - tick <= 15))
    ):
        return None
    bid, ask = d["bid"], d["ask"]
    if not (stop < bid < ask < alvo if lado == "compra" else alvo < bid < ask < stop):
        return None
    if not isclose(e, ask if lado == "compra" else bid, rel_tol=1e-10):
        return None
    adicional = p.get("custo_bps", 0)
    viab = p.get("viabilidade")
    total = viab.get("custo_total_bps", 0) if isinstance(viab, dict) else 0
    informado = p.get("custo_total_bps", 0)
    if not all(type(v) in (int, float) and 0 <= v < 10000 for v in (adicional, total, informado)):
        return None
    custo = max(adicional, max(total, informado) - (ask - bid) * 10000 / e)
    return lado, e, stop, alvo, custo


def medir(amostra, analise):
    """Anota planos em memória. Não cria hipóteses, não ajusta votos, risco ou níveis."""
    if not isinstance(amostra, dict) or not isinstance(analise, dict):
        return
    itens = amostra.get("instrumentos")
    if not isinstance(itens, list):
        itens = []
    ativos = {}
    for d in itens:
        s = d.get("simbolo") if isinstance(d, dict) else None
        if isinstance(s, str):
            ativos[s] = d if s not in ativos else None
    relogio = amostra.get("relogio")
    permitido = amostra.get("ok", True) is True and (
        relogio is None or isinstance(relogio, dict) and relogio.get("estado") == "confirmado"
    )
    contextos = {}
    resultados = {}
    for grupo in ("hipoteses", "propostas", "pesquisa"):
        planos = analise.get(grupo)
        if not isinstance(planos, list):
            continue
        for p in planos:
            if not isinstance(p, dict):
                continue
            s = p.get("simbolo")
            d = ativos.get(s) if permitido and isinstance(s, str) else None
            if not all(_numero(p.get(k)) for k in ("entrada", "stop", "alvo")):
                p["analogos"] = _vazio("Sem plano completo para comparar.")
                continue
            if not d:
                p["analogos"] = _vazio(_FALHA)
                continue
            if s not in contextos:
                contextos[s] = _preparar(d)
            ctx = contextos[s]
            args = _parametros(d, p, ctx, analise.get("corte_s"))
            if args is None:
                p["analogos"] = _vazio(
                    _FALHA if not ctx else "Plano ou regime incompatível com o retrato."
                )
                continue
            chave = (s, *args)
            if chave not in resultados:
                resultados[chave] = _medir(d, ctx, *args)
            p["analogos"] = resultados[chave].copy()
