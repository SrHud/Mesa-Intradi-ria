"""Comparação local de critérios antes da votação. Sem rede, alteração de limites ou ordens."""

from collections import Counter, defaultdict
from datetime import datetime
from random import Random
from statistics import fmean

import cotacoes
import decisao5
import estrategia6
import motor as m
import quantitativo as q

METAS = (2.0, 1.8, 1.5)
PRAZOS = (15, 30, 60, 120)
PASSO = 300
JANELA = max(PRAZOS) * 60
AQUECIMENTO = 5
SEM_NIVEL = "Não há pivôs suficientes para a entrada e a saída."
STOP_CURTO = "Stop dentro do spread ou do ruído mínimo."
SEM_ESPACO = "Primeira barreira muito próxima após custos e desvio."
ALVO_DISTANTE = "Alvo além do alcance de referência."
INDEFINIDO = "Custo sem referência válida."


def _custo(d, cfg):
    # Compartilhar a regra da fila. Nunca usar o spread de hoje sobre velas antigas.
    if not q.positivo(cfg["piso_custo_bps"].get(d.get("classe"))):
        return None
    bruto = estrategia6.custo(d, cfg).get("total_bps")
    return bruto if q.positivo(bruto) and bruto < 10000 else None


def _identidade(s, d):
    classe, moeda = d.get("classe"), d.get("moeda")
    if s in cotacoes.REFERENCIAS or d.get("somente_referencia") or classe == "commodity":
        return "Apenas referência."
    esperado = cotacoes._ATIVOS.get(s)
    moedas = {"acao_br": ("BRL",), "acao_us": ("USD",), "cripto": ("USD",), "forex": ("USD", "BRL")}
    if (
        d.get("simbolo", s) != s
        or not isinstance(classe, str)
        or moeda not in moedas.get(classe, ())
        or not isinstance(d.get("fonte", ""), str)
        or (esperado and (classe, moeda) != esperado[:2])
    ):
        return "Código, classe ou moeda incompatível."
    return ""


def _bloqueio(d, agora, cfg):
    if not d.get("valido") or d.get("divergencia") or not q.positivo(d.get("preco")):
        return d.get("motivo") or "Dados indisponíveis ou divergentes."
    ts, fim = q.instante(d.get("instante")), q.instante(d.get("fim_5m"))
    if not ts or not 0 <= agora.timestamp() - ts <= cfg["idade_max_s"]:
        return "Preço vencido ou sem horário confiável."
    if not fim or not 0 <= agora.timestamp() - fim < PASSO or ts < fim:
        return "Vela de cinco minutos fora da janela."
    if (m.limite(d, agora, cfg) - agora).total_seconds() < 120:
        return "Menos de dois minutos até o encerramento."
    bid, ask = d.get("bid"), d.get("ask")
    if not (q.positivo(bid) and q.positivo(ask) and bid <= ask):
        return "Faltam ofertas válidas dos dois lados."
    if not q.positivo(d.get("atr_14")):
        return "ATR indisponível."
    return ""


def _geometria(d, cfg, niveis):
    """Uma leitura de pivôs por lado, independente da meta e do desfecho."""
    bid, ask = d["bid"], d["ask"]
    margem = max(ask - bid, cfg.get("ruido_atr6", 0.25) * d["atr_14"])
    for sentido, entrada, saida in ((1, ask, bid), (-1, bid, ask)):
        baixo, alto = niveis[sentido] if niveis else decisao5._niveis(d, entrada, sentido)
        stop, barreira = (baixo, alto) if sentido == 1 else (alto, baixo)
        if stop is None or barreira is None:
            yield SEM_NIVEL
        elif sentido * (saida - stop) <= 0 or sentido * (saida - stop) + entrada * 1e-12 < margem:
            yield STOP_CURTO
        else:
            pior = decisao5._pior(entrada, stop, sentido, cfg)
            yield sentido, entrada, stop, barreira, pior


