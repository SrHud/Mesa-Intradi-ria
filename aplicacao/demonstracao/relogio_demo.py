"""Verificações de relógio e de cobertura exclusivas do laboratório demo.

O servidor carimba o instante de seu próprio fluxo. Um fuso é uma hipótese
por consulta, sem memória entre sessões. Não altera o Windows ou o terminal.
"""

from collections import defaultdict
from datetime import UTC, datetime
from math import isfinite

MAX_MEDICAO = 5
MAX_IDADE = 15
MAX_JANELA = 35 * 60
MAX_POR_ATIVO = 15_000
MAX_TOTAL = 40_000


class Medicao:
    """Só contam avanços observados entre leituras do mesmo instrumento."""

    def __init__(self, pc, mono):
        self.inicio = pc
        self.mono = mono
        self.confirmados = {}
        self.diagnostico = {}
        self.falha = ""

    def conferir_pc(self, pc, mono):
        if pc < self.inicio or abs((pc - self.inicio) - (mono - self.mono)) > 0.25:
            self.falha = "O relógio local mudou durante a consulta."

    @staticmethod
    def projetar(atual):
        (ts, _, _), recebido = atual
        candidato = round((ts - recebido) / 1800) * 1800
        return candidato, ts - candidato

    def observar(self, simbolo, anterior, atual, fim=None):
        (ts0, _, _), antes = anterior
        (ts1, _, _), recebido = atual
        depois = recebido if fim is None else fim
        offset, estimado = self.projetar(atual)
        avancou = ts1 > ts0
        info = {
            "offset_candidato_s": offset if avancou else None,
            "residuo_ms": round(1000 * (estimado - recebido)) if avancou else None,
            "residuo_final_ms": round(1000 * (estimado - depois)) if avancou else None,
            "espera_ms": round(1000 * (depois - recebido)),
            "janela_ms": round(1000 * (depois - antes)),
        }
        self.diagnostico[simbolo] = info
        if ts1 < ts0 or not antes <= recebido <= depois:
            info["resultado"] = "retrocesso"
            self.falha = "Um dos relógios retrocedeu durante a leitura."
        elif not avancou:
            info["resultado"] = "sem_avanco"
        elif self.confirmados and offset not in self.confirmados.values():
            info["resultado"] = "fuso_divergente"
            self.falha = "Os instrumentos indicam offsets diferentes."
        elif not -12 * 3600 <= offset <= 14 * 3600 or depois - antes > MAX_MEDICAO + 0.5:
            info["resultado"] = "intervalo_invalido"
            self.falha = "Fuso ou duração da medição fora dos limites."
        elif estimado < antes - 0.25:
            # Tolerância de transporte na borda inferior, nunca no futuro.
            info["resultado"] = "atrasado"
            self.falha = "Um tick avançou com horário anterior à janela observada."
        elif estimado > depois:
            # Um símbolo pendente no fim da janela não confirma o relógio.
            # Só preservar outros se o fuso já foi observado e não conflita.
            info["resultado"] = "futuro"
            if not (
                depois - self.inicio >= MAX_MEDICAO - 0.01
                and offset in self.confirmados.values()
                and estimado - recebido < MAX_MEDICAO
            ):
                self.falha = "O horário de um tick continuou no futuro após a espera."
        else:
            info["resultado"] = "confirmado"
            self.confirmados[simbolo] = offset

    def resumo(self):
        n = len(self.confirmados)
        if self.falha:
            return {
                "estado": "divergente",
                "offset_s": None,
                "confirmacoes": n,
                "mensagem": self.falha,
            }
        if n < 2:
            return {
                "estado": "inconclusivo",
                "offset_s": None,
                "confirmacoes": n,
                "mensagem": "Faltam avanços de pelo menos dois instrumentos distintos.",
            }
        return {
            "estado": "confirmado",
            "offset_s": next(iter(self.confirmados.values())),
            "confirmacoes": n,
            "mensagem": "Desvio confirmado nesta consulta por avanços de ticks em símbolos distintos.",
        }


def inicializar(d):
    d.update(
        tick_utc_s=None,
        m1_utc=[],
        m5_utc=[],
        m15_utc=[],
        h1_utc=[],
        atividade_horaria=None,
        diagnostico_ticks=None,
        apto=False,
        motivo="",
        ticks=[],
        completo=False,
        desde_s=None,
        ancora=None,
        motivo_ticks="Histórico de ticks não solicitado.",
    )


