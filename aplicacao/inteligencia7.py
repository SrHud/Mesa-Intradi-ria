"""Mesa V7. Hipóteses de pesquisa, relógios e medição dos dez mandatos.

A primeira leitura recebe referências numéricas sem ranking ou proposta de outro
agente. As hipóteses, mesmo confirmadas em nova leitura, não passam ao motor de
aprovação por esta via. Nenhuma função abre rede, banco ou sessão de IA.
"""

from collections import Counter
from itertools import combinations
from math import isfinite
from statistics import median

import decisao5
import estrategia6
import motor as m
import quantitativo as q

PADRAO = "Padrão observado"
SEM = "Sem confirmação"
FORA = "Fora do regime"
INCOMPLETO = "Dados insuficientes"
AGUARDA = "Aguardando"
ATINGIU = "Gatilho observado"
EXPIRADA = "Expirada"
INVALIDA = "Invalidada"
INDICADORES = ("preco", "fechamento_5m", "volume_relativo", "variacao_15m_pct", "forca_relativa")
DIRECOES = ("acima", "abaixo")
_DIRECIONAIS = ("alta", "baixa")
_REGIMES = ("Tendência de alta", "Tendência de baixa", "Lateral", "Transição")


def _numero(x):
    return type(x) in (float, int) and -1e14 < x < 1e14 and isfinite(x)


def _recente(d, corte, cfg):
    ts = m.hora(d.get("instante"))
    return bool(
        d.get("valido")
        and m.numero(d.get("preco"))
        and ts
        and not any(d.get(k) for k in ("erro", "divergencia", "somente_referencia"))
        and 0 <= (corte - ts).total_seconds() <= cfg["idade_max_s"]
    )


def _barras(d, corte):
    # A última vela fechada é a âncora, nunca a vela em formação.
    t = q.instante(d.get("fim_5m"))
    if not t or not 0 <= corte.timestamp() - t < 300:
        return []
    fechadas = decisao5._fechadas(d)
    ultimas = []
    for j in range(1, 22):
        vela = fechadas.get(t - 300 * j)
        if vela is None:
            break
        ultimas.append(vela)
    return ultimas[::-1]


def _abertura(d, corte):
    """Compara abertura regular e último fechamento documentado da sessão anterior."""
    if d.get("classe") not in ("acao_br", "acao_us"):
        return None
    inicio = q.instante(d.get("inicio_sessao"))
    if not inicio or not 300 <= corte.timestamp() - inicio <= 5400:
        return None
    diario = q.velas_fechadas(d.get("historico_5m"), 300, corte.timestamp())
    # Exigir os dois limites de sessão documentados, sem presumir o último candle
    # de um dia incompleto ou a data civil anterior como dia de pregão.
    if inicio in diario and m.numero(d.get("fechamento_anterior")):
        return diario[inicio][0], d["fechamento_anterior"]
    anterior = q.instante(d.get("fim_sessao_anterior"))
    if not anterior or anterior >= inicio or inicio - anterior > 7 * 86400:
        return None
    if inicio not in diario or anterior - 300 not in diario:
        return None
    return diario[inicio][0], diario[anterior - 300][3]


def _maximos(d, cfg):
    """Teto matemático por lado até a primeira barreira, no pior desvio permitido."""
    tetos = dict(compra=None, venda=None)
    bid, ask = d.get("bid"), d.get("ask")
    if not (m.numero(bid) and m.numero(ask) and bid <= ask and m.numero(d.get("atr_14"))):
        return tetos
    margem = max(ask - bid, cfg.get("ruido_atr6", 0.25) * d["atr_14"])
    for chave, sinal, preco, saida in (("compra", 1, ask, bid), ("venda", -1, bid, ask)):
        baixo, alto = decisao5._niveis(d, preco, sinal)
        stop, alvo = (baixo, alto) if sinal == 1 else (alto, baixo)
        if stop is None or alvo is None or sinal * (saida - stop) < margem:
            continue
        pior = decisao5._pior(preco, stop, sinal, cfg)
        if m.numero(pior):
            teto = decisao5._max_custo(pior, stop, alvo, sinal, cfg["rr_min"])
            if _numero(teto):
                tetos[chave] = round(teto, 4)
    return tetos


