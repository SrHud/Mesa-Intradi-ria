"""Amostra local e efêmera de um MT5 em modo demonstração.

Conserva as marcas brutas e mede o desvio desta sessão sem alterar
o servidor ou o Windows. A posição 0 do histórico (vela em formação) fica excluída.
"""

import json
import os
import re
import sys
from contextlib import suppress
from datetime import UTC, datetime
from hashlib import blake2b
from math import isfinite
from statistics import median
from time import monotonic, sleep, time

import mt5xp
from demonstracao import relogio_demo as relogio

_BR = ("PETR4", "BOVA11", "VALE3")
_FX = ("EURUSD", "GBPUSD", "USDJPY", "AUDCAD", "USDCAD", "USDCHF", "AUDUSD", "NZDUSD", "EURJPY")
_AMOSTRA = _BR + _FX
_N = 24
_RECUSA_ATIVO = (
    ValueError,
    TypeError,
    ArithmeticError,
    LookupError,
    AttributeError,
    OSError,
    RuntimeError,
)


class _Indisponivel(ValueError):
    """Diagnóstico local sem dados privados do terminal."""


class _Bloqueio(Exception):
    """Apenas mensagens públicas fixas, sem interpolar erros do terminal."""


def _conta(api):
    terminal = api.terminal_info()
    if not terminal or not terminal.connected:
        raise _Bloqueio("Conecte o MT5 a uma conta de demonstração.")
    conta = api.account_info()
    if not conta or conta.trade_mode != api.ACCOUNT_TRADE_MODE_DEMO:
        raise _Bloqueio("A leitura de demonstração exige uma conta demo. Conta real bloqueada.")
    if not conta.server or not conta.login:
        raise _Bloqueio("Não foi possível verificar a sessão de demonstração.")
    return conta.server, conta.login


def _confirmar(api, original):
    if _conta(api) != original:
        raise _Bloqueio("A conta foi alterada durante a consulta. Amostra descartada.")


def _positivo(x):
    v = float(x)
    if not isfinite(v) or v <= 0:
        raise ValueError
    return v


def _info(api, s):
    i = api.symbol_info(s)
    if not i or i.name != s:
        raise _Indisponivel("Símbolo indisponível no servidor demo.")
    if not i.visible or not i.select:
        raise _Indisponivel("Símbolo oculto na Observação do Mercado.")
    if i.custom or getattr(i, "formula", ""):
        raise _Indisponivel("Símbolo personalizado ou sintético.")
    if getattr(i, "subscription_delay", False):
        raise _Indisponivel("Assinatura com atraso.")
    if s in _BR:
        if i.currency_profit != "BRL" or i.trade_calc_mode != api.SYMBOL_CALC_MODE_EXCH_STOCKS:
            raise _Indisponivel("Instrumento incompatível com ações em BRL.")
    elif i.currency_base != s[:3] or i.currency_profit != s[3:]:
        raise _Indisponivel("Moedas da cotação não correspondem ao par.")
    digitos = int(i.digits)
    if not 0 <= digitos <= 10:
        raise ValueError
    return digitos, _positivo(i.point)


def _tick(api, s):
    t = api.symbol_info_tick(s)
    recebido = time()
    bid, ask = _positivo(t.bid), _positivo(t.ask)
    instante = _positivo(t.time_msc) / 1000
    if not bid < ask or int(instante) != t.time or round(instante * 1000) != t.time_msc:
        raise ValueError
    return (instante, bid, ask), recebido


