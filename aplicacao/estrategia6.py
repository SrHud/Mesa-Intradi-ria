"""Fila técnica da V6. Avalia apenas dados já recebidos em uma rodada manual.

Nenhum item técnico do módulo é voto, autorização, cotação nova ou execução.
Uma espera conserva a ativação, stop, alvo, sessão, praça e vencimento originais.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from math import ceil, isfinite

import decisao5
import motor as m

FORMACAO = "Em formação"
CONFIRMACAO = "Aguardando confirmação"
ENTRADA = "Aguardando entrada"
PRONTA = "Pronta para votação"
INVALIDA = "Invalidada"
ESTADOS = (FORMACAO, CONFIRMACAO, ENTRADA, PRONTA, INVALIDA)
_TAXAS = ("entrada_bps", "saida_bps", "deslizamento_bps")


def _intervalo(n, teto):
    return type(n) in (int, float) and 0 <= n <= teto and isfinite(n)


def validar_custos(cfg):
    """Os valores por símbolo ou praça descrevem a operação inteira, em pb."""
    regras = cfg.get("custos6", {})
    if not isinstance(regras, dict) or set(regras) - {"simbolos", "pracas"}:
        raise ValueError("Use simbolos e pracas em custos6.")
    for grupo in regras.values():
        if not isinstance(grupo, dict):
            raise ValueError("Grupo de custo inválido em custos6.")
        for k, taxas in grupo.items():
            if not (
                isinstance(k, str)
                and 0 < len(k) <= 120
                and k.strip() == k
                and isinstance(taxas, dict)
                and set(taxas) == set(_TAXAS)
                and all(_intervalo(x, 10000) for x in taxas.values())
                and sum(taxas.values()) < 10000
            ):
                raise ValueError("Confira a chave, as duas taxas e o deslizamento em custos6.")
    if not _intervalo(cfg.get("ruido_atr6", 0.25), 2):
        raise ValueError("ruido_atr6 deve estar entre 0 e 2.")


def custo(d, cfg):
    """Uma só tarifa por prioridade e um spread completo, sem somar o piso."""
    piso = cfg["piso_custo_bps"][d["classe"]]
    mapa = cfg.get("custos6", {})
    local = mapa.get("simbolos", {}).get(d.get("simbolo"))
    praca = mapa.get("pracas", {}).get(d.get("fonte"))
    taxas = local or praca or dict.fromkeys(_TAXAS, 0)
    bid, ask = d.get("bid"), d.get("ask")
    spread = None
    if m.numero(bid) and m.numero(ask) and ask >= bid:
        valor = (ask - bid) * 10000 / bid
        if isfinite(valor):
            spread = valor
    total = max(piso, sum(taxas.values()) + (spread or 0))
    return dict(
        piso_bps=piso,
        spread_bps=round(spread, 6) if spread is not None else None,
        total_bps=ceil(total * 1e6) / 1e6 if total < 1e10 else total,
        origem="Símbolo" if local else "Praça" if praca else "Piso da classe",
        executavel=spread is not None,
        **taxas,
    )


def _margem(d, cfg):
    return max(d["ask"] - d["bid"], cfg.get("ruido_atr6", 0.25) * d["atr_14"])


def _sinal(lado):
    return 1 if lado == "compra" else -1


def _saida(d, sentido):
    return d["bid" if sentido == 1 else "ask"]


def bloqueios(p, d, cfg):
    """Controles de preço, custo e ruído complementares às regras gerais do motor."""
    if d.get("classe") not in cfg["piso_custo_bps"]:
        return ["Classe sem piso de custo."]
    taxa = custo(d, cfg)
    if not taxa["executavel"]:
        return ["Sem preços de compra e venda simultâneos."]
    motivos = []
    if not m.numero(p.get("custo_bps")) or p["custo_bps"] + 1e-10 < taxa["total_bps"]:
        motivos.append("Custo inferior às taxas, ao spread e ao deslizamento previstos.")
    if p.get("lado") not in ("compra", "venda") or not all(
        m.numero(p.get(k)) for k in ("entrada", "stop")
    ):
        return motivos + ["Sem direção, entrada ou stop verificável."]
    if not m.numero(d.get("atr_14")):
        return motivos + ["ATR de cinco minutos ausente para medir o ruído."]
    sinal = _sinal(p["lado"])
    real = _saida(d, sinal)
    projetada = p["entrada"] - sinal * (d["ask"] - d["bid"])
    folga = min(sinal * (x - p["stop"]) for x in (real, projetada))
    if folga <= 0:
        motivos.append("Stop já alcançado no preço de saída ou dentro do spread.")
    elif folga + 1e-12 * p["entrada"] < _margem(d, cfg):
        motivos.append("Stop dentro da faixa de ruído no lado de saída.")
    return motivos


def _blocos(barras, fim, periodo, ancora):
    """Até 21 velas completas e consecutivas, alinhadas à sessão da praça."""
    passo = periodo * 60
    borda = fim - ((fim - ancora) % passo)
    saida = []
    for i in range(1, 22):
        inicio = borda - i * passo
        grupo = [barras.get(t) for t in range(inicio, inicio + passo, 300)]
        if not all(grupo):
            break
        saida.append((min(b[2] for b in grupo), max(b[1] for b in grupo)))
    return borda, saida


def _estrutura(d, barras, fim):
    """Extremos e pivôs internos com uma vizinha fechada de cada lado."""
    ancora = 0
    if d.get("classe") != "cripto" and (inicio := m.hora(d.get("inicio_sessao"))):
        ancora = int(inicio.timestamp())
    niveis, baixos, altos = [], set(), set()
    for periodo in (5, 15, 60):
        borda, velas = _blocos(barras, fim, periodo, ancora)
        fundos, topos = set(), set()
        if len(velas) >= 4:
            fundos.add(min(b[0] for b in velas))
            topos.add(max(b[1] for b in velas))
            for a, b, c in zip(velas, velas[1:], velas[2:]):
                if b[0] <= min(a[0], c[0]) and b[0] < max(a[0], c[0]):
                    fundos.add(b[0])
                if b[1] >= max(a[1], c[1]) and b[1] > min(a[1], c[1]):
                    topos.add(b[1])
            baixos.update(fundos)
            altos.update(topos)
        niveis.append(
            dict(
                periodo=f"{periodo}m",
                barras=len(velas),
                fim=m.iso(datetime.fromtimestamp(borda, UTC)) if velas else None,
                suporte=max((n for n in fundos if n <= d["preco"]), default=None),
                resistencia=min((n for n in topos if n >= d["preco"]), default=None),
            )
        )
    return niveis, sorted(baixos), sorted(altos)


def _cotacao_valida(d, cfg, agora):
    ts, fim = m.hora(d.get("instante")), m.hora(d.get("fim_5m"))
    return bool(
        d.get("valido")
        and not d.get("somente_referencia")
        and not d.get("divergencia")
        and not d.get("erro")
        and d.get("classe") in cfg["piso_custo_bps"]
        and d.get("classe") != "commodity"
        and m.numero(d.get("preco"))
        and ts
        and fim
        and 0 <= (agora - ts).total_seconds() <= cfg["idade_max_s"]
        and 0 <= (agora - fim).total_seconds() < 300
        and ts >= fim
        and not fim.timestamp() % 300
    )


def _base(s, d, cfg, agora, anterior):
    custo_atual = custo(d, cfg)
    return dict(
        simbolo=s,
        estado=FORMACAO,
        anterior=anterior,
        motivo="",
        lado=None,
        entrada=None,
        stop=None,
        alvo=None,
        nivel=None,
        gatilho="Aguardar uma estrutura verificável.",
        confirmado_em=None,
        criado_em=m.iso(agora),
        validade=m.iso(m.limite(d, agora, cfg)),
        instante=d.get("instante"),
        fonte=d.get("fonte"),
        moeda=d.get("moeda"),
        custo=custo_atual,
        distancia_bps=None,
        stop_atr=None,
        rr=None,
        niveis=[],
        executavel=custo_atual["executavel"],
        pronto=False,
        tipo_entrada=None,
    )


def _status(item, estado, motivo):
    item.update(estado=estado, motivo=motivo, pronto=estado == PRONTA)
    if estado == PRONTA:
        item["tipo_entrada"] = "imediata"
    if estado == INVALIDA:
        item["executavel"] = False
    return item


def _geometria(item, d, cfg, sinal, nivel, stop, barreira):
    """O alvo tem de caber após o pior desvio, sem atravessar a primeira barreira."""
    if not all(m.numero(x) for x in (nivel, stop, barreira)):
        return None
    if sinal * (nivel - stop) <= 0 or sinal * (barreira - nivel) <= 0:
        return None
    atr = d["atr_14"]
    taxa = item["custo"]["total_bps"] / 10000
    pior = decisao5._pior(nivel, stop, sinal, cfg)
    if not m.numero(pior):
        return None
    rr = max(2, cfg["rr_min"])
    minimo = pior + sinal * (rr * abs(pior - stop) + (1 + rr) * taxa * pior)
    if (
        sinal * (barreira - minimo) < -nivel * 1e-12
        or abs(minimo - nivel) > cfg["alcance_atr"] * atr
    ):
        return None
    alvo = nivel + sinal * min(abs(barreira - nivel), cfg["alcance_atr"] * atr)
    if not m.numero(alvo):
        return None
    return dict(
        lado="compra" if sinal == 1 else "venda",
        entrada=nivel,
        nivel=nivel,
        stop=stop,
        alvo=alvo,
        barreira=barreira,
        rr=round(decisao5._rr(nivel, stop, alvo, sinal, taxa), 5),
        rr_pior=round(decisao5._rr(pior, stop, alvo, sinal, taxa), 5),
        stop_atr=round(abs(nivel - stop) / atr, 5),
        distancia_bps=round(abs(_saida(d, -sinal) - nivel) * 10000 / nivel, 5),
    )


def _construir(item, d, cfg, baixos, altos):
    margem = _margem(d, cfg)
    item["ruido_minimo"] = margem
    opcoes = []
    for sinal, fundos, topos in [(1, baixos, altos), (-1, altos, baixos)]:
        entrada, saida = _saida(d, -sinal), _saida(d, sinal)
        # Não inventar um stop arbitrário. Procurar o primeiro pivô fora do ruído.
        stop = min(
            (f for f in fundos if (saida - f) * sinal >= margem and (saida - f) * sinal > 0),
            key=lambda x: abs(x - saida),
            default=None,
        )
        if stop is None:
            continue
        limites = sorted(
            (x for x in topos if (x - entrada) * sinal >= 0), key=lambda x: abs(x - entrada)
        )
        if not limites:
            continue
        direto = _geometria(item, d, cfg, sinal, entrada, stop, limites[0])
        if direto:
            opcoes.append((0, direto))
            continue
        # A primeira barreira precisa ser rompida e retestada antes da segunda.
        if len(limites) >= 2:
            espera = _geometria(item, d, cfg, sinal, limites[0], stop, limites[1])
            if espera:
                opcoes.append((1, espera))
    if not opcoes:
        return _status(
            item,
            FORMACAO,
            "Sem espaço comprovado até a próxima barreira após custo, ruído e desvio.",
        )
    condicional, plano = min(opcoes, key=lambda x: (x[0], x[1]["distancia_bps"], -x[1]["rr_pior"]))
    item.update(plano)
    if not condicional:
        item["gatilho"] = "Revalidar a oferta, os níveis, as evidências e o risco antes do debate."
        return _status(
            item,
            PRONTA,
            "Estrutura para análise imediata. Ainda exige tese e cinco votos externos.",
        )
    sentido = "acima" if item["lado"] == "compra" else "abaixo"
    item.update(
        tipo_entrada="condicional",
        gatilho=f"Fecho de 5 min {sentido} de {item['nivel']:.10g} e retorno ao nível em nova rodada.",
    )
    return _status(item, CONFIRMACAO, "Aguardar vela completa posterior ao registro do plano.")


def _retomar(item, anterior, d, cfg, agora, barras, fim):
    """Nunca reutiliza a janela anterior como confirmação do próprio rompimento."""
    for campo in (
        "lado",
        "entrada",
        "stop",
        "alvo",
        "nivel",
        "gatilho",
        "criado_em",
        "confirmado_em",
        "barreira",
    ):
        item[campo] = anterior.get(campo)
    item["tipo_entrada"] = "condicional"
    criado = m.hora(item["criado_em"])
    vence = m.hora(anterior.get("validade"))
    if (
        not criado
        or not vence
        or not criado < agora < vence
        or item["lado"] not in ("compra", "venda")
    ):
        return _status(item, INVALIDA, "Plano expirado ou sem relógio válido.")
    item["validade"] = m.iso(min(vence, m.hora(item["validade"])))
    if item["fonte"] != anterior.get("fonte") or item["moeda"] != anterior.get("moeda"):
        return _status(
            item, INVALIDA, "Mudança de fonte ou moeda. O nível anterior não é comparável."
        )
    if not item["executavel"] or not m.numero(d.get("atr_14")):
        return _status(item, INVALIDA, "Cotação dupla ou ATR indisponível para a reconferência.")
    if m.hora(item["validade"]) < agora + timedelta(minutes=2):
        return _status(item, INVALIDA, "Tempo restante insuficiente para revalidar o plano.")
    ts, antigo = m.hora(item["instante"]), m.hora(anterior.get("instante"))
    if not antigo or ts < antigo:
        return _status(item, INVALIDA, "Horário da cotação incompatível com a observação anterior.")
    nivel, stop, alvo = (item[k] for k in ("nivel", "stop", "alvo"))
    sinal = _sinal(item["lado"])
    if (
        not all(m.numero(x) for x in (nivel, stop, alvo))
        or not sinal * (alvo - nivel) > 0
        or not sinal * (nivel - stop) > 0
    ):
        return _status(item, INVALIDA, "Níveis inconsistentes na hipótese original.")
    atual = _saida(d, -sinal)
    item.update(
        distancia_bps=round(abs(atual - nivel) * 10000 / nivel, 5),
        stop_atr=round(abs(nivel - stop) / d["atr_14"], 5),
        ruido_minimo=_margem(d, cfg),
    )
    if not min(stop, alvo) < _saida(d, sinal) < max(stop, alvo):
        return _status(item, INVALIDA, "A oferta de saída já atingiu o stop ou alvo anterior.")
    if not min(stop, alvo) < atual < max(stop, alvo):
        return _status(item, INVALIDA, "A oferta de entrada saiu da estrutura.")
    if abs(alvo - nivel) > cfg["alcance_atr"] * d["atr_14"] + 1e-12 * nivel or not _geometria(
        item, d, cfg, sinal, nivel, stop, alvo
    ):
        return _status(
            item, INVALIDA, "O plano perdeu alcance ou retorno líquido após o custo atualizado."
        )
    item["rr"] = round(
        decisao5._rr(nivel, stop, alvo, sinal, item["custo"]["total_bps"] / 10000), 5
    )
    confirmacao = None
    # A barra parcial do registro inicial só pode suscitar dúvida sobre uma saída.
    # Não pode fornecer o fechamento de confirmação. As barras seguintes são contíguas.
    inicio = int(criado.timestamp() // 300) * 300
    if fim - inicio > 86400:
        return _status(item, INVALIDA, "Prazo incompatível com uma hipótese intradiária.")
    for t in range(inicio, fim, 300):
        b = barras.get(t)
        if b is None:
            return _status(item, INVALIDA, "Há lacunas entre o registro e a leitura atual.")
        if b[2] <= min(stop, alvo) or b[1] >= max(stop, alvo):
            texto = (
                "Vela inicial com toque ambíguo."
                if t < criado.timestamp()
                else "Stop ou alvo tocado durante a espera."
            )
            return _status(item, INVALIDA, texto)
        if t >= criado.timestamp() and confirmacao is None and (b[3] - nivel) * sinal > 0:
            confirmacao = datetime.fromtimestamp(t + 300, UTC)
    parcial = d.get("parcial_5m")
    if (
        isinstance(parcial, (list, tuple))
        and len(parcial) >= 4
        and m.numero(parcial[2])
        and m.numero(parcial[1])
    ):
        if parcial[2] <= min(stop, alvo) or parcial[1] >= max(stop, alvo):
            return _status(item, INVALIDA, "Possível toque do stop ou alvo na vela aberta.")
    if anterior.get("confirmado_em") and m.hora(anterior["confirmado_em"]) != confirmacao:
        return _status(item, INVALIDA, "O histórico da confirmação mudou. Reexaminar a fonte.")
    if not confirmacao:
        return _status(
            item, CONFIRMACAO, "Nenhum fechamento completo confirmou o rompimento após o registro."
        )
    item["confirmado_em"] = m.iso(confirmacao)
    tolerancia = min(nivel * cfg["desvio_max_bps"] / 10000, abs(nivel - stop) / 4)
    item["tolerancia_bps"] = round(tolerancia / nivel * 10000, 5)
    # Não confundir proximidade ao nível com toque. Uma compra usa a oferta de venda.
    if ts <= max(confirmacao, antigo) or (atual - nivel) * sinal > 0:
        return _status(
            item, ENTRADA, "Fechamento confirmado. Aguardar nova oferta no retorno ao nível."
        )
    if abs(atual - nivel) > tolerancia + nivel * 1e-12:
        return _status(item, INVALIDA, "Retorno além do desvio tolerado para entrada.")
    novo = _geometria(item, d, cfg, sinal, atual, stop, alvo)
    if not novo or abs(alvo - atual) > cfg["alcance_atr"] * d["atr_14"] + 1e-12 * nivel:
        return _status(item, INVALIDA, "O preço de retorno já não comporta o plano original.")
    erros = bloqueios(dict(novo, custo_bps=item["custo"]["total_bps"]), d, cfg)
    if erros:
        return _status(item, INVALIDA, erros[0])
    item.update(
        entrada=atual,
        rr=novo["rr"],
        rr_pior=novo["rr_pior"],
        stop_atr=novo["stop_atr"],
        reteste_em=m.iso(ts),
    )
    return _status(
        item,
        PRONTA,
        "Retorno observado na oferta atual. Exige nova análise e votação independente.",
    )


def _analisar(s, d, cfg, agora, anterior):
    item = _base(s, d, cfg, agora, anterior.get("estado"))
    fim = int(m.hora(d["fim_5m"]).timestamp())
    barras = decisao5._fechadas(d, 21 * 12 + 11)
    niveis, baixos, altos = _estrutura(d, barras, fim)
    item["niveis"] = niveis
    # A agenda macro também pode reter um plano imediato. Só retomar um
    # rompimento quando houver uma condição de preço gravada como tal.
    if (
        anterior.get("estado") in (CONFIRMACAO, ENTRADA)
        and anterior.get("tipo_entrada") == "condicional"
    ):
        return _retomar(item, anterior, d, cfg, agora, barras, fim)
    if not item["executavel"]:
        return _status(item, FORMACAO, "Preço indicativo. Aguardar compra e venda simultâneas.")
    if not m.numero(d.get("atr_14")) or niveis[0]["barras"] < 4:
        return _status(item, FORMACAO, "Série ou ATR insuficiente para medir os níveis.")
    if m.hora(item["validade"]) < agora + timedelta(minutes=2):
        return _status(item, FORMACAO, "Menos de dois minutos restantes para análise.")
    return _construir(item, d, cfg, baixos, altos)


def _anteriores(hist, agora):
    for r in reversed(hist):
        if r.get("modo") not in ("coleta", "simulacao"):
            continue
        fim = m.hora(r.get("fim"))
        if not fim or fim > agora:
            continue
        resultado = {}
        for i in (r.get("fila6") or {}).get("itens", []):
            if not isinstance(i, dict) or not isinstance(i.get("simbolo"), str):
                continue
            registrado = m.hora(i.get("criado_em"))
            if registrado and registrado <= fim and i.get("estado") in ESTADOS:
                resultado[i["simbolo"]] = i
        return resultado
    return {}


def avaliar(mercado, hist, cfg, agora):
    """Atualiza apenas os ativos recebidos. O histórico anterior permanece imutável."""
    validar_custos(cfg)
    antes = _anteriores(hist, agora)
    itens, encerradas = [], []
    for s in dict.fromkeys([*mercado, *antes]):
        d = mercado.get(s)
        if d is not None:
            d.pop("estrategia6", None)
        anterior = antes.get(s, {})
        valida = bool(d and _cotacao_valida(d, cfg, agora) and d.get("simbolo", s) == s)
        if anterior.get("estado") in (ENTRADA, CONFIRMACAO, PRONTA):
            prazo = m.hora(anterior.get("validade"))
            if not prazo or agora >= prazo:
                encerrada = _status(
                    dict(anterior, anterior=anterior["estado"]),
                    INVALIDA,
                    "Prazo original encerrado.",
                )
                encerradas.append(encerrada)
                if not valida:
                    itens.append(encerrada)
                    continue
                anterior = encerrada
            elif d is None and anterior["estado"] in (ENTRADA, CONFIRMACAO):
                # Uma rodada rápida pode não abranger o símbolo. Guardar a espera, sem renová-la.
                itens.append(
                    dict(
                        anterior,
                        anterior=anterior["estado"],
                        executavel=False,
                        pronto=False,
                        motivo="Fora do universo consultado. Prazo original mantido.",
                    )
                )
                continue
            elif not valida:
                encerrada = _status(
                    dict(anterior, anterior=anterior["estado"]),
                    INVALIDA,
                    "Sem nova cotação válida para verificar a hipótese.",
                )
                itens.append(encerrada)
                encerradas.append(encerrada)
                continue
        if not valida:
            continue
        item = _analisar(s, d, cfg, agora, anterior)
        if item["estado"] == INVALIDA:
            encerradas.append(item)
        d["estrategia6"] = item
        itens.append(item)
    ordem = {p: i for i, p in enumerate((PRONTA, ENTRADA, CONFIRMACAO, FORMACAO, INVALIDA))}
    itens.sort(
        key=lambda i: (
            ordem[i["estado"]],
            i.get("distancia_bps") if i.get("distancia_bps") is not None else float("inf"),
            i["simbolo"],
        )
    )
    contagem = Counter(i["estado"] for i in itens)
    return dict(
        itens=itens,
        resumo={k: contagem[k] for k in ESTADOS},
        encerradas=encerradas,
        metodo="Pivôs encerrados, ofertas atuais, custo total e margem de ruído. Releitura manual. Prontidão técnica não aprova operações.",
    )