def _planos(d, cfg, taxa, niveis=None):
    """A meta precisa caber até a barreira mesmo na pior entrada autorizada."""
    geometrias = list(_geometria(d, cfg, niveis))
    viaveis = {}
    motivos = {}
    for rr in METAS:
        falhas = []
        for g in geometrias:
            if isinstance(g, str):
                falhas.append(g)
                continue
            sentido, entrada, stop, barreira, pior = g
            distancia = rr * abs(pior - stop) + (1 + rr) * pior * taxa / 10000
            alvo = pior + sentido * distancia
            if sentido * (barreira - alvo) + entrada * 1e-12 < 0:
                falhas.append(SEM_ESPACO)
            elif abs(alvo - entrada) > cfg["alcance_atr"] * d["atr_14"]:
                falhas.append(ALVO_DISTANTE)
            else:
                viaveis[rr] = dict(
                    lado="compra" if sentido == 1 else "venda",
                    entrada=entrada,
                    stop=stop,
                    alvo=alvo,
                    custo_bps=taxa,
                )
                break
        if rr not in viaveis:
            # Não perder o impedimento do segundo lado quando for diferente.
            motivos[rr] = " / ".join(sorted(set(falhas)))
    return viaveis, motivos


def fotografia(mercado, cfg, agora):
    """Usar o universo antes do corte. Os resultados nunca reordenam os candidatos."""
    ts = q.instante(agora)
    if not ts:
        raise ValueError("Horário de análise sem fuso ou inválido.")
    instante = datetime.fromtimestamp(ts, m.BR)
    itens, motivos = [], Counter()
    grupos = {rr: [] for rr in METAS}
    elegiveis = 0
    for s, d in sorted(mercado.items()):
        if not isinstance(d, dict):
            motivos["Instrumento sem dados."] += 1
            continue
        identidade = _identidade(s, d)
        if identidade:
            motivos[identidade] += 1
            continue
        elegivel = bool(d.get("valido") and not d.get("divergencia"))
        elegiveis += int(elegivel)
        falha = _bloqueio(d, instante, cfg)
        taxa = _custo(d, cfg) if not falha else None
        planos, erros = _planos(d, cfg, taxa) if taxa else ({}, {})
        motivo = falha or (INDEFINIDO if not taxa else erros.get(METAS[0], ""))
        if motivo:
            motivos[motivo] += 1
        for rr in planos:
            grupos[rr].append(s)
        if elegivel:
            itens.append(
                dict(
                    simbolo=s,
                    classe=d.get("classe"),
                    custo_bps=taxa,
                    rr=list(planos),
                    motivo=motivo,
                )
            )
    base = set(grupos[METAS[0]])
    criterios = [
        dict(rr=rr, candidatos=len(g), simbolos=g, novos=sorted(set(g) - base))
        for rr, g in grupos.items()
    ]
    return dict(
        total=len(mercado),
        elegiveis=elegiveis,
        criterios=criterios,
        itens=itens,
        uniao=sorted(set().union(*grupos.values())),
        motivos=dict(motivos.most_common()),
        metodo="Antes da seleção. Pivôs de 5 min, spread, taxas, ruído e pior entrada admissível. Os motivos são do cenário de 2R. As metas alternativas servem apenas para pesquisa.",
    )


def _media(xs):
    return round(fmean(xs), 6) if xs else None


def _percentual(a, b):
    return round(100 * a / b, 2) if b else None


def _intervalo(dias):
    """Reamostrar dias inteiros, agrupando os instrumentos simultâneos."""
    if len(dias) < 5:
        return None
    pesos = [(sum(d), len(d)) for d in dias]
    rng = Random(606)
    amostras = []
    for _ in range(1000):
        total = quantidade = 0
        for _ in pesos:
            soma, n = rng.choice(pesos)
            total += soma
            quantidade += n
        amostras.append(total / quantidade)
    amostras.sort()
    return [round(amostras[i], 6) for i in (24, 974)]