def _velas(api, s, minutos, tick_s, quantidade=_N):
    tf = getattr(api, "TIMEFRAME_H1" if minutos == 60 else f"TIMEFRAME_M{minutos}")
    linhas = api.copy_rates_from_pos(s, tf, 1, quantidade)
    if (
        linhas is None
        or not 1 <= len(linhas) <= quantidade
        or (minutos in (1, 5) and len(linhas) < _N)
    ):
        raise _Indisponivel(f"Histórico de {minutos} min insuficiente.")
    saida = []
    passo = 60 * minutos
    anterior = 0
    for linha in linhas:
        ts = int(linha["time"])
        o, h, l, f = (_positivo(linha[k]) for k in ("open", "high", "low", "close"))
        volume = int(linha["tick_volume"])
        if (
            ts <= anterior
            or ts != linha["time"]
            or volume != linha["tick_volume"]
            or ts % passo
            or ts + passo > tick_s
            or not l <= min(o, f) <= max(o, f) <= h
            or volume <= 0
        ):
            raise _Indisponivel(f"Vela de {minutos} min inconsistente ou posterior ao tick.")
        saida.append([ts, o, h, l, f, volume])
        anterior = ts
    return saida


def _atividade(api, d):
    # Janela de cinco minutos na mesma hora do relógio do servidor.
    # Usamos apenas dias anteriores e exigimos todas as cinco velas reais.
    ultimas = d["velas1"][-5:]
    inicio = ultimas[0][0]
    if any(r[0] != inicio + 60 * k for k, r in enumerate(ultimas)):
        raise ValueError
    dias = {
        inicio - 86400 * k: {}
        for k in range(1, 15)
        if datetime.fromtimestamp(inicio - 86400 * k, UTC).weekday() < 5
    }
    bruto = api.copy_rates_range(
        d["simbolo"],
        api.TIMEFRAME_M1,
        datetime.fromtimestamp(min(dias), UTC),
        datetime.fromtimestamp(max(dias) + 240, UTC),
    )
    if bruto is None or len(bruto) > 14 * 1440:
        raise ValueError
    # A API oficial retorna um array estruturado; só converter as linhas do
    # intervalo de interesse. A versão simples serve para sequências Python.
    if getattr(bruto, "dtype", None) is not None:
        bruto = bruto[(bruto["time"] - inicio) % 86400 < 300]
    for x in bruto:
        t = int(x["time"])
        base = t - (t - inicio) % 86400
        if base not in dias or t - base >= 300:
            continue
        qtd = int(x["tick_volume"])
        if t != x["time"] or t % 60 or t in dias[base] or qtd != x["tick_volume"] or qtd <= 0:
            raise ValueError
        dias[base][t] = qtd
    historico = [sum(itens.values()) for itens in dias.values() if len(itens) == 5]
    referencia = median(historico) if len(historico) >= 5 else None
    atual = sum(v[5] for v in ultimas)
    return {
        "amostras": len(historico),
        "mediana_ticks": referencia,
        "atual_ticks": atual,
        "relativo": atual / referencia if referencia else None,
    }


