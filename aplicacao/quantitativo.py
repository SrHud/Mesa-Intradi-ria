"""Quantitativo da Mesa V7. Só lê velas fechadas, nunca vota e não faz I/O."""

from datetime import UTC, datetime
from math import isfinite
from random import Random
from statistics import fmean

import gatilhos


def instante(valor):
    """Unix em segundos. Recusa carimbos sem fuso e milissegundos ambíguos."""
    if type(valor) in (int, float):
        return valor if 0 < valor < 32_503_680_000 else None
    try:
        dt = valor if isinstance(valor, datetime) else datetime.fromisoformat(valor)
        return dt.timestamp() if dt.tzinfo else None
    except (OverflowError, TypeError, ValueError, OSError):
        return None


def horario(t):
    return datetime.fromtimestamp(t, UTC).isoformat().replace("+00:00", "Z")


def positivo(v):
    return type(v) in (int, float) and 1e-12 < v < 1e14 and isfinite(v)


def velas_fechadas(linhas, segundos, corte):
    """Devolve abertura UTC -> OHLCV. Lacunas, duplicatas e dados futuros não são interpolados."""
    barras, duplicatas = {}, set()
    if not isinstance(linhas, (list, tuple)) or not corte:
        return barras
    for linha in linhas:
        if not isinstance(linha, (list, tuple)) or len(linha) < 5:
            continue
        t, o, h, minima, c = linha[:5]
        if type(t) is not int or t <= 0 or t % segundos or t + segundos > corte:
            continue
        if (
            not all(positivo(x) for x in (o, h, minima, c))
            or not minima <= min(o, c) <= max(o, c) <= h
        ):
            continue
        if t in barras:
            duplicatas.add(t)
        barras[t] = (o, h, minima, c, linha[5] if len(linha) > 5 else None)
    for t in duplicatas:
        del barras[t]
    return barras


def plano_valido(p):
    if (
        "regra" in p or str(p.get("versao", "")).startswith(("3.", "4.", "5.", "6.", "7.", "8."))
    ) and not gatilhos.valida(p):
        return False
    if not all(positivo(p.get(k)) for k in ("entrada", "stop", "alvo", "custo_bps")):
        return False
    s, e, a = p["stop"], p["entrada"], p["alvo"]
    return (
        p["custo_bps"] < 10000
        and p.get("tipo_entrada") in ("imediata", "condicional")
        and ((p.get("lado") == "compra" and s < e < a) or (p.get("lado") == "venda" and a < e < s))
    )