class _Amostra:
    def __init__(self, rr, prazo):
        self.rr = rr
        self.prazo = prazo
        self.dias = defaultdict(list)
        self.estresse = []
        self.ocorrencias = Counter()
        self.precoces = 0
        self.falhas = Counter()
        self.bloqueios = Counter()
        self.candidatos = 0

    def observar(self, dia, t, plano, motivo, futuras, cfg):
        if not plano:
            self.bloqueios[motivo] += 1
            return
        self.candidatos += 1
        if futuras is None:
            self.falhas["lacuna"] += 1
            return
        velas = self.prazo // 5
        p = dict(
            plano,
            tipo_entrada="imediata",
            regra=dict(modo="imediata", periodo="", volume_min=None, prazo_min=None),
            exposicao_pct=min(1, cfg["exposicao_max_pct"]),
            limites_execucao=dict(cfg, rr_min=self.rr),
        )
        obs = q.desfecho(p, futuras, PASSO, velas, t)
        estado = obs["estado"]
        if "r" not in obs:
            self.falhas[estado] += 1
            return
        risco = abs(p["entrada"] - p["stop"]) + p["entrada"] * p["custo_bps"] / 10000
        extra = obs["preco_entrada"] * p["custo_bps"] / 20000
        self.dias[dia].append(obs["r"])
        self.estresse.append(obs["r"] - extra / risco)
        self.ocorrencias[estado] += 1
        self.precoces += int(estado == "stop" and obs["velas"] == 1)

    def resumo(self):
        valores = [r for vs in self.dias.values() for r in vs]
        evolucao = [
            dict(dia=data, n=len(self.dias[data]), media_r=_media(self.dias[data]))
            for data in sorted(self.dias)
        ]
        return dict(
            rr=self.rr,
            prazo_min=self.prazo,
            candidatos=self.candidatos,
            entradas=len(valores),
            dias=len(self.dias),
            cobertura_pct=_percentual(len(valores), self.candidatos),
            alvos=self.ocorrencias["alvo"],
            stops=self.ocorrencias["stop"],
            por_prazo=self.ocorrencias["prazo"],
            stops_precoces=self.precoces,
            media_r=_media(valores),
            estresse_r=_media(self.estresse),
            ic95_r=_intervalo([self.dias[k] for k in sorted(self.dias)]),
            falhas=dict(self.falhas),
            bloqueios=dict(self.bloqueios),
            evolucao=evolucao,
            suficiente=len(valores) >= 30
            and len(self.dias) >= 5
            and len(valores) >= 0.7 * self.candidatos,
        )


def _pivos(contexto, tamanho):
    """Pivôs dos mesmos 105 minutos, em 21 velas de 5 ou sete velas de 15."""
    preco = contexto[-1][3]
    if tamanho == 5:
        barras = [(b[2], b[1]) for b in contexto]
    else:
        trios = (contexto[i : i + 3] for i in range(0, 21, 3))
        barras = [(min(x[2] for x in grupo), max(x[1] for x in grupo)) for grupo in trios]
    baixos = [min(x[0] for x in barras)]
    altos = [max(x[1] for x in barras)]
    for a, b, c in zip(barras, barras[1:], barras[2:]):
        if b[0] <= min(a[0], c[0]) and b[0] < max(a[0], c[0]):
            baixos.append(b[0])
        if b[1] >= max(a[1], c[1]) and b[1] > min(a[1], c[1]):
            altos.append(b[1])
    return {
        1: (
            max((b for b in baixos if b < preco), default=None),
            min((a for a in altos if a >= preco), default=None),
        ),
        -1: (
            max((b for b in baixos if b <= preco), default=None),
            min((a for a in altos if a > preco), default=None),
        ),
    }


def _janelas(barras, corte):
    """Grade comum a todas as metas. Apenas os 105 min anteriores entram na seleção."""
    dias = set()
    for abertura in sorted(barras):
        t = abertura + PASSO
        # Horas pares de Brasília. Resultados de 120 min sem sobreposição no mesmo ativo.
        if (t - 3 * 3600) % JANELA or t + JANELA > corte:
            continue
        contexto = [barras.get(k) for k in range(t - 21 * PASSO, t, PASSO)]
        if None in contexto:
            continue
        dia = datetime.fromtimestamp(t, m.BR).date().isoformat()
        dias.add(dia)
        if len(dias) <= AQUECIMENTO:
            continue
        atr = round(
            fmean(
                max(b[1], a[3]) - min(b[2], a[3]) for a, b in zip(contexto[-15:], contexto[-14:])
            ),
            8,
        )
        preco = contexto[-1][3]
        yield (
            t,
            dia,
            dict(
                preco=preco,
                bid=preco,
                ask=preco,
                serie_5m=contexto,
                atr_14=atr,
            ),
        )


