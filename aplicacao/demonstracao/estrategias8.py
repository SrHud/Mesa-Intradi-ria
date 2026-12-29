"""Estratégias de pesquisa da demonstração. Sem entrada e saída de dados externas.

Uma hipótese requer um fato do próprio mandato. O plano usa o lado executável,
um pivô medido e o primeiro obstáculo. A relação mínima só entra na avaliação
posterior. Nunca se escolhe o alvo ou se encurta o stop para obter 2R.
"""

from math import ceil, floor, sqrt
from statistics import fmean, median

import estrategia6
import motor as m
import quantitativo as q
import radar

_RIVAIS = {
    "scout": "O pico de atualizações pode vir da abertura do spread, sem continuidade do preço.",
    "macro": "Um fator da moeda oposta pode explicar a aparente convergência entre pares.",
    "noticias": "O movimento pode ter começado antes da publicação ou refletir outra informação.",
    "tecnico": "Uma ruptura sem sustentação pode devolver o preço à faixa anterior.",
    "sentimento": "A concentração de fechamentos perto do extremo também ocorre no fim do impulso.",
    "risco": "Um aumento do spread pode consumir a margem entre o pivô e a saída.",
}


def _tendencia(linhas, passo, t):
    # Uma série maior é contextual. Uma lacuna ou vela aberta nunca confirma direção.
    mapa = q.velas_fechadas(linhas, passo, t)
    if not isinstance(linhas, list) or len(linhas) != len(mapa):
        return "Sem dados"
    fim = int(t // passo) * passo
    ultimas = [mapa.get(fim - k * passo) for k in range(6, 0, -1)]
    if not all(ultimas):
        return "Sem dados"
    delta = ultimas[-1][3] - ultimas[0][3]
    oscilacao = median(v[1] - v[2] for v in ultimas)
    if not m.numero(oscilacao):
        return "Sem dados"
    return "Lateral" if abs(delta) <= oscilacao else "Alta" if delta > 0 else "Baixa"


def _atividade(d, v1):
    h = d.get("atividade_horaria")
    if isinstance(h, dict) and type(h.get("amostras")) is int and h["amostras"] >= 5:
        mediana = h.get("mediana_ticks")
        volume = sum(v[5] for v in v1[-5:])
        if m.numero(mediana) and h.get("atual_ticks") == volume:
            return volume / mediana, f"Mesmo horário em {h['amostras']} sessões"
    return fmean(v[5] for v in v1[-5:]) / median(
        v[5] for v in v1[-15:-5]
    ), "Mediana das dez M1 anteriores"


def _estrutura(v5, regime, sentido, atr):
    """Rompimentos, retestes e retornos são confirmados em velas distintas."""
    anterior = v5[-2]
    ultimo = v5[-1]
    base = v5[-12:-2]
    teto = max(v[2] for v in base)
    piso = min(v[3] for v in base)
    meio = median(v[4] for v in base)
    extremo = max(v[2] for v in v5[-11:-1]) if sentido > 0 else min(v[3] for v in v5[-11:-1])
    bruta = teto if sentido > 0 else piso
    oposta = piso if sentido > 0 else teto
    toque = ultimo[3] if sentido > 0 else ultimo[2]
    teste = anterior[3] if sentido > 0 else anterior[2]
    tendencia = regime == ("Tendência de alta" if sentido > 0 else "Tendência de baixa")
    lateral = regime == "Lateral"
    formas = {}
    if sentido * (anterior[4] - bruta) > 0 and sentido * (toque - bruta) <= 0 < sentido * (
        ultimo[4] - bruta
    ):
        formas["Reteste"] = bruta
    if sentido * (ultimo[4] - extremo) > 0:
        formas["Rompimento"] = extremo
    if (
        lateral
        and sentido * (teste - oposta) < 0
        and piso < anterior[4] < teto
        and piso < ultimo[4] < teto
        and sentido * (ultimo[4] - anterior[4]) > 0
        and (anterior[2] <= teto if sentido > 0 else anterior[3] >= piso)
    ):
        formas["Falso rompimento"] = oposta
    if (
        lateral
        and sentido * (meio - anterior[4]) >= atr
        and sentido * (meio - ultimo[4]) > 0
        and sentido * (ultimo[4] - anterior[4]) > 0
    ):
        formas["Reversão à mediana"] = anterior[4]
    if (
        tendencia
        and sentido * (teste - meio) <= 0
        and sentido * (ultimo[4] - (anterior[2] if sentido > 0 else anterior[3])) > 0
    ):
        formas["Retomada após recuo"] = meio
    if tendencia and all(sentido * (v5[k][4] - v5[k - 1][4]) > 0 for k in (-2, -1)):
        formas["Continuação"] = anterior[4]
    return formas, meio


def medidas(d, v1, v5, agora, cfg):
    """Reter apenas métricas e níveis no retrato público. Nenhuma barra futura."""
    a, b, t = d["ask"], d["bid"], d["tick_utc_s"]
    resumo = radar._resumo(v5, 300)
    atr = resumo["atr_14"]
    if not m.numero(atr):
        raise ValueError("Oscilação de referência M5 insuficiente.")
    regime = {"Alta": "Tendência de alta", "Baixa": "Tendência de baixa"}.get(
        resumo["tendencia"], "Lateral"
    )
    ponto = 10 ** -d["digitos"]
    atr_rel = (v5[-1][4] - v5[-4][4]) / atr
    d3 = v1[-1][4] - v1[-4][4]
    # Direção de curto prazo. Um retorno à faixa pode divergir do movimento de 15 minutos.
    sinal = 0 if abs(d3) < ponto * 0.99 else 1 if d3 > 0 else -1
    lado = "compra" if sinal > 0 else "venda" if sinal < 0 else ""
    padroes, centro = _estrutura(v5, regime, sinal, atr) if sinal else ({}, None)
    atividade, base = _atividade(d, v1)
    pressao = sum((2 * v[4] - v[2] - v[3]) / max(v[2] - v[3], ponto) * v[5] for v in v1[-5:]) / sum(
        v[5] for v in v1[-5:]
    )
    entrada, saida = (a, b) if sinal > 0 else (b, a)
    desvio = sinal * (saida - v1[-1][4]) / atr
    motivos = []
    if not sinal:
        motivos.append("A cotação ainda não confirmou direção em três minutos.")
    if not -0.15 <= desvio <= 0.50:
        motivos.append("A oferta já se afastou do fechamento M1.")
    if a - b > atr * 0.30:
        motivos.append("Spread acima de 30% do ATR M5.")
    maior = dict(m15=_tendencia(d.get("m15_utc"), 900, t), h1=_tendencia(d.get("h1_utc"), 3600, t))
    return dict(
        simbolo=d["simbolo"],
        classe=d["classe"],
        estado="Em observação",
        motivo=" ".join(motivos) or "Nenhum gatilho medido.",
        impedimentos=motivos,
        lado=lado,
        sentido=sinal,
        bid=b,
        ask=a,
        entrada=entrada if lado else None,
        tick_utc_s=t,
        idade_s=round(agora - t, 3),
        fim_m1_s=v1[-1][0] + 60,
        fim_m5_s=v5[-1][0] + 300,
        regime=regime,
        atr=atr,
        padroes=list(padroes),
        niveis=padroes,
        mediana=centro,
        impulso_atr=atr_rel,
        atividade=atividade,
        atividade_base=base,
        pressao=pressao,
        confirmacoes=sum(sinal * (v[4] - v[1]) > 0 for v in v1[-5:]),
        spread_bps=10000 * (a - b) / entrada,
        potencial=_potencial(d, atr, cfg, lado),
        contexto_temporal=maior,
        variacao_15m_pct=100 * (v5[-1][4] / v5[-4][4] - 1),
    )


def _mandato(autor, x):
    """A mesma estrutura pode sustentar hipóteses de naturezas diferentes."""
    s = x["sentido"]
    impulso = s * x["impulso_atr"]
    pressao = s * x["pressao"]
    padroes = x["padroes"]
    rev = any(p in padroes for p in ("Falso rompimento", "Reversão à mediana"))
    if autor == "scout":
        sinal = x["atividade"] >= 1.1 and 0.35 <= impulso <= 2.75
        return (
            "Aceleração",
            sinal,
            f"Atividade de ticks {x['atividade']:.2f}×, exigida 1,10×, impulso {impulso:.2f} ATR na direção.",
            x["atividade"],
        )
    if autor == "macro":
        pares = x["pares"]
        sinal = bool(pares) and x["macro"][0] == "aprovar" and impulso >= 0.35
        return (
            "Convergência cambial",
            sinal,
            (
                "Pares alinhados no mesmo M5 · " + ", ".join(pares)
                if pares
                else "Falta um segundo par no mesmo intervalo."
            )
            + " "
            + x["macro"][1],
            len(pares),
        )
    if autor == "noticias":
        z = x["reacao"]
        direto = x["categoria"] == "direta" and x["noticias"][0] == "aprovar"
        return (
            "Reação a evento",
            direto and 0.50 <= z <= 2.5,
            (
                f"Reação de {z:.2f} ATR após publicação direta. Associação temporal sem atribuir causa."
                if direto
                else "Sem publicação direta confirmada com horário verificável."
            ),
            z,
        )
    if autor == "tecnico":
        nome = next(iter(padroes), "Estrutura M5")
        return (
            nome,
            bool(padroes),
            (
                f"{nome} no nível {x['niveis'][nome]:.8g} em vela fechada."
                if padroes
                else "Sem estrutura M5 confirmada."
            ),
            1 + len(padroes) * 0.25,
        )
    if autor == "sentimento":
        sinal = pressao >= 0.35 and x["confirmacoes"] >= 3
        return (
            "Pressão de fechamento",
            sinal,
            (
                f"{x['confirmacoes']}/5 fechamentos M1 e pressão {x['pressao']:+.2f} ponderada por ticks. "
                "Não mede agressão. " + x["social_resumo"]
            ),
            pressao,
        )
    if autor == "risco":
        sinal = bool(padroes) and x["ask"] - x["bid"] <= 0.2 * x["atr"] and (rev or impulso > 0)
        return (
            "Assimetria no pivô",
            sinal,
            (
                f"Spread de {x['spread_bps']:.2f} pb. Exige estrutura, spread até 20% do ATR e margem líquida."
            ),
            1,
        )
    raise ValueError("Mandato desconhecido.")


def _alcance(v5, atr, cfg):
    """Usar amplitude de intervalos completos, sem sobreposição ou extrapolação."""
    janela = max(1, int(min(30, cfg["janela_min"]) // 5))
    faixas = []
    for i in range(len(v5), janela - 1, -janela):
        bloco = v5[i - janela : i]
        faixas.append(max(v[2] for v in bloco) - min(v[3] for v in bloco))
    limite = atr * cfg["alcance_atr"]
    # Em amostra curta, a referência de volatilidade reduz a amplitude extrapolada.
    teto = atr * sqrt(janela)
    if len(faixas) >= 3:
        teto = min(median(faixas), teto * 1.25)
    return min(limite, teto, max(v[2] for v in v5[-11:-1]) - min(v[3] for v in v5[-11:-1])), len(
        faixas
    )


def _potencial(d, atr, cfg, lado):
    """Limite otimista antes de considerar pivôs, arredondamento e barreiras.

    Com spread já embutido na entrada, g >= RR*d + (1+RR)*c. Os termos
    representam ganho bruto, distância mínima ao stop e custo adicional.
    Superar este limite não basta para formar uma hipótese.
    """
    alcance, _ = _alcance(d["m5_utc"], atr, cfg)
    spread = d["ask"] - d["bid"]
    ruido = max(spread, 10 ** -d["digitos"] * 0.99, atr * cfg.get("ruido_atr6", 0.25))
    rr = max(2, cfg["rr_min"])

    def medir(preco):
        pb = 10000 / preco
        extra = _custos(d, cfg, spread * pb)
        minimo = rr * (spread + ruido) * pb + (1 + rr) * extra
        folga = alcance * pb - minimo
        return dict(
            atr_bps=atr * pb,
            alcance_bps=alcance * pb,
            custo_total_bps=spread * pb + extra,
            necessario_bps=minimo,
            folga_bps=folga,
            viavel=folga >= 0,
        )

    if lado:
        return medir(d["ask"] if lado == "compra" else d["bid"])
    return max((medir(d["ask"]), medir(d["bid"])), key=lambda x: x["folga_bps"])


def _viabilidade(x, stop, alvo, extra, cfg, amostras):
    ent = x["entrada"]
    spread = x["spread_bps"]
    rr_min = max(2, cfg["rr_min"])
    ganho = x["sentido"] * (alvo - ent) * 10000 / ent
    distancia = abs(ent - stop) * 10000 / ent
    maximo = spread + (ganho - distancia * rr_min) / (rr_min + 1)
    total = spread + extra
    cenarios = []
    for rotulo, adicional in (
        ("Apenas spread", 0),
        ("Custo considerado", extra),
        ("Custo em estresse", max(extra * 1.5, extra + spread)),
    ):
        rr = (ganho - adicional) / (distancia + adicional)
        cenarios.append(dict(nome=rotulo, custo_bps=spread + adicional, rr=rr))
    alvo_min = ent * (1 + x["sentido"] * (rr_min * distancia + (rr_min + 1) * extra) / 10000)
    return dict(
        rr_min=rr_min,
        rr=cenarios[1]["rr"],
        teto_custo_bps=maximo,
        custo_total_bps=total,
        folga_bps=maximo - total,
        alvo_minimo=alvo_min,
        atr_bps=10000 * x["atr"] / ent,
        alcance_atr=abs(alvo - ent) / x["atr"],
        amostras=amostras,
        cenarios=cenarios,
    )


def _protecao(autor, nome, x, d):
    """Pivô observado por escala. Na venda convertemos barras bid para saída ask."""
    velas = d["m1_utc"]
    s = x["sentido"]
    coluna = 3 if s > 0 else 2
    extremo = min if s > 0 else max
    n = 2 if autor in ("scout", "sentimento") else 3
    nivel = extremo(v[coluna] for v in velas[-n:])
    if nome in ("Rompimento", "Reteste", "Falso rompimento"):
        nivel = extremo(nivel, x["niveis"][nome])
    if nome == "Falso rompimento":
        nivel = extremo(nivel, d["m5_utc"][-2][coluna])
    return nivel if s > 0 else nivel + x["ask"] - x["bid"]


def _precos(autor, nome, x, d, cfg):
    s = x["sentido"]
    entrada = x["entrada"]
    atr = x["atr"]
    n = d["digitos"]
    ponto = 10**-n
    spread = x["ask"] - x["bid"]
    pivo = _protecao(autor, nome, x, d)
    oscilacao_m1 = median(v[2] - v[3] for v in d["m1_utc"][-10:])
    # Cotações largas exigem pelo menos meio spread além do pivô.
    margem = max(ponto, spread / 2, atr * 0.05, oscilacao_m1 * 0.2)

    def arredondar(z):
        return round((floor if s > 0 else ceil)(round(z / ponto, 7)) * ponto, n)

    stop = arredondar(pivo - s * margem)
    alcance, amostras = _alcance(d["m5_utc"], atr, cfg)
    barreiras = [s * ((v[2] if s > 0 else v[3] + spread) - entrada) for v in d["m5_utc"][:-1]]
    if nome in ("Reversão à mediana", "Falso rompimento"):
        mediana = s * (x["mediana"] - entrada)
        if mediana <= ponto:
            return stop, entrada, pivo, amostras
        barreiras.append(mediana)
    proximas = [z - ponto for z in barreiras if z > ponto * 0.5]
    alvo = arredondar(entrada + s * min([alcance, *proximas]))
    return stop, alvo, pivo, amostras


def _confirmar(anterior, x, nome, autor, agora):
    """Nenhum novo nível é aceito após o parecer. O prazo original nunca aumenta."""
    if not isinstance(anterior, dict) or any(
        anterior.get(k) != v
        for k, v in (
            ("simbolo", x["simbolo"]),
            ("lado", x["lado"]),
            ("autor", autor),
            ("estrategia", nome),
        )
    ):
        return False
    if not all(
        m.numero(anterior.get(k)) for k in ("entrada", "stop", "alvo", "validade_s", "tick_utc_s")
    ):
        return False
    if (
        not anterior["tick_utc_s"]
        <= x["tick_utc_s"]
        <= agora
        < anterior["validade_s"]
        <= anterior["tick_utc_s"] + 1800
    ):
        return False
    maximo = min(anterior["entrada"] * 0.0015, abs(anterior["entrada"] - anterior["stop"]) * 0.10)
    return abs(anterior["entrada"] - x["entrada"]) <= maximo


def _custos(d, cfg, spread):
    dados = estrategia6.custo(dict(d, fonte=d.get("fonte") or "MT5 demo"), cfg)
    extras = sum(dados[k] for k in ("entrada_bps", "saida_bps", "deslizamento_bps"))
    return max(extras, dados["piso_bps"] - spread, 0)


def hipotese(autor, x, d, cfg, agora, anterior=None):
    """Uma hipótese por autor e ativo, incluindo motivos quando não há plano."""
    h = dict(
        autor=autor,
        simbolo=x["simbolo"],
        lado=x["lado"],
        regime=x.get("regime", "Indeterminado"),
        estrategia="",
        etapa="observacao",
        motivo=x["motivo"],
        gatilho="",
        invalida="",
        rival=_RIVAIS[autor],
        entrada=None,
        stop=None,
        alvo=None,
        rr=None,
        validade_s=None,
        viabilidade=None,
        evidencias=[],
        elegivel=False,
        pesquisavel=False,
        prioridade=0,
    )
    if x["estado"] == "Bloqueado":
        return h
    nome, ativo, gatilho, forca = _mandato(autor, x)
    h.update(
        estrategia=nome,
        gatilho=gatilho,
        motivo=gatilho,
        invalida="Perda da confirmação no próximo fechamento ou vencimento da janela.",
    )
    if x["impedimentos"]:
        h["motivo"] = " ".join(x["impedimentos"])
        return h
    # O estudo de continuação sem rompimento usa os mesmos custos e o mesmo
    # histórico do caso oficial. Sem sinal do autor, nenhum nível é inventado.
    if not ativo:
        return h
    h["etapa"] = "investigacao"
    s = x["sentido"]
    ent = x["entrada"]
    saida = x["bid"] if s > 0 else x["ask"]
    spread = x["ask"] - x["bid"]
    atr = x["atr"]
    stop, alvo, pivo, amostras = _precos(autor, nome, x, d, cfg)
    validade = x["tick_utc_s"] + 60 * min(30, cfg["janela_min"])
    if anterior is not None:
        if not _confirmar(anterior, x, nome, autor, agora):
            h["motivo"] = "O plano anterior perdeu identidade, preço ou prazo."
            return h
        stop, alvo = anterior["stop"], anterior["alvo"]
        validade = min(validade, anterior["validade_s"])
        if m.numero(anterior.get("pivo")):
            pivo = anterior["pivo"]
    margem = max(10 ** -d["digitos"] * 0.99, spread, atr * cfg.get("ruido_atr6", 0.25))
    if (
        not m.numero(stop)
        or not m.numero(alvo)
        or s * (alvo - ent) <= 0
        or s * (saida - pivo) <= 0
        or s * (saida - stop) < margem
        or validade <= agora
    ):
        h["motivo"] = (
            "O pivô não suporta o ruído, a saída já cruzou o nível ou o alvo está obstruído."
        )
        return h
    extra = _custos(d, cfg, x["spread_bps"])
    v = _viabilidade(x, stop, alvo, extra, cfg, amostras)
    risco = abs(ent - stop) / ent + extra / 10000
    estresse = 2 * abs(ent - stop) / ent + max(1.5 * extra / 10000, 2 * spread / ent)
    rr = v["rr"]
    nivel = f"{stop:.{d['digitos']}f}"
    h.update(
        entrada=ent,
        stop=stop,
        alvo=alvo,
        pivo=pivo,
        viabilidade=v,
        rr=rr,
        validade_s=validade,
        tick_utc_s=x["tick_utc_s"],
        classe=x["classe"],
        spread_bps=x["spread_bps"],
        custo_bps=extra,
        risco_unitario=risco,
        estresse_unitario=estresse,
        invalida=f"Saída {'bid' if s > 0 else 'ask'} em {nivel} ou além do stop, ou fim da janela.",
        refutacao=f"Pivô em {pivo:.{d['digitos']}f}. Oferta de saída em {saida:.{d['digitos']}f}.",
    )
    motivos = []
    if not x["padroes"]:
        motivos.append("Aguardar confirmação de estrutura M5.")
    if x["sentido"] * x["impulso_atr"] < 0.35 and not reversao(x):
        motivos.append("Aguardar concordância em três e quinze minutos.")
    if autor == "risco" and rr < v["rr_min"]:
        motivos.append("O mandato de risco não apresenta uma relação abaixo do mínimo.")
    if pressao_oposta(x):
        motivos.append("H1 e M15 confirmam direção oposta. Exigir novo fechamento.")
    if autor == "tecnico" and nome in x["niveis"] and s * (saida - x["niveis"][nome]) <= 0:
        motivos.append("A oferta perdeu o nível estrutural da tese técnica.")
    h["prioridade"] = max(0.01, forca) * max(0.1, min(rr, 4)) if autor != "risco" else rr / estresse
    # O voto de risco precisa continuar visível mesmo nas apresentações que não passam.
    h["elegivel"] = not motivos and rr > 0
    h["pesquisavel"] = rr >= 1 and not h["elegivel"]
    if rr < v["rr_min"]:
        motivos.append(
            f"Margem abaixo do mínimo. Faltam {abs(v['folga_bps']):.2f} pb no teto de custo."
        )
    h["motivo"] = " ".join(motivos) or gatilho
    return h


def reversao(x):
    return any(n in x["padroes"] for n in ("Falso rompimento", "Reversão à mediana"))


def pressao_oposta(x):
    contrario = "Baixa" if x["sentido"] > 0 else "Alta"
    return all(c == contrario for c in x["contexto_temporal"].values())