def desfecho(p, barras, passo, horizonte, inicio=0, decisao=None):
    """Hipótese de execução OHLC. Interrompe no primeiro buraco ou ambiguidade.

    Usa uma sequência de velas completas após a decisão. Em execução imediata
    entra na abertura da primeira vela, se ainda dentro dos níveis de saída.
    Em ordem condicional exige toque na entrada. Gaps adversos no stop saem
    pela abertura, e gaps favoráveis nunca melhoram o alvo programado.
    """
    barras = list(barras)[:horizonte]
    barras.extend([None] * (horizonte - len(barras)))
    comeco, tipo, prazo, falha = gatilhos.preparar(p, barras, passo, inicio, decisao)
    if falha == "cancelada":
        return dict(
            estado="sem_entrada", velas=comeco, cancelamento="Stop tocado antes da confirmação."
        )
    if falha:
        return dict(estado=falha, velas=comeco)
    direcao = 1 if p["lado"] == "compra" else -1
    stop, alvo, custo = p["stop"], p["alvo"], p["custo_bps"] / 10000
    entrada = None
    mae = 0
    for i in range(comeco, horizonte):
        if entrada is None and i >= prazo:
            return dict(estado="sem_entrada", velas=i)
        barra = barras[i] if i < len(barras) else None
        if barra is None:
            return dict(estado="lacuna", velas=i)
        o, h, minima, c = barra[:4]
        pior, melhor = (minima, h) if direcao == 1 else (h, minima)
        bate_stop = (pior - stop) * direcao <= 0
        bate_alvo = (melhor - alvo) * direcao >= 0
        if entrada is None:
            if tipo == "imediata":
                if not min(stop, alvo) < o < max(stop, alvo):
                    return dict(estado="gap", velas=i + 1)
                motivo = gatilhos.cancelar_abertura(p, o)
                if motivo:
                    return dict(estado="sem_entrada", velas=i + 1, cancelamento=motivo)
                entrada = o
            else:
                if (o - stop) * direcao <= 0:
                    return dict(estado="gap", velas=i + 1)
                if not minima <= p["entrada"] <= h:
                    if bate_stop:
                        return dict(estado="gap", velas=i + 1)
                    continue
                entrada = p["entrada"]
                if o != entrada and (bate_stop or bate_alvo):
                    return dict(estado="ambiguo", velas=i + 1)
            # O denominador é o risco registrado antes da entrada, mesmo quando
            # a abertura observada diverge do preço pretendido.
            risco = abs(p["entrada"] - stop) + p["entrada"] * custo
            primeira = i

        if (o - stop) * direcao <= 0:
            estado, saida, pior = "stop", o, o
        elif (o - alvo) * direcao >= 0:
            estado, saida, pior = "alvo", alvo, o
        elif bate_stop and bate_alvo:
            return dict(estado="ambiguo", velas=i + 1)
        elif bate_stop:
            estado, saida, pior = "stop", stop, stop
        elif bate_alvo:
            estado, saida = "alvo", alvo
        elif i + 1 == horizonte:
            estado, saida = "prazo", c
        else:
            mae = max(mae, (entrada - pior) * direcao)
            continue
        mae = max(mae, (entrada - pior) * direcao)
        saldo = (saida - entrada) * direcao - entrada * custo
        return dict(
            estado=estado,
            entrada_na_vela=primeira + 1,
            velas=i + 1,
            minutos=(i + 1 - primeira) * passo / 60,
            preco_entrada=entrada,
            preco_saida=saida,
            r=round(saldo / risco, 6),
            liquido_pct=round(100 * saldo / entrada, 6),
            mae_r=round(mae / risco, 6),
        )
    return dict(estado="sem_entrada", velas=horizonte)


def monte_carlo(retornos):
    """Bootstrap de blocos de 3 resultados consecutivos, reprodutível e exploratório."""
    if len(retornos) < 60:
        return None
    gerador = Random(204221)
    totais, recuos = [], []
    for _ in range(1000):
        saldo = pico = recuo = 0
        for _ in range(10):
            k = gerador.randrange(len(retornos) - 2)
            for x in retornos[k : k + 3]:
                saldo += x
                pico = max(pico, saldo)
                recuo = max(recuo, pico - saldo)
        totais.append(saldo)
        recuos.append(recuo)
    totais.sort()
    recuos.sort()
    return dict(
        simulacoes=1000,
        horizonte=30,
        bloco=3,
        p05_r=round(totais[49], 3),
        mediana_r=round(totais[499], 3),
        p95_r=round(totais[949], 3),
        drawdown_p95_r=round(recuos[949], 3),
    )


def _assinatura(bloco):
    # Calculada sem acesso a qualquer barra posterior ao ponto de comparação.
    topo = max(b[1] for b in bloco)
    fundo = min(b[2] for b in bloco)
    faixa = topo - fundo
    if faixa <= 0:
        return None
    inicio, fim = bloco[0][0], bloco[-1][3]
    return ((fim - inicio) / faixa, (fim - fundo) / faixa, faixa / inicio)


def _semelhante(base, outro):
    if not outro:
        return False
    tendencia, posicao, amplitude = base
    impulso, fecho, oscilacao = outro
    return (
        abs(tendencia - impulso) <= 0.25
        and abs(posicao - fecho) <= 0.20
        and 0.6 * amplitude <= oscilacao <= 1.6 * amplitude
    )


def _media(valores):
    return round(fmean(valores), 4) if valores else None