def estudar(series, mercado, cfg, corte):
    """Janela futura fixa para os doze cenários. Apenas treinamento manual com arquivo conferido."""
    ts = q.instante(corte)
    if not ts:
        raise ValueError("Horário de corte sem fuso ou inválido.")
    grupos = {i: [_Amostra(rr, prazo) for rr in METAS for prazo in PRAZOS] for i in (5, 15)}
    avisos = []
    datas = set()
    janelas = completas = ativos = 0
    custos = {}
    for s, b in sorted(series.items()):
        d = mercado.get(s)
        if not isinstance(b, dict) or not isinstance(d, dict):
            avisos.append(f"{s} · instrumento sem identificação confiável.")
            continue
        identidade = _identidade(s, d)
        if identidade:
            avisos.append(f"{s} · {identidade}")
            continue
        if (
            any(k in b and b[k] != d.get(k) for k in ("classe", "moeda", "fonte", "instrumento"))
            or b.get("simbolo", s) != s
        ):
            avisos.append(f"{s} · série de outro instrumento, moeda, classe ou praça.")
            continue
        taxa = _custo(dict(simbolo=s, classe=d.get("classe"), fonte=d.get("fonte")), cfg)
        ate = q.instante(d["instante"]) if "instante" in d else ts
        if not taxa or not ate or ate > ts:
            avisos.append(f"{s} · custo ou horário inválido.")
            continue
        bruto = b.get("historico_5m")
        if (
            not isinstance(bruto, (list, tuple))
            or b.get("passo", PASSO) != PASSO
            or b.get("periodo", "5m") != "5m"
            or any(
                isinstance(linha, (list, tuple))
                and linha
                and type(linha[0]) is int
                and 0 < linha[0] < ate
                and linha[0] % PASSO
                for linha in bruto
            )
        ):
            avisos.append(f"{s} · série de cinco minutos ausente ou frequência incompatível.")
            continue
        barras = q.velas_fechadas(bruto, PASSO, ate)
        antes = janelas
        for t, dia, ponto in _janelas(barras, ate):
            janelas += 1
            datas.add(dia)
            leituras = {}
            for periodo in grupos:
                if ponto["atr_14"] > 0:
                    niveis = _pivos(ponto["serie_5m"], periodo)
                    leituras[periodo] = _planos(ponto, cfg, taxa, niveis)
                else:
                    leituras[periodo] = {}, dict.fromkeys(METAS, "ATR indisponível.")
            # Só revelar as velas posteriores depois de congelar todos os planos.
            futuras = [barras.get(k) for k in range(t, t + JANELA, PASSO)]
            if None in futuras:
                futuras = None
            else:
                completas += 1
            for periodo, variantes in grupos.items():
                planos, motivos = leituras[periodo]
                for g in variantes:
                    g.observar(dia, t, planos.get(g.rr), motivos.get(g.rr), futuras, cfg)
        if janelas > antes:
            ativos += 1
            custos[s] = taxa
        else:
            avisos.append(f"{s} · sem blocos após reservar cinco datas iniciais.")
    if completas < janelas:
        avisos.append(
            f"{janelas - completas} janelas com lacunas na janela posterior comum de 120 min."
        )
    if not completas:
        avisos.append("Ainda sem janelas completas para validação temporal.")
    return dict(
        corte=q.horario(ts),
        dias=len(datas),
        ativos=ativos,
        janelas=janelas,
        completas=completas,
        cobertura_pct=_percentual(completas, janelas),
        aquecimento=AQUECIMENTO,
        inicio_teste=min(datas, default=None),
        fim_teste=max(datas, default=None),
        custos_bps=custos,
        cenarios=[g.resumo() for g in grupos[5]],
        cenarios15=[g.resumo() for g in grupos[15]],
        avisos=avisos,
        metodo=(
            "Pesquisa mecânica, sem votos. Cinco datas iniciais reservadas por ativo. Horas pares de Brasília. "
            "Pivôs de 5 ou 15 min nos mesmos 105 min. ATR de 5 min, ruído mínimo configurado e alvo calculado na pior entrada. "
            "Os 12 cenários de cada resolução compartilham horários e exigem as 24 velas seguintes completas. "
            "Sem livro histórico, a simulação usa o fechamento como cotação e custos parametrizados. "
            "Entrada na abertura seguinte, exposição até 1%, estresse com custo 50% maior. "
            "Intervalo exploratório de 95% por reamostragem de dias inteiros a partir de cinco datas com desfecho. "
            "Cobertura por cenário é a fração de candidatos com resultado mensurável. Nenhuma mudança automática."
        ),
    )
