"""Contexto por praça e triagem explicável, sem tomar decisões de investimento.

Os pesos de pesquisa são hipóteses explícitas. Divergência, custos, amostra insuficiente
e janela curta não podem ser reinterpretados como ganho ou como evidência direcional.
"""

from bisect import bisect_right
from datetime import UTC, datetime
from math import isfinite, log2
from statistics import median

import cotacoes as c
import decisao5
import motor
import quantitativo as q
import sentimento

_MERCADOS = {
    "acao_br": "Bolsa brasileira",
    "acao_us": "Bolsa americana",
    "cripto": "Cripto",
    "forex": "Câmbio",
    "commodity": "Commodities",
}


def _numero(x):
    return type(x) in (int, float) and isfinite(x)


def _sincrono(d, agora):
    t = q.instante(d.get("instante"))
    b = q.instante(d.get("fim_5m"))
    return (
        t
        and b
        and 0 <= agora - t <= 90
        and b <= t
        and 0 <= agora - b < 300
        and _numero(d.get("variacao_15m_pct"))
        and not d.get("erro")
        and not d.get("divergencia")
        and d.get("sessao") in ("continua", "regular")
    )


def locais(mercado, agora):
    """Leitura de amplitude apenas das séries simultâneas, sem extrapolar para toda a bolsa."""
    saida = []
    for classe, titulo in _MERCADOS.items():
        amostra = [
            (s, d)
            for s, d in mercado.items()
            if s not in c.REFERENCIAS
            and (("commodity" if d.get("proxy") else d.get("classe")) == classe)
            and _sincrono(d, agora)
            and (d.get("valido") is not False or classe == "commodity")
        ]
        # Uma mesma commodity via ETF e série contínua não equivale a duas observações independentes.
        if classe == "commodity":
            grupos = {}
            for s, d in amostra:
                chave = {"CL=F": "petróleo", "GC=F": "ouro"}.get(s, d.get("proxy") or s)
                if chave not in grupos or d.get("proxy"):
                    grupos[chave] = (s, d)
            amostra = list(grupos.values())
        n = len(amostra)
        if classe == "cripto":
            sessao = "Contínua"
        elif classe == "forex":
            h = datetime.fromtimestamp(agora, UTC).hour
            sessao = f"{(h // 4) * 4:02d}–{(h // 4 + 1) * 4:02d} UTC"
        else:
            sessao = "Regular" if n else "Sem série atual"
            if n and all(
                0 < agora - (q.instante(d.get("inicio_sessao")) or 0) <= 3600 for s, d in amostra
            ):
                sessao = "Primeira hora"
            elif n and all(
                0 < (q.instante(d.get("fim_sessao")) or 0) - agora <= 3600 for s, d in amostra
            ):
                sessao = "Última hora"
        r = dict(
            classe=classe,
            mercado=titulo,
            n=n,
            sessao=sessao,
            regime="Indeterminado",
            hora=amostra[0][1]["fim_5m"] if n else None,
            detalhe="São necessárias pelo menos duas leituras atuais e simultâneas.",
        )
        if n >= 2:
            # FX expresso em força do USD. Cotações contra USD têm sinal invertido.
            valores = [
                d["variacao_15m_pct"]
                * (-1 if classe == "forex" and s in ("EURUSD=X", "GBPUSD=X") else 1)
                for s, d in amostra
            ]
            alta = sum(x > 0 for x in valores)
            baixa = sum(x < 0 for x in valores)
            quente = sum(d.get("regime") == "Volatilidade elevada" for _, d in amostra)
            meio = median(valores)
            if quente * 2 >= n:
                regime = "Volatilidade elevada"
            elif max(alta, baixa) / n >= 0.75 and abs(meio) >= 0.02:
                regime = (
                    ("Dólar em alta" if meio > 0 else "Dólar em baixa")
                    if classe == "forex"
                    else ("Alta disseminada" if meio > 0 else "Baixa disseminada")
                )
            elif abs(meio) < 0.02 and median(map(abs, valores)) < 0.05:
                regime = "Lateral"
            else:
                regime = "Transição"
            r.update(
                regime=regime,
                detalhe=f"15 min · {alta} em alta, {baixa} em baixa · mediana {meio:+.3f}%."
                + (
                    " Variações expressas na direção do USD."
                    if classe == "forex"
                    else " Recorte do radar."
                ),
            )
        saida.append(r)
    return saida