def contexto_velas(bloco, fim):
    """Fatores calculados só com o bloco passado. Fuso UTC constante em todas as praças."""
    caminho = sum(abs(b[3] - b[0]) for b in bloco)
    eficiencia = (bloco[-1][3] - bloco[0][0]) / caminho if caminho > 0 else 0
    regime = "alta" if eficiencia > 0.35 else "baixa" if eficiencia < -0.35 else "lateral"
    vols = [b[4] for b in bloco]
    volume = None
    if all(type(v) in (float, int) and 0 <= v < 1e20 for v in vols) and sum(vols[:-1]):
        volume = "pico" if vols[-1] >= 1.5 * fmean(vols[:-1]) else "habitual"
    return (fim % 86400 // 14400, regime, volume)


def intervalo(acertos, n):
    """Faixa de Wilson, nominal de 95%. Dependência entre sessões pode alargá-la."""
    if not n:
        return None
    p, z = acertos / n, 1.96
    meio = p + z * z / (2 * n)
    margem = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return [round(100 * x / (1 + z * z / n), 2) for x in (meio - margem, meio + margem)]


def calibrar(pares):
    """Faixas de frequência de alvo entre entradas com desfecho, em dados posteriores."""
    grupos = [[] for _ in range(5)]
    for prevista, observado in pares:
        if type(prevista) in (float, int) and 0 <= prevista <= 1:
            grupos[min(4, int(prevista * 5))].append((prevista, observado))
    return [
        dict(
            faixa=f"{i * 20}–{(i + 1) * 20}%",
            n=len(g),
            prevista_pct=round(100 * fmean(x[0] for x in g), 2),
            observada_pct=round(100 * fmean(x[1] for x in g), 2),
        )
        for i, g in enumerate(grupos)
        if g
    ]


def analisar(p, d, agora, cfg):
    """Procura janelas de preço parecidas no próprio ativo, encerradas antes da consulta.

    Cada bloco usa seis velas de contexto mais o horizonte futuro já realizado.
    O primeiro candidato elegível reserva o bloco inteiro, independentemente do
    resultado. O relógio do último preço também limita o recorte informacional.
    """
    limite = instante(agora)
    ts = instante(d.get("instante"))
    corte = min(limite, ts) if ts and limite else limite
    saida = dict(
        n=0,
        suficiente=False,
        resumo="Plano ou relógio inválido para comparação.",
        oportunidade_ate=None,
        comparaveis=0,
        com_inicio=0,
        completos=0,
        cobertura_integral_pct=None,
        sem_entrada=0,
        ambiguos=0,
        acerto_pct=None,
        taxa_alvo_pct=None,
        taxa_stop_pct=None,
        taxa_prazo_pct=None,
        ic_alvo_pct=None,
        cobertura_pct=None,
        confianca="Insuficiente",
        contextual=dict(n=0, taxa_alvo_pct=None, expectativa_r=None),
        payoff=None,
        expectativa_r=None,
        ganho_medio_r=None,
        perda_media_r=None,
        tempo_alvo_min=None,
        mae_r=None,
        mae_max_r=None,
        liquido_pct=None,
        monte_carlo=None,
        metodo="Seis velas de 5 min do ativo. Recorte complementar por faixa de 4 h UTC, tendência e pico de volume quando disponível. Sem controle de notícias ou spread histórico. Intervalo nominal de Wilson de 95% para a frequência de alvo.",
    )
    if not (
        plano_valido(p)
        and corte
        and d.get("simbolo") == p.get("simbolo")
        and p.get("simbolo")
        and positivo(d.get("preco"))
        and d.get("valido") is not False
    ):
        return saida
    fim = (
        instante(p.get("validade"))
        if p.get("validade")
        else limite + cfg.get("janela_min", 30) * 60
    )
    horizonte = min(int((fim - limite) // 300), 36) if fim else 0
    if horizonte < 1:
        return dict(saida, resumo="Não resta uma vela inteira de cinco minutos.")
    dados = velas_fechadas(d.get("historico_5m"), 300, corte)
    if not dados or corte - max(dados) - 300 >= 300:
        return dict(saida, resumo="Última vela fechada indisponível ou desatualizada.")
    atual = max(dados) - 5 * 300
    if any(t not in dados for t in range(atual, atual + 1800, 300)):
        return dict(saida, resumo="Menos de 6 velas recentes consecutivas para definir o padrão.")
    bloco_atual = [dados[t] for t in range(atual, atual + 1800, 300)]
    base = _assinatura(bloco_atual)
    classe_contexto = contexto_velas(bloco_atual, atual + 1800)
    if not base:
        return dict(saida, resumo="Série recente sem variação comparável.")
    saida.update(oportunidade_ate=horario(atual + 1800), horizonte_min=horizonte * 5)
    referencias = []
    especificas = []
    regra = p.get("regra") or {}
    precisa_minuto = regra.get("periodo") == "1m" or (
        regra.get("modo", "").startswith("reteste") and regra["prazo_min"] % 5 != 0
    )
    execucao = velas_fechadas(d.get("historico_1m"), 60, corte) if precisa_minuto else dados
    passo = 60 if precisa_minuto else 300
    saida["periodo_execucao"] = "1m" if precisa_minuto else "5m"
    disponivel = 0
    for t in sorted(dados):
        if t < disponivel:
            continue
        inicio = t + 1800
        final = inicio + horizonte * 300
        if final > atual:
            break
        if any(k not in dados for k in range(t, final, 300)):
            continue
        contexto = [dados[k] for k in range(t, inicio, 300)]
        if not _semelhante(base, _assinatura(contexto)):
            continue
        escala = contexto[-1][3] / d["preco"]
        plano = {**p, **{k: p[k] * escala for k in ("entrada", "stop", "alvo")}}
        saida["com_inicio"] += int(inicio in execucao)
        saida["completos"] += int(all(k in execucao for k in range(inicio, final, passo)))
        janela = (execucao.get(k) for k in range(inicio, final, passo))
        obs = desfecho(plano, janela, passo, horizonte * (300 // passo), inicio)
        disponivel = final
        saida["comparaveis"] += 1
        if "r" in obs:
            referencias.append(obs)
            if contexto_velas(contexto, inicio) == classe_contexto:
                especificas.append(obs)
        elif obs["estado"] == "sem_entrada":
            saida["sem_entrada"] += 1
        else:
            saida["ambiguos"] += 1
    if saida["comparaveis"]:
        saida["cobertura_pct"] = round(100 * (1 - saida["ambiguos"] / saida["comparaveis"]), 2)
        saida["cobertura_integral_pct"] = round(100 * saida["completos"] / saida["comparaveis"], 2)
    if not referencias:
        return dict(
            saida,
            resumo="Nenhum análogo com desfecho observável. Evidência histórica insuficiente.",
        )
    n = len(referencias)
    retornos = [x["r"] for x in referencias]
    ganhos = [x for x in retornos if x > 0]
    perdas = [-x for x in retornos if x < 0]
    alvos = [x["minutos"] for x in referencias if x["estado"] == "alvo"]
    minimo = 30
    suficiente = n >= minimo and saida["ambiguos"] <= 0.30 * saida["comparaveis"]
    qualidade = "Amostra exploratória" if suficiente else "Amostra ou cobertura insuficiente"
    nc = len(especificas)
    return dict(
        saida,
        n=n,
        suficiente=suficiente,
        confianca="Exploratória" if suficiente else "Insuficiente",
        ic_alvo_pct=intervalo(len(alvos), n),
        taxa_stop_pct=round(100 * sum(x["estado"] == "stop" for x in referencias) / n, 2),
        taxa_prazo_pct=round(100 * sum(x["estado"] == "prazo" for x in referencias) / n, 2),
        contextual=dict(
            n=nc,
            expectativa_r=_media([x["r"] for x in especificas]),
            taxa_alvo_pct=round(100 * sum(x["estado"] == "alvo" for x in especificas) / nc, 2)
            if nc
            else None,
        ),
        acerto_pct=round(len(ganhos) * 100 / n, 2),
        taxa_alvo_pct=round(len(alvos) * 100 / n, 2),
        tempo_alvo_min=_media(alvos),
        mae_r=_media([x["mae_r"] for x in referencias]),
        mae_max_r=max(x["mae_r"] for x in referencias),
        ganho_medio_r=_media(ganhos),
        perda_media_r=_media(perdas),
        payoff=round(fmean(ganhos) / fmean(perdas), 4) if ganhos and perdas else None,
        expectativa_r=_media(retornos),
        liquido_pct=_media([x["liquido_pct"] for x in referencias]),
        monte_carlo=monte_carlo(retornos),
        resumo=f"{qualidade} · {n} de {saida['comparaveis']} análogos de preço com resultado. "
        f"{len(alvos)} toques no alvo em até {horizonte * 5} min. Sem garantia de repetição.",
    )