def _biblioteca(d, corte, barras):
    """Regras descritivas de triagem. Sinal, risco e evidência são verificações distintas."""
    regime = d.get("regime")
    alta, baixa = regime == _REGIMES[0], regime == _REGIMES[1]
    tend = alta or baixa
    lateral = regime in ("Lateral", "Transição")
    normal = regime in _REGIMES
    # Dez velas consecutivas de referência, uma de teste e uma para o fechamento.
    ok = len(barras) >= 12 and m.numero(d.get("atr_14"))
    refs = {}
    if ok:
        base = barras[-12:-2]
        teste, final = barras[-2:]
        maximo = max(x[1] for x in base)
        minimo = min(x[2] for x in base)
        preco = final[3]
        anterior = teste[3]
        atr = d["atr_14"]
        centro = median(x[3] for x in base)
        vol = d.get("volume_horario") if (d.get("amostra_horario") or 0) >= 5 else None
        if not m.numero(vol):
            vol = d.get("volume_relativo")
        if d.get("classe") == "forex" or not m.numero(vol) or not m.numero(final[4]):
            vol = None
        refs = dict(
            maxima_10=maximo,
            minima_10=minimo,
            mediana_10=centro,
            fechamento_teste=anterior,
            fechamento_5m=preco,
            volume_comparavel=vol,
        )
    vwap = d.get("vwap")
    if d.get("classe") == "forex":
        vwap = None
    abertura = _abertura(d, corte) if ok else None
    if abertura:
        refs.update(abertura=abertura[0], fechamento_anterior=abertura[1])
    resultados = []

    def registrar(nome, dados, permitida, detectar, criterio, rival):
        lado, nivel = "", None
        if not ok or not dados:
            estado = INCOMPLETO
        elif not permitida:
            estado = FORA
        else:
            positivo, negativo, lo, hi = detectar()
            # Um rompimento dos dois extremos na mesma vela é ambíguo.
            if bool(positivo) != bool(negativo):
                lado, nivel = ("compra", lo) if positivo else ("venda", hi)
            estado = PADRAO if lado else SEM
        resultados.append(
            dict(nome=nome, lado=lado, estado=estado, nivel=nivel, motivo=criterio, rival=rival)
        )

    registrar(
        "Rompimento",
        ok and vol is not None,
        normal,
        lambda: (
            not baixa and anterior <= maximo < preco and vol >= 1.5,
            not alta and anterior >= minimo > preco and vol >= 1.5,
            maximo,
            minimo,
        ),
        "Fechamento além da faixa de dez barras, com volume de pelo menos 1,5× a referência.",
        "Uma impressão isolada ou volume concentrado no leilão pode distorcer a ruptura.",
    )
    registrar(
        "Reteste",
        True,
        normal,
        lambda: (
            not baixa and anterior > maximo and final[2] <= maximo < preco,
            not alta and anterior < minimo and final[1] >= minimo > preco,
            maximo,
            minimo,
        ),
        "Ruptura no fechamento anterior, toque e sustentação do nível em outra vela.",
        "O retorno ao nível pode ser o começo da perda do suporte.",
    )
    registrar(
        "Pullback",
        True,
        tend,
        lambda: (
            alta and base[-1][3] > centro and teste[2] <= centro and preco > max(centro, teste[1]),
            baixa and base[-1][3] < centro and teste[1] >= centro and preco < min(centro, teste[2]),
            centro,
            centro,
        ),
        "Recuo à mediana dos fechamentos e retomada além da vela de teste na tendência.",
        "Uma reversão estrutural pode começar como um recuo curto.",
    )
    registrar(
        "Falso rompimento",
        True,
        lateral,
        lambda: (
            teste[1] <= maximo
            and teste[2] < minimo
            and minimo < anterior < maximo
            and anterior < preco <= maximo,
            teste[2] >= minimo
            and teste[1] > maximo
            and minimo < anterior < maximo
            and minimo <= preco < anterior,
            minimo,
            maximo,
        ),
        "Extremo perfurado, volta para a faixa e continuidade no fechamento seguinte.",
        "Uma pausa curta pode anteceder a continuação da ruptura inicial.",
    )
    registrar(
        "Retorno à VWAP",
        m.numero(vwap),
        lateral,
        lambda: (
            anterior <= vwap - atr and anterior < preco < vwap,
            anterior >= vwap + atr and anterior > preco > vwap,
            vwap,
            vwap,
        ),
        "Distância anterior de pelo menos um ATR e aproximação à VWAP da sessão.",
        "Uma nova informação pode deslocar o preço de equilíbrio da sessão.",
    )
    registrar(
        "Reversão à média",
        True,
        regime == "Lateral",
        lambda: (
            anterior <= centro - atr and anterior < preco < centro,
            anterior >= centro + atr and anterior > preco > centro,
            centro,
            centro,
        ),
        "Movimento de volta à mediana após afastamento de um ATR em faixa lateral.",
        "Uma tendência nova pode tornar a mediana anterior pouco representativa.",
    )
    registrar(
        "Gap de abertura",
        abertura is not None,
        normal,
        lambda: (
            not baixa and abertura[0] - abertura[1] >= atr and preco > abertura[0],
            not alta and abertura[1] - abertura[0] >= atr and preco < abertura[0],
            abertura[0],
            abertura[0],
        ),
        "Abertura ao menos um ATR distante do último fechamento e extensão nos primeiros 90 minutos.",
        "Proventos, ajustes ou leilão podem explicar o salto. Conferir comunicados do emissor.",
    )
    return resultados, refs