def validar(d, medicao, agora):
    """Normaliza por subtração integral. Nunca troca o horário da fonte pelo do PC."""
    relogio = medicao.resumo()
    offset = relogio["offset_s"]
    if offset is None:
        inicializar(d)
        d["motivo"] = relogio["mensagem"]
        d["motivo_ticks"] = d["motivo"]
        return
    ts = d["tick_utc_s"] = d["tick_s"] - offset
    for m in (1, 5):
        d[f"m{m}_utc"] = [[t - offset, *dados] for t, *dados in d[f"velas{m}"]]
    motivo = ""
    if not 0 <= agora - ts <= MAX_IDADE:
        motivo = "Tick futuro ou com mais de 15 segundos em UTC."
    elif d["simbolo"] not in medicao.confirmados:
        motivo = "O relógio deste instrumento não avançou na consulta."
    elif any(d[f"m{m}_utc"][-1][0] + 60 * m != int(agora // (60 * m)) * 60 * m for m in (1, 5)):
        motivo = "Última vela fechada indisponível no intervalo atual."
    elif any(
        b[0] - a[0] != 60 * m for m in (1, 5) for a, b in zip(d[f"m{m}_utc"], d[f"m{m}_utc"][1:])
    ):
        motivo = "Histórico com lacuna entre velas."
    d["motivo"] = motivo
    d["apto"] = not motivo
    if motivo:
        d.update(ticks=[], completo=False, ancora=None, motivo_ticks=motivo, diagnostico_ticks=None)


def _milissegundos(ts):
    if type(ts) not in (int, float) or not isfinite(ts) or ts <= 0:
        raise ValueError
    ms = round(ts * 1000)
    if ms / 1000 != ts:
        raise ValueError
    return ms


class _Cobertura(ValueError):
    """Somente mensagens públicas e fixas, nunca o conteúdo de erros da corretora."""


def _ofertas(api, s, a, b, bruto, inicio, fim, offset):
    # A contagem do gráfico não prova a presença das ofertas que só mudam
    # a venda. Conferir a sequência completa também no canal de cotações.
    info = api.copy_ticks_range(s, a, b, api.COPY_TICKS_INFO)
    if info is None or len(info) > MAX_POR_ATIVO:
        raise _Cobertura("Canal de ofertas indisponível ou acima do limite.")

    def eventos(dados):
        for x in dados:
            ms_bruto = int(x["time_msc"])
            ms = ms_bruto - offset * 1000
            flags = int(x["flags"])
            if ms_bruto != x["time_msc"] or ms_bruto // 1000 != x["time"] or flags != x["flags"]:
                raise _Cobertura("Metadados de ofertas inconsistentes.")
            lados = flags & (api.TICK_FLAG_BID | api.TICK_FLAG_ASK)
            if inicio <= ms <= fim and lados:
                yield ms, lados, float(x["bid"]), float(x["ask"])

    if list(eventos(bruto)) != list(eventos(info)):
        raise _Cobertura("Ofertas divergentes entre os canais ALL e INFO.")


def _grafico(api, d):
    i = api.symbol_info(d["simbolo"])
    if not i or i.name != d["simbolo"] or i.custom or not i.visible or not i.select:
        raise _Cobertura("Metadados do gráfico indisponíveis.")
    if i.chart_mode == api.SYMBOL_CHART_MODE_BID:
        return "bid", api.TICK_FLAG_BID
    if i.chart_mode == api.SYMBOL_CHART_MODE_LAST:
        return (
            "last",
            api.TICK_FLAG_LAST | api.TICK_FLAG_VOLUME | api.TICK_FLAG_BUY | api.TICK_FLAG_SELL,
        )
    raise _Cobertura("Tipo de preço do gráfico desconhecido.")


def _conferir_m1(api, d, minutos, por_minuto, offset):
    velas = {v[0]: v[1:] for v in d["m1_utc"]}
    if minutos and minutos[0] < d["m1_utc"][0][0]:
        anteriores = api.copy_rates_from_pos(d["simbolo"], api.TIMEFRAME_M1, 1, 36)
        if anteriores is None or len(anteriores) > 36:
            raise _Cobertura("Série M1 insuficiente para a janela solicitada.")
        for v in anteriores:
            t = int(v["time"]) - offset
            dados = [float(v[k]) for k in ("open", "high", "low", "close")] + [
                int(v["tick_volume"])
            ]
            if velas.setdefault(t, dados) != dados:
                raise _Cobertura("As duas leituras M1 divergem.")
    for t in minutos:
        valores = por_minuto.get(t)
        if not valores or t not in velas:
            raise _Cobertura("Minuto completo sem ticks ou vela correspondente.")
        o, h, l, c, n = velas[t]
        if len(valores) != n:
            raise _Cobertura("Contagem de ticks do gráfico divergente da vela M1.")
        # Valores de uma mesma fonte em precisão nativa, sem tolerância
        # adaptativa ou troca de predicado para fazer a contagem coincidir.
        if (valores[0], max(valores), min(valores), valores[-1]) != (o, h, l, c):
            raise _Cobertura("OHLC reconstruído a partir dos ticks diverge da vela M1.")


def _janela(api, d, inicio, fim, offset, limite):
    # A interface recebe limites em segundos. Obtém os segundos de borda
    # inteiros e só então recorta pelos milissegundos da fonte.
    a = datetime.fromtimestamp(inicio // 1000 + offset, UTC)
    b = datetime.fromtimestamp(fim // 1000 + offset + 1, UTC)
    campo, mascara = _grafico(api, d)
    bruto = api.copy_ticks_range(d["simbolo"], a, b, api.COPY_TICKS_ALL)
    if bruto is None or not 2 <= len(bruto) <= min(MAX_POR_ATIVO, limite):
        raise _Cobertura("Fluxo de ticks insuficiente ou acima do limite.")
    ticks = []
    ancora = None
    anterior = 0
    por_minuto = defaultdict(list)
    for linha in bruto:
        bruto_ms = int(linha["time_msc"])
        if bruto_ms // 1000 != linha["time"] or bruto_ms != linha["time_msc"]:
            raise _Cobertura("Segundos e milissegundos divergentes no histórico.")
        ms = bruto_ms - offset * 1000
        if ms < anterior:
            raise _Cobertura("Histórico de ticks fora de ordem.")
        anterior = ms
        if not inicio <= ms <= fim:
            continue
        bid, ask = float(linha["bid"]), float(linha["ask"])
        if not isfinite(ask) or not 0 < bid < ask:
            raise _Cobertura("Oferta inválida no percurso.")
        tick = [ms / 1000, bid, ask]
        if ms == inicio:
            if ancora is not None:
                raise _Cobertura("Mais de um tick na marca da posição.")
            ancora = tick
            continue
        if not ancora or ms - (round(ticks[-1][0] * 1000) if ticks else inicio) > 60_000:
            raise _Cobertura("Marca inicial ausente ou intervalo sem ticks superior a 60 s.")
        flags = int(linha["flags"])
        previo = ticks[-1] if ticks else ancora
        if (
            flags <= 0
            or flags != linha["flags"]
            or (bid != previo[1] and not flags & api.TICK_FLAG_BID)
            or (ask != previo[2] and not flags & api.TICK_FLAG_ASK)
        ):
            raise _Cobertura("Alteração de preço sem marcação correspondente no tick.")
        if flags & mascara:
            preco = float(linha[campo])
            if not isfinite(preco) or preco <= 0:
                raise _Cobertura("Preço inválido no fluxo do gráfico.")
            por_minuto[ms // 60000 * 60].append(preco)
        # Para stops e alvos, conservar inclusive alterações isoladas do Ask.
        ticks.append(tick)
    if not ticks or ticks[-1] != [d["tick_utc_s"], d["bid"], d["ask"]]:
        raise _Cobertura("Última cotação ausente ou divergente do histórico.")
    minutos = range((inicio // 60000 + 1) * 60, (fim // 60000) * 60, 60)
    _conferir_m1(api, d, minutos, por_minuto, offset)
    _ofertas(api, d["simbolo"], a, b, bruto, inicio, fim, offset)
    if _grafico(api, d) != (campo, mascara):
        raise _Cobertura("Tipo de gráfico alterado durante a conferência.")
    d["diagnostico_ticks"] = {
        "preco_grafico": campo,
        "minutos_conferidos": len(minutos),
        "ticks_grafico": sum(len(por_minuto[t]) for t in minutos),
        "ticks_percurso": len(ticks),
        "ofertas_conferidas": True,
    }
    return ancora, ticks


def historico(api, d, desde, offset, agora, limite):
    d["motivo_ticks"] = "Histórico de ticks incompleto ou inconsistente."
    if not d["apto"]:
        d["motivo_ticks"] = d["motivo"]
        return
    try:
        inicio = _milissegundos(desde)
        fim = _milissegundos(d["tick_utc_s"])
        if not 0 < fim - inicio <= MAX_JANELA * 1000 or not 0 <= agora - desde <= MAX_JANELA:
            d["motivo_ticks"] = (
                "A marca anterior deve estar nos últimos 35 minutos e preceder o tick atual."
            )
            return
        if limite <= 0:
            d["motivo_ticks"] = "Limite da consulta de ticks atingido."
            return
        d["desde_s"] = desde
        ancora, ticks = _janela(api, d, inicio, fim, offset, limite)
        d.update(ticks=ticks, completo=True, ancora=ancora, motivo_ticks="")
    except _Cobertura as falha:
        d["motivo_ticks"] = str(falha)
    except (
        ValueError,
        TypeError,
        ArithmeticError,
        LookupError,
        AttributeError,
        OSError,
        RuntimeError,
    ):
        # Não propagar texto de exceção do terminal, nem devolver dados parciais.
        return
