"""Treino cronológico local. Não consulta rede, não abre sessões de IA e não altera a mesa.

Duas referências mecânicas com as mesmas janelas, custos, stop e horizonte disputam
apenas a escolha de direção. As previsões usam resultados de blocos já encerrados.
"""

from collections import Counter, defaultdict, deque
from statistics import fmean
from datetime import datetime, timedelta, timezone

import quantitativo as q

NOMES = ("Continuação", "Reversão")
MINIMO = 30


class Frequencias:
    """Aprende por símbolo e estratégia. A referência usa todas as janelas passadas do ativo."""

    def __init__(self):
        self.n = 0
        self.alvos = 0
        self.grupos = defaultdict(Counter)

    def prever(self, chave):
        if self.n < MINIMO:
            return None, None
        base = self.alvos / self.n
        grupo = self.grupos[chave]
        # Com pouco histórico contextual, a estimativa se aproxima da frequência geral anterior.
        return (grupo["alvos"] + 20 * base) / (grupo["n"] + 20), base

    def registrar(self, chave, alvo):
        self.n += 1
        self.alvos += alvo
        self.grupos[chave]["n"] += 1
        self.grupos[chave]["alvos"] += alvo


def _planos(contexto, custo_bps, rr):
    """Só enxerga as seis velas anteriores. Ambos os controles têm os mesmos níveis relativos."""
    inicio, preco = contexto[0][0], contexto[-1][3]
    if inicio == preco:
        return []
    faixa = max(b[1] for b in contexto) - min(b[2] for b in contexto)
    distancia = max(faixa / 2, preco / 10000)
    custo = preco * custo_bps / 10000
    alvo = rr * (distancia + custo) + custo
    if max(distancia, alvo) >= preco:
        return []
    sentido = 1 if preco > inicio else -1
    return [
        dict(
            lado="compra" if lado > 0 else "venda",
            tipo_entrada="imediata",
            entrada=preco,
            stop=preco - lado * distancia,
            alvo=preco + lado * alvo,
            custo_bps=custo_bps,
            regra=dict(modo="imediata", periodo="", volume_min=None, prazo_min=None),
        )
        for lado in (sentido, -sentido)
    ]


def _reproduzir(simbolo, dados, custo_bps, rr, horizonte, corte):
    """O contexto e a janela seguinte nunca são reutilizados dentro deste ativo."""
    previsores = [Frequencias(), Frequencias()]
    disponivel = 0
    for t in sorted(dados):
        if t < disponivel:
            continue
        decisao = t + 1800
        fim = decisao + horizonte * 300
        if fim > corte:
            break
        if any(k not in dados for k in range(t, decisao, 300)):
            continue
        contexto = [dados[k] for k in range(t, decisao, 300)]
        planos = _planos(contexto, custo_bps, rr)
        if not planos:
            continue
        disponivel = fim
        chave = q.contexto_velas(contexto, decisao)
        # Congela as duas previsões antes de consultar as velas posteriores.
        estimativas = [f.prever(chave) for f in previsores]
        posteriores = [dados.get(k) for k in range(decisao, fim, 300)]
        resultados = [q.desfecho(p, posteriores, 300, horizonte, decisao) for p in planos]
        if any("r" not in x for x in resultados):
            yield None
            continue
        par = []
        for p, previsor, (prevista, base), obs in zip(
            planos, previsores, estimativas, resultados, strict=True
        ):
            # Conserva a mesma unidade de risco do cenário-base para comparar custos 50% maiores.
            risco = abs(p["entrada"] - p["stop"]) + p["entrada"] * custo_bps / 10000
            extra = obs["preco_entrada"] * custo_bps / 20000
            par.append(
                dict(
                    lado=p["lado"],
                    estado=obs["estado"],
                    r=obs["r"],
                    estresse_r=round(obs["r"] - extra / risco, 6),
                    prevista=prevista,
                    base=base,
                    anteriores=previsor.n,
                )
            )
        for previsor, resultado in zip(previsores, par, strict=True):
            previsor.registrar(chave, resultado["estado"] == "alvo")
        yield dict(simbolo=simbolo, decisao=q.horario(decisao), fim=q.horario(fim), par=par)


def _media(numeros):
    return round(fmean(numeros), 5) if numeros else None


def _resumo(nome, resultados):
    n = len(resultados)
    testes = [
        (x["prevista"], x["base"], int(x["estado"] == "alvo"))
        for x in resultados
        if x["prevista"] is not None
    ]
    ocorrencias = Counter(x["estado"] for x in resultados)
    return dict(
        nome=nome,
        n=n,
        acerto_pct=round(100 * sum(x["r"] > 0 for x in resultados) / n, 2) if n else None,
        expectativa_r=_media([x["r"] for x in resultados]),
        estresse_r=_media([x["estresse_r"] for x in resultados]),
        alvo_pct=round(100 * ocorrencias["alvo"] / n, 2) if n else None,
        stop_pct=round(100 * ocorrencias["stop"] / n, 2) if n else None,
        prazo_pct=round(100 * ocorrencias["prazo"] / n, 2) if n else None,
        previsoes=len(testes),
        brier=_media([(p - y) ** 2 for p, _, y in testes]),
        referencia_brier=_media([(b - y) ** 2 for _, b, y in testes]),
        calibracao=q.calibrar([(p, y) for p, _, y in testes]),
    )