def _analisar(d, cfg, corte):
    valido = _recente(d, corte, cfg)
    barras = _barras(d, corte) if valido else []
    estrategias, fatos = _biblioteca(d, corte, barras)
    custo = estrategia6.custo(d, cfg) if d.get("classe") in cfg["piso_custo_bps"] else {}
    tetos = _maximos(d, cfg) if len(barras) >= 12 else dict(compra=None, venda=None)
    alertas = []
    if len(barras) < 12:
        alertas.append("São necessárias doze velas consecutivas já encerradas e preço válido.")
    elif not m.numero(d.get("atr_14")):
        alertas.append("Oscilação de referência indisponível.")
    if not custo.get("executavel"):
        alertas.append("Preço indicativo. Faltam ofertas válidas de compra e venda.")
    elif any(x is not None for x in tetos.values()) and not any(
        x is not None and x >= custo["total_bps"] for x in tetos.values()
    ):
        alertas.append("O custo estimado supera os tetos disponíveis na primeira barreira.")
    alertas.extend(d.get("agenda6") or [])
    return dict(
        classe=d.get("classe"),
        regime=d.get("regime") or "Indeterminado",
        custo_bps=custo.get("total_bps"),
        tetos_bps=tetos,
        estrategias=estrategias,
        referencias=fatos,
        alertas=alertas,
        barras=len(barras),
        fim_5m=d.get("fim_5m"),
        validade=m.iso(m.limite(d, corte, cfg)),
    )


def _memoria(ctx, papel, s):
    """Revalidar a versão e o corte antes de transmitir. Não enviar conclusões de outros."""
    dados = ctx.get("memoria7", {}).get(papel, {}).get(s, [])
    limite = int(ctx["inicio"].timestamp() * 1_000_000)
    saida = []
    for d in dados:
        if (
            not isinstance(d, dict)
            or d.get("versao") != ctx.get("versao")
            or not (type(d.get("disponivel_us")) is int and 0 < d["disponivel_us"] < limite)
            or d.get("agente", papel) != papel
            or d.get("simbolo", s) != s
        ):
            continue
        item = {
            k: d[k][:120]
            for k in ("fim", "motivo", "limite", "invalida", "reavaliar")
            if isinstance(d.get(k), str)
        }
        cal = d.get("calibracao") or {}
        if all(type(cal.get(k)) is int for k in ("medidas", "dias", "acertos")) and (
            cal["medidas"] >= 30 and cal["dias"] >= 5 and 0 <= cal["acertos"] <= cal["medidas"]
        ):
            item["calibracao"] = {k: cal[k] for k in ("medidas", "dias", "acertos")}
        if item:
            saida.append(item)
        if len(saida) == 2:
            break
    return saida


