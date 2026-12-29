"""Dez mandatos da carteira fictícia. Somente dados locais fornecidos pelo chamador.

Os tempos de consulta e de publicação são segundos Unix UTC. A ponte deve ter
reconciliado o relógio do servidor em ao menos dois instrumentos. O tick corrigido
pode ter até 15 s de idade. Barras usam a abertura UTC e precisam estar fechadas no
tick. Não se usam preços do computador, a vela na posição zero ou relógio bruto.

O contexto contém 'carteira' (resumo), 'macro' e 'noticias' por símbolo. Exige-se
fonte, instante_s da consulta, ok, bloqueio, motivo e lado. Um lado direcional
exige evento_s de publicação. 'ia' é opcional e torna obrigatórios o aceite do
autor e as cinco cédulas externas. Não há acesso ao terminal ou envio de ordens.
"""

from collections import Counter
from math import floor, isfinite
from re import fullmatch
from time import time

import motor as m
import quantitativo as q
from . import estrategias8


_NOMES = {
    "scout": "Escoute de mercado",
    "macro": "Analista macro",
    "noticias": "Caçador de notícias",
    "tecnico": "Analista técnico",
    "sentimento": "Analista de sentimento",
    "risco": "Gestor de risco",
    "quantitativo": "Quantitativo",
    "auditor": "Auditor de evidências",
    "advogado": "Advogado do Diabo",
    "professor": "Professor",
}
_AUX = tuple(p for p in _NOMES if p not in m.PAPEIS)
_LADOS = ("compra", "venda")
_TICK = 15
_AGE = 300
_PUBLICACAO = 7200
# Só retransmitir motivos públicos de relogio_demo. Erros livres podem revelar dados do terminal.
_MOTIVOS_PONTE = (
    "Tick futuro ou com mais de 15 segundos em UTC.",
    "O relógio deste instrumento não avançou na consulta.",
    "Última vela fechada indisponível no intervalo atual.",
    "Histórico com lacuna entre velas.",
)


def _obj(x):
    return x if isinstance(x, dict) else {}


def _texto(x):
    return " ".join(x.split())[:420] if isinstance(x, str) else ""


def _valor(x):
    return type(x) in (int, float) and -1e13 < x < 1e13 and isfinite(x)


def _recente(t, agora, limite):
    return m.numero(t) and 0 <= agora - t <= limite


def _bloqueio(amostra):
    if amostra.get("ok") is not True:
        return "Consulta de demonstração indisponível."
    if not fullmatch(r"[0-9a-fA-F]{32}", str(amostra.get("conta_id") or "")):
        return "Identificador local da conta demo indisponível."
    h = _obj(amostra.get("relogio"))
    if (
        h.get("estado") != "confirmado"
        or type(h.get("offset_s")) is not int
        or type(h.get("confirmacoes")) is not int
        or h["confirmacoes"] < 2
    ):
        return "Relógio da demonstração sem confirmação em dois ativos."
    return ""