class _ValidacaoTemporal:
    """Conta os dois controles nos mesmos blocos posteriores e completos.

    A frequência de referência e a previsão contextual são as já congeladas
    por _reproduzir antes de observar o bloco. Nunca se recalibra com o teste
    que está sendo avaliado. O histórico cresce após cada previsão.
    """

    def __init__(self):
        self.dias = defaultdict(set)
        self.amostras = [defaultdict(list), defaultdict(list)]
        self.fuso = timezone(timedelta(hours=-3))

    def observar(self, registro):
        inicio = q.instante(registro["decisao"])
        fim = q.instante(registro["fim"])
        if not inicio or not fim or fim <= inicio:
            return

        # Um bloco que atravessa a mudança de dia não pertence a um único pregão de comparação.
        def dia(x):
            return datetime.fromtimestamp(x, self.fuso).date().isoformat()

        data = dia(inicio)
        if dia(inicio - 1800) != data or dia(fim - 1) != data:
            return
        vistos = self.dias[registro["simbolo"]]
        vistos.add(data)
        if len(vistos) <= 5 or any(x["prevista"] is None for x in registro["par"]):
            return
        for tabela, x in zip(self.amostras, registro["par"], strict=True):
            tabela[data].append(x)

    def resumir(self):
        controles = []
        for nome, tabela in zip(NOMES, self.amostras, strict=True):
            itens = [x for grupo in tabela.values() for x in grupo]
            medias = [fmean(x["r"] for x in grupo) for grupo in tabela.values()]
            controles.append(
                dict(
                    nome=nome,
                    dias=len(medias),
                    n=len(itens),
                    media_r=_media([x["r"] for x in itens]),
                    estresse_r=_media([x["estresse_r"] for x in itens]),
                    media_diaria_r=_media(medias),
                    dias_positivos=sum(v > 0 for v in medias),
                    brier=_media(
                        [(x["prevista"] - int(x["estado"] == "alvo")) ** 2 for x in itens]
                    ),
                    referencia_brier=_media(
                        [(x["base"] - int(x["estado"] == "alvo")) ** 2 for x in itens]
                    ),
                )
            )
        datas = self.amostras[0]
        return dict(
            dias=len(set().union(*self.dias.values())),
            dias_teste=len(datas),
            inicio_teste=min(datas, default=None),
            fim_teste=max(datas, default=None),
            janelas=controles[0]["n"],
            controles=controles,
            metodo="Por ativo, reserva os cinco primeiros dias com blocos válidos e exige 30 resultados anteriores. Depois, mede previsões já congeladas em janelas pareadas dentro do mesmo dia de Brasília. As frequências são atualizadas após cada desfecho. Indicadores mecânicos, sem votos de IA.",
        )


def executar(mercado, agora, cfg, progresso=None):
    """Treina sobre séries arquivadas. O serviço decide qual coleta utilizar."""
    corte = q.instante(agora)
    if not corte:
        raise ValueError("O horário da coleta precisa ter fuso explícito.")
    duracao = cfg.get("janela_min", 30)
    rr = cfg.get("rr_min", 2)
    if not (q.positivo(duracao) and 5 <= duracao <= 180 and q.positivo(rr)):
        raise ValueError("Prazo ou relação de risco inválida para treinamento.")
    horizonte = int(duracao // 5)
    candidatos = sorted(
        (s, d)
        for s, d in mercado.items()
        if d.get("historico_5m") and not d.get("somente_referencia")
    )
    acumulado = [[], []]
    temporal = _ValidacaoTemporal()
    detalhes = []
    rastros = deque(maxlen=12)
    avisos = []
    janelas = 0
    for i, (s, d) in enumerate(candidatos, 1):
        custo_bps = cfg.get("piso_custo_bps", {}).get(d.get("classe"))
        ts = q.instante(d["instante"]) if "instante" in d else corte
        if d.get("simbolo", s) != s or not q.positivo(custo_bps) or not ts or ts > corte:
            avisos.append(f"{s} · instrumento, horário ou custo inválido.")
        else:
            dados = q.velas_fechadas(d["historico_5m"], 300, ts)
            anteriores = len(acumulado[0])
            total = 0
            for registro in _reproduzir(s, dados, custo_bps, rr, horizonte, ts):
                total += 1
                if registro is None:
                    continue
                rastros.append(registro)
                temporal.observar(registro)
                for lista, x in zip(acumulado, registro["par"], strict=True):
                    lista.append(x)
            n = len(acumulado[0]) - anteriores
            janelas += total
            medias = [_media([x["r"] for x in lista[anteriores:]]) for lista in acumulado]
            detalhes.append(
                dict(simbolo=s, janelas=total, n=n, continuacao_r=medias[0], reversao_r=medias[1])
            )
            if n <= MINIMO:
                avisos.append(f"{s} · faltam janelas para calibrar uma previsão posterior.")
        if progresso:
            progresso(i, len(candidatos), s)
    n = len(acumulado[0])
    if not n:
        avisos.append("Faltam janelas históricas completas. Faça uma coleta com ativos elegíveis.")
    if n < janelas:
        avisos.append(
            f"{janelas - n} janelas sem comparação íntegra por lacunas, saltos ou sequência ambígua."
        )
    return dict(
        metodo=f"Simulação histórica em blocos distintos de 30 min de contexto e {horizonte * 5} min de observação. Entrada na abertura seguinte. Stop a meia amplitude do contexto, com mínimo de um ponto-base. Meta pela razão líquida configurada. Estresse com custo 50% maior. Calibração da frequência de alvo após 30 resultados anteriores por ativo, com tendência, faixa de 4 h UTC e volume disponível. Brier menor indica menor erro quadrático. Sem notícias históricas, execução real ou votos de IA.",
        corte=q.horario(corte),
        temporal5=temporal.resumir(),
        ativos=sum(d["n"] > 0 for d in detalhes),
        janelas=janelas,
        cobertura_pct=round(100 * n / janelas, 2) if janelas else None,
        estrategias=[_resumo(nome, dados) for nome, dados in zip(NOMES, acumulado, strict=True)],
        detalhes=detalhes,
        avisos=avisos,
        rastros=list(rastros),
    )