def contexto_inicial(ctx, papel, s):
    info = ctx.get("inteligencia7", {}).get("ativos", {}).get(s, {})
    if not info or papel not in m.PAPEIS:
        return {}
    # A interpretação do classificador permanece privada até a revisão.
    campos = dict(referencias_5m=info.get("referencias", {}), validade=info["validade"])
    if papel in ("tecnico", "risco"):
        campos["tetos_bps"] = info.get("tetos_bps", {})
    propria = _memoria(ctx, papel, s)
    if propria:
        campos["historico_particular"] = propria
    return campos


def preparar(selecionados, ctx, mercado=None):
    """Calcula referências dos finalistas e revisita condições no mercado inteiro."""
    universo = selecionados if mercado is None else mercado
    cfg = ctx["cfg"]
    corte = ctx["inicio"]
    ativos = {s: _analisar(d, cfg, corte) for s, d in selecionados.items()}
    info = dict(
        ativos=ativos,
        padroes=sum(x["estado"] == PADRAO for a in ativos.values() for x in a["estrategias"]),
        memorias=sum(len(_memoria(ctx, p, s)) for p in m.PAPEIS for s in ativos),
        observacoes=[],
        origens=[],
        pares=0,
        direcionais=0,
        coincidentes=0,
        concordancia_pct=None,
        alertas=[],
        mandatos=[],
    )
    for x in ctx.get("observacoes7", []):
        if x.get("estado") == AGUARDA and x.get("versao") == ctx.get("versao"):
            info["observacoes"].append(_rever(x, universo.get(x["simbolo"]), corte, cfg))
    ctx["inteligencia7"] = info
    return info


def _observavel(indicador, nivel, d):
    if indicador not in INDICADORES or not _numero(nivel):
        return False
    if indicador in ("preco", "fechamento_5m"):
        return m.numero(nivel)
    if indicador == "volume_relativo":
        return nivel >= 0 and d.get("classe") != "forex"
    return indicador != "variacao_15m_pct" or nivel > -100


def anexar_vigias(r, mercado):
    """Só incorpora uma regra por diagnóstico, nunca extrai uma regra de texto livre."""
    regras = r.pop("vigiar", [])
    if not isinstance(regras, list):
        return
    por_simbolo = Counter(
        x.get("simbolo")
        for x in regras
        if isinstance(x, dict) and isinstance(x.get("simbolo"), str)
    )
    index = {x["simbolo"]: x for x in r.get("diagnosticos", [])}
    for x in regras:
        if not isinstance(x, dict):
            continue
        s = x.get("simbolo")
        if (
            not isinstance(s, str)
            or por_simbolo[s] != 1
            or s not in index
            or s not in mercado
            or s == r.get("simbolo")
        ):
            continue
        if not (
            _observavel(x.get("indicador"), x.get("nivel"), mercado[s])
            and x.get("sentido") in DIRECOES
            and m.hora(x.get("ate_utc"))
        ):
            continue
        index[s]["vigia7"] = {k: x[k] for k in ("indicador", "sentido", "nivel", "ate_utc")}