def _serie(d, p, t):
    linhas = d.get(f"m{p}_utc")
    passo = 60 * p
    dados = q.velas_fechadas(linhas, passo, t)
    if (
        not isinstance(linhas, list)
        or len(dados) != len(linhas)
        or len(dados) < 15
        or any(not q.positivo(v[4]) for v in dados.values())
        or list(dados)
        != list(range(int(t // passo - len(dados)) * passo, int(t // passo) * passo, passo))
    ):
        raise ValueError(f"M{p} exige ao menos 15 velas seguidas, válidas e fechadas no tick.")
    return linhas


def _mercado(d, agora, cfg):
    """Apenas evidência disponível no tick, com verificação cruzada M1/M5."""
    t = d.get("tick_utc_s")
    if d.get("apto") is not True and d.get("motivo") in _MOTIVOS_PONTE:
        raise ValueError(d["motivo"])
    if d.get("apto") is not True or not _recente(t, agora, _TICK):
        raise ValueError("Ativo inapto ou tick corrigido fora da janela de 0 a 15 s.")
    b, a, n = d.get("bid"), d.get("ask"), d.get("digitos")
    if not (q.positivo(b) and q.positivo(a) and b < a and type(n) is int and 0 <= n <= 10) or d.get(
        "classe"
    ) not in ("forex", "acao_br"):
        raise ValueError("Ofertas, precisão ou classe de mercado inválidas.")
    ponto = 10**-n
    v1, v5 = _serie(d, 1, t), _serie(d, 5, t)
    bloco = [v for v in v1 if v5[-1][0] <= v[0] < v5[-1][0] + 300]
    agregado = [bloco[0][1], max(v[2] for v in bloco), min(v[3] for v in bloco), bloco[-1][4]]
    if any(abs(x - y) > ponto * 0.51 for x, y in zip(agregado, v5[-1][1:5])):
        raise ValueError("O último fechamento de cinco minutos diverge das velas de um minuto.")
    return estrategias8.medidas(d, v1, v5, agora, cfg)


def _fonte(ctx, papel, ativo, agora):
    mapa = _obj(ctx.get(papel))
    item = _obj(mapa.get(ativo["simbolo"], mapa.get("*") if papel == "macro" else None))
    titulo = _texto(item.get("fonte"))
    motivo = _texto(item.get("motivo"))
    consulta = item.get("instante_s")
    evento = item.get("evento_s")
    lado = item.get("lado", "")
    if not titulo or not motivo or not _recente(consulta, agora, _AGE):
        return "abster", "Sem consulta identificada nos últimos cinco minutos.", None
    fato = dict(fonte=titulo, instante_s=consulta, motivo=motivo)
    if url := m.link(item.get("url")):
        fato["url"] = url
    if item.get("bloqueio") is True:
        return "vetar", motivo, fato
    if item.get("ok") is not True or item.get("bloqueio") is not False:
        return "abster", "Cobertura incompleta. " + motivo, fato
    if papel == "noticias":
        categoria = item.get("categoria", "direta")
        if categoria == "sem_evento":
            if lado or evento is not None:
                return "abster", "Busca neutra com indicação de evento incompatível.", fato
            return "aprovar", motivo, fato
        if categoria not in ("direta", "contexto"):
            return "abster", "Cobertura de notícias indisponível.", fato
    if papel == "noticias" or lado:
        if not _recente(evento, agora, _PUBLICACAO) or evento > consulta:
            return "abster", "Publicação sem horário coerente nas últimas duas horas.", fato
        fato["evento_s"] = evento
    if lado and lado != ativo["lado"]:
        return "vetar", "Contexto externo contrário à hipótese. " + motivo, fato
    return "aprovar", motivo, fato


def _reacao(x, velas):
    # Compara a última vela anterior à publicação com o último fechamento.
    # Associação temporal apenas, sem atribuição de causa à manchete.
    ev = _obj(x["noticias"][2]).get("evento_s")
    if x["noticias"][0] != "aprovar" or not m.numero(ev) or ev > velas[-1][0]:
        return 0
    antes = [v[4] for v in velas if v[0] + 300 <= ev]
    if not antes:
        return 0
    return (1 if x["lado"] == "compra" else -1) * (velas[-1][4] - antes[-1]) / x["atr"]


def _pares(x, ativos):
    if x["classe"] != "forex" or not x["lado"] or x["impedimentos"]:
        return []
    s = x["simbolo"]
    return [
        y["simbolo"]
        for y in ativos
        if y.get("classe") == "forex"
        and y["simbolo"] != s
        and not y["impedimentos"]
        and y.get("fim_m5_s") == x["fim_m5_s"]
        and abs(y.get("impulso_atr", 0)) >= 0.35
        and any(
            (1 if i == j else -1) * x["impulso_atr"] * y["impulso_atr"] > 0
            and s[i : i + 3] == y["simbolo"][j : j + 3]
            for i in (0, 3)
            for j in (0, 3)
        )
    ]


def _social(ctx, x, agora):
    """A referência social é opcional. Só agregados diversos e recentes pesam no voto."""
    item = _obj(_obj(ctx.get("social")).get(x["simbolo"]))
    x["social_resumo"] = "Sem confirmação social recente e diversificada."
    x["social_contrario"] = False
    if item.get("ok") is not True or not _recente(item.get("instante_s"), agora, 300):
        return
    if not all(
        type(item.get(k)) is int and 0 < item[k] < 10**8 for k in ("autores", "mencoes", "fontes")
    ):
        return
    saldo = item.get("saldo")
    if (
        not _valor(saldo)
        or not -1 <= saldo <= 1
        or not 5 <= item["autores"] <= item["mencoes"]
        or item["fontes"] > item["mencoes"]
    ):
        return
    if item["fontes"] == 1:
        if item["mencoes"] < 20 or item["autores"] < 0.4 * item["mencoes"]:
            return
        x["social_resumo"] = (
            f"Saldo social {saldo:+.2f}, {item['autores']} autores em uma fonte. Apenas contexto."
        )
    else:
        x["social_contrario"] = saldo * x["sentido"] <= -0.60
        x["social_resumo"] = (
            f"Saldo social {saldo:+.2f} de {item['autores']} autores em {item['fontes']} fontes."
        )
    x["social_fato"] = dict(
        fonte="Monitor social agregado", instante_s=item["instante_s"], motivo=x["social_resumo"]
    )


def _parecer(p, x, cfg):
    """Voto em uma apresentação. A seleção independente do autor ocorre antes."""
    if p in ("macro", "noticias"):
        decisao, motivo, _ = x[p]
        if decisao != "aprovar":
            return decisao, motivo
        if p == "noticias":
            if x["categoria"] == "direta" and x["reacao"] < -0.5:
                return "vetar", "Preço em sentido oposto desde a publicação. " + motivo
            if x["categoria"] != "direta":
                return "aprovar", "Cobertura sem sinal direcional próprio. " + motivo
        return "aprovar", motivo
    if p == "scout":
        impulso = abs(x["impulso_atr"])
        ok = x["atividade"] >= 0.70 and impulso <= 2.75 and (impulso >= 0.35 or x["reversao"])
        return ("aprovar" if ok else "vetar"), (
            f"Impulso de {impulso:.2f} ATR e atividade de ticks {x['atividade']:.2f}×. {x['atividade_base']}."
        )
    if p == "tecnico":
        # Uma hipótese de outro mandato precisa sustentar sua estrutura na oferta atual.
        sentido = x["sentido"]
        saida = x["bid"] if sentido > 0 else x["ask"]
        niveis = x["niveis"]
        sustentado = any(sentido * (saida - v) > 0 for v in niveis.values())
        if not sustentado or estrategias8.pressao_oposta(x):
            return (
                "vetar",
                "Estrutura M5 não sustentada na oferta ou escalas superiores contrárias.",
            )
        if x["estrategia"] in niveis and sentido * (saida - niveis[x["estrategia"]]) <= 0:
            return "vetar", "Oferta perdeu o nível que sustentava a hipótese."
        return "aprovar", ", ".join(x["padroes"]) + ". " + x["refutacao"]
    if p == "sentimento":
        sinal = (
            x["pressao"] * x["sentido"] >= 0.15
            and x["confirmacoes"] >= 3
            and not x["social_contrario"]
        )
        return ("aprovar" if sinal else "vetar"), (
            f"{x['confirmacoes']}/5 M1 alinhadas, pressão de fechamento {x['pressao']:+.2f}. "
            "Ticks não medem agressão ou posição. " + x["social_resumo"]
        )
    if p == "risco":
        ok = x["rr"] >= max(2, cfg["rr_min"]) and not x["erro_carteira"]
        return ("aprovar" if ok else "vetar"), (
            f"{x['rr']:.2f}R líquido, spread {x['spread_bps']:.2f} pb mais {x['custo_bps']:.2f} pb. "
            + (
                x["erro_carteira"]
                or f"Risco conjunto reservado em {x['risco_conjunto']['reserva_pct']:.3f}%."
            )
        )
    raise ValueError("Perfil desconhecido.")


def _fatores(x):
    s = x.get("simbolo", "")
    if not isinstance(s, str) or x.get("lado") not in ("compra", "venda"):
        return set()
    direcao = 1 if x["lado"] == "compra" else -1
    if x.get("classe") == "forex" or (len(s) == 6 and s.isalpha()):
        return {f"{s[:3]} {direcao:+d}", f"{s[3:]} {-direcao:+d}"}
    return {f"B3 {direcao:+d}"}


def _conjunto(x, resumo, escolhidas, cfg):
    # Não descontar posições opostas como se fossem uma proteção perfeita.
    fatores = _fatores(x)
    teto = min(0.25, cfg["risco_max_pct"])
    exposicoes = {f: 0 for f in fatores}
    posicoes = resumo.get("posicoes")
    for p in posicoes if isinstance(posicoes, list) else []:
        comuns = fatores & _fatores(_obj(p))
        for fator in comuns:
            risco = p.get("risco_pct")
            exposicoes[fator] += risco if m.numero(risco) else teto
    grupos = {f: {p["simbolo"] for p in escolhidas if f in _fatores(p)} for f in fatores}
    reserva = min(max(0, teto - exposicoes[f]) / max(1, len(grupos[f])) for f in fatores)
    return dict(
        fatores=sorted(fatores), comprometido_pct=max(exposicoes.values()), reserva_pct=reserva
    )


def _aprendizado(resumo, h, modo):
    # O recorte de pesquisa é contrafactual. Nunca promove operação ou aumenta um limite.
    grupos = _obj(resumo.get("pesquisa")).get("grupos")
    linhas = (
        [
            g
            for g in grupos
            if isinstance(g, dict)
            and g.get("autor") == h["autor"]
            and g.get("estrategia") == h["estrategia"]
            and g.get("modo") == modo
        ]
        if isinstance(grupos, list)
        else []
    )
    base = dict(fechadas=0, dias=0, r_medio=None, fator=1, fonte="Pesquisa da carteira")
    if len(linhas) != 1:
        return base
    g = linhas[0]
    n, dias, r, inc = (g.get(k) for k in ("fechadas", "dias", "r_medio", "inconclusivas"))
    if not all(type(k) is int and 0 <= k < 10**8 for k in (n, dias, inc)) or not _valor(r):
        return base
    base.update(fechadas=n, dias=dias, r_medio=r)
    if n >= 30 and 5 <= dias <= n and inc <= n / 4 and r < 0:
        base["fator"] = 0.5
    return base


def _carteira(resumo, x, n, cfg):
    """Risco em percentuais nocionais, sem lotes, alavancagem ou saldo do terminal."""
    indisponivel = "Sem resumo consistente de exposição e risco da carteira."
    if (
        not m.numero(resumo.get("patrimonio"))
        or any(
            not _valor(resumo.get(k)) or resumo[k] < 0
            for k in ("exposicao_pct", "risco_dia_pct", "risco_disponivel_pct")
        )
        or not isinstance(resumo.get("posicoes"), list)
    ):
        return 0, indisponivel
    exp = min(10, cfg["exposicao_max_pct"]) - resumo["exposicao_pct"]
    dia = min(1, cfg["risco_dia_pct"]) - resumo["risco_dia_pct"]
    dia = min(dia, resumo["risco_disponivel_pct"])
    limite = min(
        exp / n,
        min(0.25, cfg["risco_max_pct"], dia / n) / x["risco_unitario"],
        min(0.50, cfg["estresse_max_pct"]) / x["estresse_unitario"],
    )
    if limite < 0.000001:
        return 0, "Sem margem de exposição ou de perda no dia."
    if any(not isinstance(y, dict) or y.get("lacuna") for y in resumo["posicoes"]):
        return 0, "Existe uma posição sem cobertura confirmada."
    if any(_obj(y).get("simbolo") == x["simbolo"] for y in resumo["posicoes"]):
        return 0, "O ativo já tem posição aberta."
    return floor(limite * 1e6) / 1e6, ""


def _professor(resumo, p, aprendizado=None):
    linhas = resumo.get("agentes")
    if not isinstance(linhas, list):
        return "abster", "Sem histórico consolidado da carteira."
    autor = next((_obj(y) for y in linhas if _obj(y).get("id") == p), {})
    fechadas = autor.get("fechadas", 0)
    if type(fechadas) is not int or fechadas < 0:
        return "abster", "Contagem de resultados inválida."
    motivo = f"{fechadas} desfechos oficiais do autor."
    if aprendizado and aprendizado["fechadas"]:
        motivo += (
            f" Na pesquisa desta estratégia, {aprendizado['fechadas']} desfechos "
            f"em {aprendizado['dias']} dias com média {aprendizado['r_medio']:+.2f}R."
        )
        if aprendizado["fator"] < 1:
            motivo += " Exposição reduzida à metade para nova observação."
    else:
        motivo += " Sem estimativa comparável desta estratégia no modo atual."
    return "aprovar", motivo


def _cedula(agente, decisao, motivo):
    return dict(agente=agente, decisao=decisao, motivo=motivo)


def _auxiliares(x, p, resumo, cfg, erro):
    fontes = [x[k][0] == "aprovar" for k in ("macro", "noticias")]
    risco = x["rr"] >= max(2, cfg["rr_min"])
    sentido = 1 if x["lado"] == "compra" else -1
    oferta = x["bid"] if sentido > 0 else x["ask"]
    contraria = (
        sentido * (oferta - x["pivo"]) <= 0
        or x["pressao"] * sentido <= 0
        or abs(x["impulso_atr"]) > 2.75
    )
    return [
        _cedula(
            "quantitativo",
            "aprovar" if risco else "vetar",
            f"{x['regime']}. {x['rr']:.3f}R líquido ante mínimo de {max(2, cfg['rr_min']):.2f}R.",
        ),
        _cedula(
            "auditor",
            "aprovar" if all(fontes) and not erro else "vetar",
            erro
            or (
                "M1 e M5 consistentes, tick recente e duas consultas externas válidas."
                if all(fontes)
                else "Agenda ou notícia ausente, vencida ou contrária à hipótese."
            ),
        ),
        _cedula(
            "advogado",
            "vetar" if contraria else "aprovar",
            (
                "Possível exaustão ou perda do pivô. "
                if contraria
                else "Sem perda do pivô no retrato. "
            )
            + x["rival"]
            + " "
            + f"Saída observada em {oferta:g} contra pivô {x['pivo']:g}, impulso de {x['impulso_atr']:+.2f} ATR.",
        ),
        _cedula("professor", *_professor(resumo, p, x["aprendizado"])),
    ]


def _externa(ia, autor, x, avaliador):
    """Cédula nominal, com lado e símbolo conferidos contra o plano local imutável."""
    r = _obj(ia.get(avaliador))
    if not r or r.get("agente", avaliador) != avaliador:
        return "abster", "Resposta ausente ou de outro participante."
    if autor == avaliador:
        if r.get("autor", autor) != autor:
            return "abster", "Resposta de outro autor."
        decisao = r.get("decisao", "aprovar")
    else:
        votos = r.get("votos")
        candidatas = (
            [v for v in votos if _obj(v).get("autor") == autor] if isinstance(votos, list) else []
        )
        if len(candidatas) != 1 or candidatas[0].get("agente", avaliador) != avaliador:
            return "abster", "Cédula ausente, repetida ou de outro avaliador."
        r = candidatas[0]
        decisao = r.get("decisao")
    if (
        r.get("simbolo") != x["simbolo"]
        or r.get("lado") != x["lado"]
        or decisao not in ("aprovar", "abster", "vetar")
        or not _texto(r.get("motivo"))
    ):
        return "abster", "Símbolo, direção, decisão ou justificativa não conferem."
    return decisao, _texto(r["motivo"])


def _votos(autor, x, ctx, cfg):
    saida = []
    for p in m.PAPEIS:
        if p == autor:
            continue
        decisao, motivo = _parecer(p, x, cfg)
        voto = _cedula(p, decisao, motivo)
        if "ia" in ctx:
            ia, razao = _externa(_obj(ctx["ia"]), autor, x, p)
            voto.update(local=decisao, ia=ia, motivo_ia=razao)
            if ia != "aprovar":
                voto.update(
                    decisao="vetar" if "vetar" in (ia, decisao) else "abster",
                    motivo=motivo + " Parecer de IA. " + razao,
                )
        saida.append(voto)
    return saida


def _evidencias(x, h):
    fatos = [
        dict(
            fonte="MT5 demo", instante_s=x["tick_utc_s"], motivo=f"Bid {x['bid']} e ask {x['ask']}."
        ),
        dict(
            fonte="MT5 demo · M5",
            instante_s=x["fim_m5_s"],
            motivo=", ".join(x["padroes"]) or "Estrutura ainda sem confirmação.",
        ),
        dict(fonte="MT5 demo · M1", instante_s=x["fim_m1_s"], motivo=h["refutacao"]),
    ]
    fatos.extend(x[k][2] for k in ("macro", "noticias") if x[k][2])
    if x.get("social_fato"):
        fatos.append(x["social_fato"])
    return fatos


def _propor(h, ativo, ctx, cfg, todas):
    """Congela os níveis do autor. Cada voto avalia o mesmo plano sobre o mesmo tick."""
    autor = h["autor"]
    x = {**ativo, **h}
    resumo = _obj(ctx.get("carteira"))
    n = len({y["simbolo"] for y in todas})
    risco = _conjunto(x, resumo, todas, cfg)
    x.update(risco_conjunto=risco)
    exp, erro = _carteira(resumo, x, n, cfg)
    if not erro:
        if risco["reserva_pct"] <= 0:
            erro = "Orçamento de risco esgotado em fator de mercado compartilhado."
        exp = (
            floor(
                1e6
                * min(exp, risco["reserva_pct"] / x["risco_unitario"])
                * x["aprendizado"]["fator"]
            )
            / 1e6
        )
        if not exp and not erro:
            erro = "Exposição abaixo da precisão disponível."
    x["erro_carteira"] = erro
    votos = _votos(autor, x, ctx, cfg)
    aux = _auxiliares(x, autor, resumo, cfg, erro)
    bloqueios = [
        _NOMES[v["agente"]] + " · " + v["motivo"] for v in votos + aux if v["decisao"] != "aprovar"
    ]
    if x["social_contrario"]:
        bloqueios.append("Pressão de curto prazo e evidência social diversificada em conflito.")
    p = dict(h)
    if "ia" in ctx:
        decisao, razao = _externa(_obj(ctx["ia"]), autor, x, autor)
        p["parecer_ia"] = dict(decisao=decisao, motivo=razao)
        if decisao != "aprovar":
            bloqueios.append("Autor sem confirmação da IA. " + razao)
    p.update(
        votos=votos,
        auxiliares=aux,
        risco_conjunto=risco,
        exposicao_pct=exp,
        perda_pct=exp * x["risco_unitario"],
        estresse_pct=exp * x["estresse_unitario"],
        bloqueios=bloqueios,
        aprovada=not bloqueios,
        aprovacoes=sum(v["decisao"] == "aprovar" for v in votos),
    )
    return p


def _selecionar(ativos, dados, ctx, cfg, agora, planos):
    """A hipótese precede a candidatura. Na revisão, só reconsiderar os planos originais."""
    modo = "ia" if "ia" in ctx else "local"
    resumo = _obj(ctx.get("carteira"))
    hipoteses = []
    escolhidas = []
    leituras = {}
    comparaveis = planos if isinstance(planos, list) else []
    for autor in m.PAPEIS:
        anteriores = [p for p in comparaveis if _obj(p).get("autor") == autor]
        original = anteriores[0] if len(anteriores) == 1 else {}
        leituras[autor] = []
        candidatas = []
        for x in ativos:
            s = x["simbolo"]
            revisao = planos is not None and original.get("simbolo") == s
            h = estrategias8.hipotese(
                autor, x, dados.get(s, {}), cfg, agora, original if revisao else None
            )
            h.update(
                modo=modo,
                aprendizado=_aprendizado(resumo, h, modo),
                cobertura=all(x.get(k, ("abster",))[0] == "aprovar" for k in ("macro", "noticias")),
            )
            hipoteses.append(h)
            if h["rr"] is not None:
                h["custo_total_bps"] = h["viabilidade"]["custo_total_bps"]
                h["evidencias"] = _evidencias(x, h)
                if x.get("rr") is None or h["rr"] > x["rr"]:
                    for k in (
                        "rr",
                        "refutacao",
                        "viabilidade",
                        "estrategia",
                        "stop",
                        "alvo",
                        "pivo",
                        "validade_s",
                        "custo_bps",
                    ):
                        x[k] = h[k]
                    x.update(estado="Em análise", motivo=h["motivo"])
            if h["elegivel"]:
                h["etapa"] = "proposta"
                if planos is None or revisao:
                    candidatas.append(h)
            leituras[autor].append(
                dict(
                    simbolo=s,
                    lado=h["lado"],
                    motivo=h["motivo"],
                    decisao="candidata" if h["elegivel"] else "observar",
                )
            )
        if candidatas:
            melhor = max(
                candidatas,
                key=lambda h: (
                    h["rr"] >= h["viabilidade"]["rr_min"],
                    h["cobertura"],
                    h["prioridade"] * h["aprendizado"]["fator"],
                    h["simbolo"],
                ),
            )
            melhor["etapa"] = "votacao"
            escolhidas.append(melhor)
    return hipoteses, escolhidas, leituras


def _pesquisar(hipoteses, propostas):
    """Planos em trilha paralela. Não são mostrados à IA como ordens ou como votos."""
    pesquisa = [
        {**p, "origem": "rejeitada", "aprovada": False}
        for p in propostas
        if not p["aprovada"] and not p.get("duplicada_exposicao")
    ]
    for h in hipoteses:
        if h["pesquisavel"]:
            pesquisa.append(
                dict(
                    h,
                    origem="experimental",
                    aprovada=False,
                    votos=[],
                    auxiliares=[],
                    bloqueios=[h["motivo"]],
                    exposicao_pct=0,
                )
            )
    return pesquisa


def _reservar(propostas):
    """O mesmo ativo não recebe duas exposições, mesmo com unanimidade."""
    usados = set()
    contestados = {
        p["simbolo"] for p in propostas if any(v["decisao"] != "aprovar" for v in p["votos"])
    }
    for p in propostas:
        if p["aprovada"] and p["simbolo"] in contestados:
            p["aprovada"] = False
            p["bloqueios"].append("Há objeção ou abstenção em outra apresentação deste ativo.")
        if p["aprovada"] and p["simbolo"] in usados:
            p["aprovada"] = False
            p["duplicada_exposicao"] = True
            p["bloqueios"].append("Exposição já reservada por outra tese sobre o mesmo ativo.")
        if p["aprovada"]:
            usados.add(p["simbolo"])


def _triagem(ativos, ctx, erro, cfg):
    """Pareceres sobre cobertura e carteira, independentes da existência de uma tese."""
    leituras = {p: [] for p in _AUX}
    resumo = _obj(ctx.get("carteira"))

    def ler(p, x, motivo):
        leituras[p].append(
            dict(
                simbolo=x.get("simbolo", ""), lado=x.get("lado", ""), etapa="triagem", motivo=motivo
            )
        )

    for x in ativos:
        if x["estado"] == "Bloqueado":
            ler("auditor", x, x["motivo"])
            ler("quantitativo", x, "Fora da amostra quantitativa. " + x["motivo"])
            ler("advogado", x, "Sem contraprova mensurável. " + x["motivo"])
            continue
        rr = x.get("rr")
        leitor = f"{x['regime']}, ATR M5 de {x['atr']:.8g}. "
        ler(
            "quantitativo",
            x,
            leitor
            + (
                f"{rr:.2f}R líquidos para mínimo de {max(2, cfg['rr_min']):.2f}R."
                if rr is not None
                else x["motivo"]
            ),
        )
        lacunas = [
            _NOMES[p] + " · " + x[p][1] for p in ("macro", "noticias") if x[p][0] != "aprovar"
        ]
        ler(
            "auditor",
            x,
            f"Tick com {x['idade_s']:.1f} s e M1/M5 reconciliados. "
            + (
                " ".join(lacunas)
                if lacunas
                else "Agenda e notícia consultadas nos últimos cinco minutos."
            ),
        )
        if x["lado"]:
            sentido = 1 if x["lado"] == "compra" else -1
            contra = "Pressão contrária." if sentido * x["pressao"] <= 0 else "Pressão alinhada."
            defesa = x.get("refutacao") or x["motivo"]
            ler(
                "advogado",
                x,
                f"{contra} {x['confirmacoes']}/5 velas M1 acompanham a direção. {defesa}",
            )
        else:
            ler(
                "advogado", x, "A leitura de 3 minutos não confirma a de 15 minutos. " + x["motivo"]
            )
    if not ativos:
        for p in ("quantitativo", "auditor", "advogado"):
            ler(p, {}, erro or "A consulta não trouxe instrumentos para análise.")
    if not isinstance(resumo.get("agentes"), list):
        ler(
            "professor",
            {},
            "Resumo da carteira ausente. A amostra de aprendizagem não pôde ser verificada.",
        )
    else:
        encerradas = resumo.get("fechadas", 0)
        incompletas = resumo.get("inconclusivas", 0)
        ler(
            "professor",
            {},
            f"{encerradas} posições encerradas e {incompletas} inconclusivas nesta carteira. "
            "Só desfechos medidos entram na comparação.",
        )
        for p in m.PAPEIS:
            _, motivo = _professor(resumo, p)
            ler("professor", {}, _NOMES[p] + " · " + motivo)
    return leituras


def _equipe(leituras, propostas, ativos, erro):
    perfis = []
    for ident, nome in _NOMES.items():
        autor = ident in m.PAPEIS
        propostas_proprias = [p for p in propostas if p["autor"] == ident]
        cedulas = [
            v
            for p in propostas
            for v in p["votos" if autor else "auxiliares"]
            if v["agente"] == ident
        ]
        if not autor:
            leituras[ident] += [
                dict(
                    simbolo=p["simbolo"],
                    lado=p["lado"],
                    motivo=v["motivo"],
                    etapa="revisao",
                    decisao=v["decisao"],
                    autor=p["autor"],
                )
                for p, v in zip(propostas, cedulas, strict=True)
            ]
        diagnosticos = leituras[ident]
        vetos = sum(v["decisao"] == "vetar" for v in cedulas)
        abstencoes = sum(v["decisao"] == "abster" for v in cedulas)
        if propostas_proprias:
            estado = "Tese aprovada" if propostas_proprias[0]["aprovada"] else "Tese rejeitada"
            motivo = propostas_proprias[0]["motivo"]
        elif cedulas:
            estado = "Revisão concluída" if not autor else "Votou"
            motivo = next(
                (v["motivo"] for v in cedulas if v["decisao"] != "aprovar"), cedulas[0]["motivo"]
            )
        elif diagnosticos:
            estado = "Sem proposta" if autor else "Triagem concluída"
            motivo = diagnosticos[0]["motivo"]
        else:
            estado = "Sem revisão" if ativos else "Sem dados"
            motivo = erro or (
                "Nenhuma tese entregue para revisão." if ativos else "Sem instrumento disponível."
            )
        perfis.append(
            dict(
                id=ident,
                nome=nome,
                papel="Votante" if autor else "Auxiliar",
                estado=estado,
                motivo=motivo,
                leituras=len(diagnosticos),
                diagnosticos=diagnosticos,
                votos=len(cedulas) if autor else 0,
                vetos=vetos,
                abstencoes=abstencoes,
                propostas=len(propostas_proprias),
                aprovadas=sum(p["aprovada"] for p in propostas_proprias),
            )
        )
    return perfis


def analisar(amostra, contexto, agora_s=None, planos=None):
    """Avalia o retrato fornecido sem modificá-lo ou salvar posições."""
    agora = time() if agora_s is None else agora_s
    cfg = m.parametros()
    contexto, amostra = _obj(contexto), _obj(amostra)
    erro = (
        _bloqueio(amostra)
        if m.numero(agora) and agora < 32503680000
        else "Relógio de análise inválido."
    )
    lista = amostra.get("instrumentos")
    lista = lista if isinstance(lista, list) else []
    simbolos = [_texto(_obj(d).get("simbolo")) for d in lista]
    contagem = Counter(simbolos)
    ativos = []
    dados = {}
    for s, d in zip(simbolos, lista):
        falha = erro
        if not falha and (
            not fullmatch(r"[A-Z0-9]{4,12}", s) or contagem[s] != 1 or d.get("simbolo") != s
        ):
            falha = "Símbolo ambíguo ou repetido."
        if not falha:
            try:
                x = _mercado(d, agora, cfg)
                for k in ("macro", "noticias"):
                    x[k] = _fonte(contexto, k, x, agora)
                x["categoria"] = _obj(_obj(contexto.get("noticias")).get(s)).get(
                    "categoria", "direta"
                )
                x["reacao"] = _reacao(x, d["m5_utc"])
                x["reversao"] = estrategias8.reversao(x)
                _social(contexto, x, agora)
                dados[s] = d
                ativos.append(x)
                continue
            except ValueError as e:
                falha = str(e)
        ativos.append(dict(simbolo=s, estado="Bloqueado", motivo=falha, lado=""))
    for x in ativos:
        if x.get("classe"):
            x["pares"] = _pares(x, ativos)
    hipoteses, escolhidas, leituras = _selecionar(ativos, dados, contexto, cfg, agora, planos)
    leituras.update(_triagem(ativos, contexto, erro, cfg))
    por_simbolo = {x["simbolo"]: x for x in ativos}
    propostas = [
        _propor(h, por_simbolo[h["simbolo"]], contexto, cfg, escolhidas) for h in escolhidas
    ]
    _reservar(propostas)
    pesquisa = _pesquisar(hipoteses, propostas)
    equipe = _equipe(leituras, propostas, ativos, erro)
    etapas = ("observacao", "investigacao", "proposta", "votacao")
    funil = {
        etapa: sum(etapas.index(h["etapa"]) >= n for h in hipoteses)
        for n, etapa in enumerate(etapas)
    }
    funil.update(aprovadas=sum(p["aprovada"] for p in propostas), pesquisa=len(pesquisa))
    return dict(
        agentes=equipe,
        propostas=propostas,
        ativos=ativos,
        total=len(ativos),
        avaliados=sum(x["estado"] != "Bloqueado" for x in ativos),
        funil=funil,
        hipoteses=hipoteses,
        pesquisa=pesquisa,
        modo="ia" if "ia" in contexto else "local",
        aprovadas=funil["aprovadas"],
        votos=sum(len(p["votos"]) for p in propostas),
        motivo=erro,
    )