def _contexto(api, d, offset, carteira=False):
    # Contexto opcional. A falta destes dados não apaga M1/M5 válidos.
    for m, chave in [(15, "m15_utc"), (60, "h1_utc")]:
        with suppress(*_RECUSA_ATIVO):
            velas = _velas(api, d["simbolo"], m, d["tick_s"])
            if velas and velas[-1][0] == int(d["tick_s"] // (60 * m) - 1) * 60 * m:
                # Não ligar sessões com preços sintéticos ou velas em aberto.
                d[chave] = [[t - offset, *valores] for t, *valores in velas]
    with suppress(*_RECUSA_ATIVO):
        d["atividade_horaria"] = _atividade(api, d)
    if carteira:
        # Série exclusiva da análise local. Exigir que o trecho comum não
        # tenha avançado nem sofrido revisões entre as duas consultas.
        d["base_m5_utc"] = []
        with suppress(*_RECUSA_ATIVO):
            modo, _ = relogio._grafico(api, d)
            longa = _velas(api, d["simbolo"], 5, d["tick_s"], quantidade=1800)
            if longa[-_N:] == d["velas5"] and relogio._grafico(api, d)[0] == modo:
                d["referencia_m5"] = modo
                d["base_m5_utc"] = [[t - offset, *dados] for t, *dados in longa]


def _conta_id(conta):
    chave = os.getenv("MESA_DEMO_CHAVE", "")
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", chave):
        return None
    identidade = json.dumps(conta, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return blake2b(
        identidade, digest_size=16, key=bytes.fromhex(chave), person=b"MesaV7.demo"
    ).hexdigest()


def _amostrar(api, desde, carteira=False):
    conta = _conta(api)
    conta_id = _conta_id(conta)
    medicao = relogio.Medicao(time(), monotonic())
    iniciais = {}
    motivos = {}
    for s in _AMOSTRA:
        try:
            metadados = _info(api, s)
            iniciais[s] = (metadados, _tick(api, s))
        except _Indisponivel as erro:
            motivos[s] = str(erro)
        except _RECUSA_ATIVO:
            motivos[s] = "Metadados ou cotação inicial indisponíveis."
    _confirmar(api, conta)
    ultimos = {s: inicial for s, (_, inicial) in iniciais.items()}
    for _ in range(4):
        restante = relogio.MAX_MEDICAO - (monotonic() - medicao.mono)
        if not ultimos or restante < 0.25:
            break
        sleep(min(1.2, restante))
        _confirmar(api, conta)
        leituras = {}
        limite = 0
        for s in list(ultimos):
            if s in medicao.confirmados:
                continue
            try:
                atual = _tick(api, s)
                leituras[s] = atual
                ts = atual[0][0]
                _, estimado = medicao.projetar(atual)
                if ts > ultimos[s][0][0] and 0 < estimado - atual[1] < relogio.MAX_MEDICAO:
                    limite = max(limite, estimado)
            except _RECUSA_ATIVO:
                ultimos.pop(s)
                motivos[s] = "Oferta ou horário do tick inválido."
        # Limitar pela janela monotônica, não por um limiar arbitrário de
        # frações de segundo. Nenhum instante é antecipado ou arredondado.
        espera = min(limite - time() + 0.002, relogio.MAX_MEDICAO - (monotonic() - medicao.mono))
        if espera > 0:
            sleep(espera)
        fim = time()
        # Conferir primeiro o que já chegou. No limite da janela, a ordem
        # da lista de símbolos não pode decidir se uma leitura ficou pendente.
        for s in sorted(leituras, key=lambda nome: medicao.projetar(leituras[nome])[1]):
            atual = leituras[s]
            medicao.observar(s, ultimos[s], atual, fim)
            ultimos[s] = atual
        medicao.conferir_pc(fim, monotonic())
        if medicao.falha or set(ultimos) <= medicao.confirmados.keys():
            break

    instrumentos = []
    for s, (final, recebido) in ultimos.items():
        metadados, (inicial, _) = iniciais[s]
        try:
            if _info(api, s) != metadados:
                raise _Indisponivel("Metadados do símbolo mudaram durante a consulta.")
            digitos, ponto = metadados
            instante, bid, ask = final
            if instante < inicial[0]:
                raise _Indisponivel("Relógio do símbolo retrocedeu.")
            desvio = instante - recebido
            d = {
                "simbolo": s,
                "classe": "acao_br" if s in _BR else "forex",
                "bid": bid,
                "ask": ask,
                "digitos": digitos,
                "spread_pontos": round(_positivo((ask - bid) / ponto), 4),
                "tick_s": instante,
                "desvio_s": round(desvio, 3),
                "relogio_ok": -15 <= desvio <= 3,
                "velas1": _velas(api, s, 1, instante),
                "velas5": _velas(api, s, 5, instante),
                "mudanca": final != inicial,
            }
            relogio.inicializar(d)
            instrumentos.append(d)
        except _Indisponivel as erro:
            motivos[s] = str(erro)
        except _RECUSA_ATIVO:
            motivos[s] = "Dados de preço ou histórico incompatíveis."
    _confirmar(api, conta)
    validos = {d["simbolo"] for d in instrumentos}
    for s in medicao.confirmados.keys() - validos:
        medicao.diagnostico[s]["resultado"] = "serie_indisponivel"
    medicao.confirmados = {s: v for s, v in medicao.confirmados.items() if s in validos}
    restante = relogio.MAX_TOTAL
    # A carteira envia as posições abertas antes dos estudos de pesquisa.
    prioridade = {s: i for i, s in enumerate(desde)}
    for d in sorted(instrumentos, key=lambda x: prioridade.get(x["simbolo"], len(prioridade))):
        agora = time()
        medicao.conferir_pc(agora, monotonic())
        relogio.validar(d, medicao, agora)
        if d["simbolo"] not in desde:
            continue
        if not conta_id:
            d["motivo_ticks"] = "Sem chave local para vincular a carteira."
            continue
        _confirmar(api, conta)
        relogio.historico(
            api, d, desde[d["simbolo"]], medicao.resumo()["offset_s"], agora, restante
        )
        restante -= len(d["ticks"])
    _confirmar(api, conta)
    for d in instrumentos:
        if d["apto"]:
            _contexto(api, d, medicao.resumo()["offset_s"], carteira)
    _confirmar(api, conta)
    fim = time()
    medicao.conferir_pc(fim, monotonic())
    for d in instrumentos:
        relogio.validar(d, medicao, fim)
        if not d["apto"]:
            d.pop("base_m5_utc", None)
            d.pop("referencia_m5", None)
    estado = medicao.resumo()
    estado["diagnostico"] = medicao.diagnostico
    return instrumentos, conta_id, estado, motivos


def consultar(api=None, desde=None, *, carteira=False):
    """A API injetada pertence ao chamador. Desde recebe {símbolo:epoch_utc_s}."""
    local = api is None
    conectado = False
    dados = []
    motivos = {}
    conta_id = None
    estado = relogio.Medicao(0, 0).resumo()
    try:
        if desde is None:
            desde = {}
        if not isinstance(desde, dict):
            raise _Bloqueio("Formato das marcas de carteira inválido.")
        if local:
            biblioteca = mt5xp._biblioteca()
            try:
                caminho = mt5xp._terminal()
            except mt5xp.Bloqueio:
                raise _Bloqueio("Abra um único MT5 já conectado à conta de demonstração.") from None
            api = biblioteca
            if not api.initialize(str(caminho), timeout=5000):
                raise _Bloqueio("O MT5 aberto não respondeu à solicitação de leitura.")
            conectado = True
        dados, conta_id, estado, motivos = _amostrar(api, desde, carteira)
        if not dados:
            mensagem = "Conta demo conectada. Nenhum ativo visível da amostra tem cotação e histórico completos."
        else:
            qtd = sum(d["apto"] for d in dados)
            mensagem = (
                f"Demonstração · {qtd} de {len(dados)} instrumentos aptos. " + estado["mensagem"]
            )
    except _Bloqueio as erro:
        mensagem = str(erro)
    except Exception:  # noqa: BLE001 — a fronteira do processo não propaga mensagens privadas.
        mensagem = "Falha ao verificar a conexão ou os dados do MT5 em demonstração."
    finally:
        if conectado:
            with suppress(Exception):
                api.shutdown()
    vistos = {d["simbolo"] for d in dados}
    return {
        "ok": bool(dados),
        "mensagem": mensagem,
        "consulta_utc": datetime.fromtimestamp(time(), UTC).isoformat(),
        "conta_id": conta_id,
        "relogio": estado,
        "b3": bool(vistos.intersection(_BR)),
        "instrumentos": dados,
        "ausentes": [s for s in _AMOSTRA if s not in vistos],
        "motivos_ausentes": motivos,
    }


def _entrada():
    if sys.argv[1:] == ["--carteira"]:
        texto = sys.stdin.read(4097)
        if len(texto) <= 4096:
            try:
                valor = json.loads(texto)
                if isinstance(valor, dict):
                    return valor
            except (ValueError, RecursionError):
                pass
        return False
    return {} if len(sys.argv) == 1 else False


if __name__ == "__main__":
    print(
        json.dumps(
            consultar(desde=_entrada(), carteira=sys.argv[1:] == ["--carteira"]),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
    )