def _rever(x, d, agora, cfg):
    def mudar(estado, motivo, **dados):
        return {**x, "estado": estado, "motivo": motivo, "checado_em": m.iso(agora), **dados}

    criado, ate = m.hora(x.get("criado_em")), m.hora(x.get("validade"))
    if not criado or not ate or criado > agora or x.get("autor") not in m.PAPEIS:
        return mudar(INVALIDA, "Relógio ou perfil incoerente.")
    if agora >= ate:
        return mudar(EXPIRADA, "Prazo encerrado sem confirmação registrada.")
    if not d:
        return mudar(AGUARDA, "Aguardar novo retrato do símbolo.")
    if not _recente(d, agora, cfg):
        return mudar(AGUARDA, "Cotação indisponível ou vencida.")
    if any(d.get(k) != x.get(k) for k in ("simbolo", "moeda", "classe", "fonte")):
        return mudar(INVALIDA, "Mudança de instrumento, moeda, mercado ou fonte.")
    indicador = x.get("indicador")
    nivel = x.get("nivel")
    if not _observavel(indicador, nivel, d) or x.get("sentido") not in DIRECOES:
        return mudar(INVALIDA, "Regra de medição incompatível.")
    marca = d.get("instante" if indicador == "preco" else "fim_5m")
    ts = m.hora(marca)
    if not ts or not criado < ts <= agora or ts > m.hora(d["instante"]):
        return mudar(AGUARDA, "Requer uma medição posterior ao registro.")
    valor = d.get(indicador)
    if indicador != "preco":
        barras = _barras(d, agora)
        if not barras:
            return mudar(AGUARDA, "Falta uma nova vela válida de cinco minutos.")
        if indicador == "fechamento_5m":
            valor = barras[-1][3]
    if not _numero(valor):
        return mudar(AGUARDA, "Indicador indisponível na nova rodada.")
    ok = valor > nivel if x["sentido"] == "acima" else valor < nivel
    return mudar(
        ATINGIU if ok else AGUARDA,
        "Dado observado. Uma operação ainda exige nova tese, provas e cinco votos."
        if ok
        else "A nova leitura ainda não atende à condição.",
        medido_em=marca,
        medido=valor,
    )