def viabilidade(d, cfg, agora, spread_bps=None):
    """Repete o estudo de piso de custos do diagnóstico, reduzindo o horizonte até o fechamento.

    A janela é reservada antes da leitura do desfecho. Cada desfecho é contado uma vez,
    ainda que o preço ultrapasse o piso nos dois sentidos. A faixa horária é de duas horas
    desde a abertura do provedor, ou desde 00h UTC onde não houver sessão formal.
    """
    taxa = max(cfg["piso_custo_bps"][d["classe"]], spread_bps or 0)
    piso = taxa * (1 + cfg["rr_min"]) / 10000
    prazo = max(0, int((motor.limite(d, agora, cfg) - agora).total_seconds() // 300))
    r = dict(
        n=0,
        alta=0,
        baixa=0,
        ambos=0,
        qualquer=0,
        frequencia_pct=None,
        piso_pct=round(100 * piso, 5),
        custo_bps=taxa,
        horizonte_min=prazo * 5,
        n_sessao=0,
        frequencia_sessao_pct=None,
        resumo="Amostra insuficiente para o piso de movimento.",
    )
    ts = q.instante(d.get("instante"))
    if not prazo or not ts or ts > agora.timestamp() or d.get("divergencia"):
        return r
    serie = q.velas_fechadas(d.get("historico_5m"), 300, ts)
    if len(serie) < 12 + prazo or ts - max(serie) >= 600:
        return r
    atual = max(serie) - 1500
    if any(t not in serie for t in range(atual, atual + 1800, 300)):
        return r
    base = q._assinatura([serie[t] for t in range(atual, atual + 1800, 300)])
    if not base:
        return r
    sessoes = dict(d.get("sessoes_5m", []))
    chaves = sorted(sessoes)

    def faixa(t):
        i = bisect_right(chaves, t) - 1
        if i >= 0 and t < sessoes[chaves[i]]:
            return (t - chaves[i]) // 7200
        return t % 86400 // 7200 if not chaves else None

    referencia = faixa(atual + 1500)
    horario = 0
    proxima = 0
    # Em tempos consecutivos basta validar os dois extremos pelo índice.
    tempos = sorted(serie)
    tamanho = 6 + prazo
    for i, t in enumerate(tempos):
        if t < proxima:
            continue
        fim = t + tamanho * 300
        if fim > atual or i + tamanho > len(tempos):
            break
        if tempos[i + tamanho - 1] != fim - 300:
            continue
        trecho = [serie[v] for v in tempos[i : i + 6]]
        if not q._semelhante(base, q._assinatura(trecho)):
            continue
        proxima = fim
        preco = trecho[-1][3]
        depois = [serie[v] for v in tempos[i + 6 : i + tamanho]]
        alta = max(b[1] for b in depois) / preco - 1 > piso
        baixa = 1 - min(b[2] for b in depois) / preco > piso
        r["n"] += 1
        r["alta"] += alta
        r["baixa"] += baixa
        r["ambos"] += alta and baixa
        r["qualquer"] += alta or baixa
        if referencia is not None and faixa(t + 1500) == referencia:
            r["n_sessao"] += 1
            horario += alta or baixa
    if r["n_sessao"]:
        r["frequencia_sessao_pct"] = round(100 * horario / r["n_sessao"], 2)
    if r["n"]:
        r["frequencia_pct"] = round(100 * r["qualquer"] / r["n"], 2)
        r["resumo"] = (
            f"{r['qualquer']} de {r['n']} janelas de {prazo * 5} min superaram {100 * piso:.3f}% para algum lado. "
            "Piso de custos sem distância de stop. Não mede chance de ganho."
            + (" Amostra pequena." if r["n"] < 30 else "")
        )
    return r


def _sinal(d):
    """Evidências de estrutura, sem atribuir intenções ou identidade a participantes."""
    serie = d.get("serie_5m") or []
    if len(serie) < 4:
        return "Indeterminado", "Faltam velas consecutivas."
    o, h, minima, c1, _ = serie[-1]
    volume = d.get("volume_horario")
    vol = volume if volume is not None else d.get("volume_relativo")
    alto = vol is not None and vol >= 1.6
    if d.get("rompimento_falso"):
        return (
            "Reversão",
            "O preço ultrapassou o intervalo anterior e fechou de volta. Verificar armadilha.",
        )
    if alto and h > minima and abs(o - c1) < 0.25 * (h - minima):
        return (
            "Absorção possível",
            "Volume elevado e corpo curto. Exige confirmação por negócios ou livro.",
        )
    if d.get("fase") in ("Possível exaustão", "Possível reversão"):
        return (
            "Reversão",
            "Impulso perdeu força ou mudou de direção. Conferir suporte e resistência.",
        )
    if d.get("fase") in ("Continuação", "Expansão"):
        return "Continuação", "Testar sustentação do impulso, espaço até o alvo e liquidez."
    if alto and c1 > o and c1 >= max(x[3] for x in serie[-4:]):
        return (
            "Força inicial",
            "Volume elevado e maior fechamento das últimas quatro velas. Verificar acumulação.",
        )
    return "Observação", "Sem confirmação de continuação ou reversão."


def _leitura(d, viab, spread, agora):
    familia, resumo = _sinal(d)
    # Reescala a anomalia quando o provedor não divulga volume para a classe.
    pontos = min(100, d.get("score", 0) * 100 / (70 if d["classe"] == "forex" else 100))
    parcelas = [(pontos, 55)]
    if d.get("volume_horario") is not None:
        parcelas.append((max(0, min(100, 40 + 35 * log2(max(0.05, d["volume_horario"])))), 15))
    if viab["n"] >= 30:
        parcelas.append((viab["frequencia_pct"], 20))
    if viab["n_sessao"] >= 15:
        parcelas.append((viab["frequencia_sessao_pct"], 10))
    total = sum(x * w for x, w in parcelas) / sum(w for _, w in parcelas)
    fluxo = "Indisponível"
    for m in (d.get("sentimento_extra") or {}).get("medidas", []):
        t = q.instante(m.get("instante"))
        if (
            m.get("tipo") == "agressao_spot"
            and not m.get("local")
            and m.get("simbolo") == d["simbolo"]
            and t
            and 0 <= agora.timestamp() - t <= 90
            and _numero(m.get("valor"))
        ):
            x = m["valor"]
            fluxo = f"{x:.1f}% de agressão compradora"
            if (x - 50) * (d.get("variacao_15m_pct") or 0) < 0 and abs(x - 50) >= 15:
                fluxo += " · divergência com 15 min"
    return dict(
        familia=familia,
        resumo=resumo,
        pontos=round(total, 1),
        fluxo=fluxo,
        qualidade="Compra e venda observadas"
        if spread is not None
        else "Preço indicativo sem spread",
        spread_bps=spread,
    )


def selecionar(dados, opcoes, cfg, agora):
    """Segunda triagem. Preserva rejeitados e posições prévias para comparação futura."""
    for d in dados.values():
        d["selecionado"] = False
        d.pop("plano5", None)
        if isinstance((d.get("sentimento_extra") or {}).get("medidas"), list):
            sentimento.classificar(d["sentimento_extra"], agora)
    elegiveis = []
    for pos, s in enumerate(dict.fromkeys(opcoes), 1):
        d = dados.get(s)
        if not d or not d.get("valido") or d.get("divergencia") or d.get("somente_referencia"):
            continue
        ts = q.instante(d.get("instante"))
        if (
            not motor.numero(d.get("preco"))
            or not ts
            or not 0 <= agora.timestamp() - ts <= cfg["idade_max_s"]
            or d["classe"] == "commodity"
        ):
            continue
        bid, ask = d.get("bid"), d.get("ask")
        spread = (
            round(20000 * (ask - bid) / (ask + bid), 5)
            if _numero(bid) and _numero(ask) and 0 < bid <= ask
            else None
        )
        local = cfg
        if cfg.get("custos6", {}).get("simbolos") or cfg.get("custos6", {}).get("pracas"):
            import estrategia6

            taxa = estrategia6.custo(d, cfg)["total_bps"]
            local = dict(cfg, piso_custo_bps={**cfg["piso_custo_bps"], d["classe"]: taxa})
        d["viabilidade"] = v = viabilidade(d, local, agora, spread)
        d["plano5"] = decisao5.plano(d, local, agora)
        d["leitura"] = _leitura(d, v, spread, agora)
        d["leitura"]["posicao_inicial"] = pos
        if d.get("tempos") or d.get("historico_5m"):
            elegiveis.append(s)
    elegiveis.sort(key=lambda s: -dados[s]["leitura"]["pontos"])
    # Primeiro as geometrias com espaço verificável e depois os casos de pesquisa.
    # A diversidade por classe permanece dentro de cada faixa.
    fila = []
    for estado in ("Investigar", "Observação"):
        faixa = [s for s in elegiveis if dados[s]["plano5"]["estado"] == estado]
        classes = {}
        for s in faixa:
            classes.setdefault(dados[s].get("proxy") or dados[s]["classe"], s)
        fila.extend(dict.fromkeys([*classes.values(), *faixa]))
    for i, s in enumerate(fila, 1):
        dados[s]["selecionado"] = i <= cfg["candidatos"]
        dados[s]["leitura"]["posicao_final"] = i
    return fila[: cfg["candidatos"]]