def _observacoes(reg, agora, info, leituras):
    antigas = info["observacoes"]
    for x in antigas:
        if x["estado"] == AGUARDA and m.hora(x["validade"]) <= agora:
            x.update(estado=EXPIRADA, motivo="Prazo encerrado durante a análise.")
    pendentes = {(x["simbolo"], x["autor"]) for x in antigas if x["estado"] == AGUARDA}
    novos = 0
    for autor, s, d in leituras:
        regra = d.get("vigia7")
        if not regra or (s, autor) in pendentes or s not in info["ativos"]:
            continue
        base = reg["mercado"].get(s, {})
        ate = m.hora(regra.get("ate_utc"))
        maximo = m.hora(info["ativos"][s]["validade"])
        if not ate or not maximo:
            continue
        ate = min(ate, maximo)
        estado, motivo = AGUARDA, "Reavaliar na próxima rodada manual, sem enviar ordens."
        if ate <= agora:
            estado, motivo = EXPIRADA, "O prazo venceu antes da entrega do parecer."
        elif (
            regra["indicador"] != "preco"
            and (int(agora.timestamp()) // 300 + 1) * 300 >= ate.timestamp()
        ):
            estado, motivo = INVALIDA, "Não resta fechamento de cinco minutos antes do prazo."
        antigas.append(
            dict(
                simbolo=s,
                autor=autor,
                indicador=regra["indicador"],
                sentido=regra["sentido"],
                nivel=regra["nivel"],
                criado_em=m.iso(agora),
                validade=m.iso(ate),
                estado=estado,
                motivo=motivo,
                versao=reg.get("versao"),
                fonte=base.get("fonte"),
                moeda=base.get("moeda"),
                classe=base.get("classe"),
            )
        )
        novos += int(estado in (EXPIRADA, INVALIDA))
    if novos:
        info["alertas"].append(f"{novos} observações sem prazo útil na entrega dos pareceres.")


def _mandatos(reg, leituras, info):
    """Cobertura e atividade do mandato. As razões abaixo nunca classificam o desempenho."""
    dados = reg["mercado"]
    perfis = {
        "scout": (
            "Escoute",
            "Volume horário com cinco ou mais amostras",
            lambda d: m.numero(d.get("volume_horario")) and (d.get("amostra_horario") or 0) >= 5,
        ),
        "macro": ("Macro", "Sem impeditivo de agenda registrado", lambda d: d.get("agenda6") == []),
        "noticias": (
            "Notícias",
            "Sem fato novo confirmado na leitura",
            lambda d: d.get("motivo_primario") == "catalisador",
        ),
        "tecnico": (
            "Técnico",
            "Estrutura com doze velas fechadas",
            lambda d: info["ativos"].get(d.get("simbolo"), {}).get("barras", 0) >= 12,
        ),
        "sentimento": (
            "Sentimento",
            "Leituras com bloqueio por fluxo ou amostra",
            lambda d: d.get("motivo_primario") in ("fluxo", "amostra"),
        ),
        "risco": (
            "Risco",
            "Ao menos um teto de custo mensurável",
            lambda d: any(
                _numero(x)
                for x in info["ativos"].get(d.get("simbolo"), {}).get("tetos_bps", {}).values()
            ),
        ),
    }

    def registrar(ident, nome, medida, casos):
        info["mandatos"].append(
            dict(id=ident, nome=nome, medida=medida, valor=sum(map(bool, casos)), total=len(casos))
        )

    for p, (nome, metrica, regra) in perfis.items():
        registrar(
            p,
            nome,
            metrica,
            [
                regra(x if p in ("noticias", "sentimento") else dados.get(s, {}))
                for autor, s, x in leituras
                if p == autor
            ],
        )
    teses = [p for p in reg.get("propostas", []) if p.get("simbolo")]
    registrar(
        "quantitativo",
        "Quantitativo",
        "Ativos com padrão técnico observado",
        [any(x["estado"] == PADRAO for x in a["estrategias"]) for a in info["ativos"].values()],
    )
    registrar(
        "auditor", "Auditor", "Teses com fontes registradas", [bool(p.get("fontes")) for p in teses]
    )
    registrar(
        "advogado",
        "Advogado do Diabo",
        "Contraprovas com medição válida",
        [
            any(
                _numero(med.get("valor")) and not med.get("motivo") and not med.get("pendente")
                for med in (p.get("contestacao") or {}).get("medicoes", [])
            )
            for p in teses
        ],
    )
    registrar(
        "professor",
        "Professor",
        "Leituras direcionais para acompanhamento",
        [d.get("leitura") in _DIRECIONAIS for _, _, d in leituras],
    )


def revisar(reg, agora):
    """Mede as leituras iniciais, inclusive sem tese. Não altera propostas, vetos ou votos."""
    info = reg.get("inteligencia7")
    if not info:
        return
    if info.get("revisado_em"):
        return info
    por_ativo = {}
    leituras = []
    for papel, grupo in reg.get("diagnosticos", {}).items():
        if papel not in m.PAPEIS:
            continue
        for simbolo, d in grupo.items():
            if simbolo not in info["ativos"] or d.get("leitura") not in (
                *_DIRECIONAIS,
                "lateral",
                "incerto",
            ):
                continue
            leituras.append((papel, simbolo, d))
            por_ativo.setdefault(simbolo, []).append(d["leitura"])
    for grupo in por_ativo.values():
        for a, b in combinations(grupo, 2):
            info["pares"] += 1
            if a in _DIRECIONAIS and b in _DIRECIONAIS:
                info["direcionais"] += 1
                info["coincidentes"] += int(a == b)
    if info["direcionais"]:
        info["concordancia_pct"] = round(100 * info["coincidentes"] / info["direcionais"], 2)
        if info["coincidentes"] == info["direcionais"]:
            info["alertas"].append(
                "Todos os pares direcionais concordaram. Verifique fatores e dados comuns antes de inferir independência."
            )
    fontes = Counter(reg["mercado"][s].get("fonte") or "Sem origem" for s in info["ativos"])
    info["origens"] = [dict(nome=k, n=v) for k, v in fontes.most_common()]
    if len(fontes) == 1 and len(info["ativos"]) > 1:
        info["alertas"].append("Uma única fonte de preço sustenta todos os finalistas.")
    _observacoes(reg, agora, info, leituras)
    _mandatos(reg, leituras, info)
    info["revisado_em"] = m.iso(agora)
    return info
