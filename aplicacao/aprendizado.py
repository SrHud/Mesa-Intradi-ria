"""Professor da Mesa V7. Revisão de cenários realizada depois da decisão.

O professor produz evidências para revisão humana. Nunca grava regras, perfis,
aprovadas ou votos. Estudos e memória são derivados dos registros congelados.
"""

from collections import Counter, defaultdict, deque
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from itertools import combinations
from math import ceil
from statistics import fmean

import memoria5
from quantitativo import (
    calibrar,
    desfecho,
    horario,
    instante,
    plano_valido,
    velas_fechadas,
)

VERSAO_ESTUDO = "5.0.0"
BR = timezone(timedelta(hours=-3))
AGENTES = {
    "scout": "Compare o volume com o mesmo horário de outros pregões.",
    "macro": "Confira as janelas de divulgação e mudanças de regime.",
    "noticias": "Reconstitua a primeira divulgação e a reação anterior à manchete.",
    "tecnico": "Verifique a distância até o alvo e a sequência de rompimentos falsos.",
    "sentimento": "Exija confirmação intradiária independente do posicionamento.",
    "risco": "Refaça a conta com spread e estresse maiores.",
}
ROTULOS = {
    "alvo": "Alvo atingido primeiro",
    "stop": "Stop atingido primeiro",
    "prazo": "Saída no último fechamento completo",
    "sem_entrada": "Gatilho ou entrada não ocorreu no prazo",
    "sem_volume": "Inconclusivo · falta volume para confirmar o sinal",
    "pendente": "Aguardando vencimento",
    "lacuna": "Cobertura de um minuto insuficiente",
    "ambiguo": "Inconclusivo · ordem dos toques desconhecida",
    "gap": "Preço fora do plano antes da entrada",
    "invalido": "Plano ou janela sem condições de estudo",
}
LIQUIDADOS = {"alvo", "stop", "prazo"}
FECHADOS = LIQUIDADOS | {"sem_entrada", "ambiguo", "gap"}
CAMPOS = ("simbolo", "lado", "tipo_entrada", "entrada", "stop", "alvo", "custo_bps", "validade")
GRUPOS = ("5/5", "4/5", "3/5", "0–2/5")


def _categoria(p):
    votos = p.get("votos", [])
    if (
        len(votos) != 5
        or {v.get("agente") for v in votos} != set(AGENTES) - {p.get("autor")}
        or any(v.get("decisao") not in ("aprovar", "vetar") for v in votos)
        or any(v.get("id", p.get("id")) != p.get("id") for v in votos)
        or any(v.get("objecao") and v.get("decisao") == "aprovar" for v in votos)
    ):
        return "Operacional"
    if (
        p.get("objecao")
        or (p.get("auditoria") or {}).get("ok") is False
        or (p.get("contestacao") or {}).get("resolvida") is False
    ):
        return "Bloqueio da mesa"
    if p.get("aprovada"):
        return (
            "Aprovada"
            if all(v["decisao"] == "aprovar" for v in votos) and not p.get("vetos")
            else "Operacional"
        )
    contestados = [v for v in votos if v["decisao"] == "vetar"]
    categorias = {v.get("categoria") for v in contestados}
    registrados = {v["agente"] + " · vetar" for v in contestados}
    impedimentos = [motivo for motivo in p.get("vetos", []) if motivo not in registrados]
    for chave, rotulo in (("operacional", "Operacional"), ("dados", "Dados"), ("risco", "Risco")):
        if chave in categorias:
            return rotulo
    # O motivo livre só complementa os registros antigos, sem etiqueta do agente.
    motivos = " ".join(
        impedimentos + [v.get("motivo", "") for v in contestados if not v.get("categoria")]
    ).lower()
    if any(t in motivos for t in ("incomplet", "ausente", "timeout", "indisponível por falha")):
        return "Operacional"
    if any(
        t in motivos
        for t in (
            "evidência insuficiente",
            "sem evidência",
            "sem fonte",
            "sem confirmação",
            "desatualiz",
            "indisponível",
            "origens externas",
            "sem cobertura",
            "auditoria",
        )
    ):
        return "Dados"
    if any(
        t in motivos for t in ("risco", "spread", "exposição", "concentração", "orçamento", "custo")
    ):
        return "Risco"
    if not any(v.get("decisao") == "vetar" for v in votos):
        return "Bloqueio da mesa"
    if impedimentos:
        return "Bloqueio da mesa"
    return "Mérito"


def _coletas(hist):
    """A primeira publicação de uma barra tem prioridade sobre revisões posteriores."""
    indice = defaultdict(dict)
    intervalos = defaultdict(set)
    for t, rodada in hist:
        mercado = rodada.get("mercado", {})
        if rodada["modo"] == "simulacao":
            for p in rodada.get("propostas", []):
                s = p.get("simbolo")
                d = mercado.get(s, {})
                inicio = ceil(t / 60) * 60
                fim = int((instante(p.get("validade")) or 0) // 60) * 60
                if s and 0 < fim - inicio <= 180 * 60:
                    intervalos[(s, d.get("fonte"), d.get("moeda"))].update(range(inicio, fim, 60))
        if not intervalos:
            continue
        for simbolo, d in mercado.items():
            chave = (simbolo, d.get("fonte"), d.get("moeda"))
            busca = intervalos.get(chave)
            if (
                not busca
                or d.get("divergencia")
                or not d.get("historico_1m")
                or d.get("simbolo", simbolo) != simbolo
            ):
                continue
            corte = min(t, instante(d.get("instante")) or t)
            linhas = [
                b
                for b in d["historico_1m"]
                if isinstance(b, (list, tuple)) and b and type(b[0]) is int and b[0] in busca
            ]
            barras = velas_fechadas(linhas, 60, corte)
            for k, barra in barras.items():
                indice[chave].setdefault(k, barra)
            busca.difference_update(barras)
    return indice


def _estudar(p, fim, agora, dados, recuperar, consultas, anterior, origem, versao):
    ate = instante(p.get("validade"))
    primeira = ceil(fim / 60) * 60
    ultima = int((ate or 0) // 60) * 60
    janela = (ultima - primeira) // 60
    if "regra" not in p and str(versao).startswith(("3.", "4.", "5.", "6.", "7.", "8.")):
        return dict(estado="invalido")
    if not plano_valido(p) or not 0 < janela <= 180:
        return dict(estado="invalido")
    if ate > agora:
        return dict(estado="pendente")
    assinatura = (
        [fim, *origem]
        + [p[k] for k in CAMPOS]
        + [
            deepcopy(p.get("regra")),
            p.get("gatilho"),
            deepcopy(p.get("limites_execucao")),
            p.get("exposicao_pct"),
        ]
    )
    if (
        anterior
        and anterior.get("estado") in FECHADOS
        and anterior.get("versao_estudo") == VERSAO_ESTUDO
        and anterior.get("plano") == assinatura
        and ate <= (instante(anterior.get("apurado_em")) or 0) <= agora
    ):
        return {
            k: anterior[k]
            for k in (
                "estado",
                "velas",
                "entrada_na_vela",
                "cancelamento",
                "minutos",
                "mae_r",
                "preco_entrada",
                "preco_saida",
                "r",
                "liquido_pct",
                "plano",
                "apurado_em",
                "inicio_observado",
                "fim_observado",
            )
            if k in anterior
        }

    simbolo = p["simbolo"]
    indice = dados[origem]
    tempos = range(primeira, ultima, 60)
    chave = (origem, primeira, ultima)
    if (
        recuperar
        and origem[1] != "XP MT5"
        and chave not in consultas
        and any(t not in indice for t in tempos)
    ):
        consultas.add(chave)
        try:
            linhas = recuperar(
                simbolo, datetime.fromtimestamp(primeira, UTC), datetime.fromtimestamp(ultima, UTC)
            )
        except (RuntimeError, OSError, ValueError, LookupError):
            linhas = []
        for k, barra in velas_fechadas(linhas, 60, ultima).items():
            if k >= primeira:
                indice.setdefault(k, barra)
    obs = desfecho(p, (indice.get(t) for t in tempos), 60, janela, primeira, fim)
    return dict(
        obs,
        plano=assinatura,
        apurado_em=horario(agora),
        inicio_observado=horario(primeira),
        fim_observado=horario(primeira + 60 * obs["velas"]),
    )


def _comparar(p, rodada, categoria):
    """A seleção de B exige a sua própria cédula quando houve uma segunda votação."""
    lab = rodada["lab"]
    ident = p["id"]
    if categoria == "Operacional":
        return None
    positiva = ident in lab["aprovadas"]
    if lab.get("segunda_votacao"):
        alternativas = [
            x for x in rodada.get("etapas", {}).get("experimento", []) if x.get("id") == ident
        ]
        if len(alternativas) != 1:
            return None
        b = alternativas[0]
        if any(
            p.get(k) != b.get(k)
            for k in (
                *CAMPOS,
                "regra",
                "autor",
                "gatilho",
                "exposicao_pct",
                "tese",
                "limites_execucao",
            )
        ):
            return None
        categoria_b = _categoria(b)
        placar = (
            sum(v["decisao"] == "aprovar" for v in b["votos"])
            if categoria_b != "Operacional"
            else None
        )
        if categoria_b == "Operacional" or lab.get("placares", {}).get(ident, placar) != placar:
            return None
    else:
        categoria_b = categoria
    if positiva and (categoria_b != "Aprovada" or lab.get("motivos", {}).get(ident)):
        return None
    return positiva


def _carteira(hist, agora, recuperar):
    dados, consultas, registros = _coletas(hist), set(), []
    for fim, rodada in hist:
        if rodada["modo"] != "simulacao":
            continue
        cache = {x.get("id"): x for x in rodada.get("estudos", [])}
        rodada["estudos"] = []
        lab = rodada.get("lab") or {}
        aprovadas = lab.get("aprovadas")
        ids = {p.get("id") for p in rodada.get("propostas", []) if p.get("simbolo")}
        lab_ok = (
            isinstance(aprovadas, list)
            and set(aprovadas) <= ids
            and len(aprovadas) == len(set(aprovadas))
            and len(ids) == sum(bool(p.get("simbolo")) for p in rodada["propostas"])
            and bool(lab.get("versao"))
            and bool(rodada.get("versao"))
        )
        for p in rodada.get("propostas", []):
            if not p.get("simbolo") or p.get("autor") not in AGENTES:
                continue
            candidatos = [
                v.get("agente") for v in p.get("votos", []) if v.get("decisao") == "aprovar"
            ]
            sim = len(set(candidatos) & (set(AGENTES) - {p["autor"]}))
            placar = f"{sim}/5"
            ident = p.get("id")
            d = rodada.get("mercado", {}).get(p["simbolo"], {})
            origem = p["simbolo"], d.get("fonte"), d.get("moeda")
            obs = _estudar(
                p,
                fim,
                agora,
                dados,
                recuperar,
                consultas,
                cache.get(ident),
                origem,
                rodada.get("versao"),
            )
            categoria = _categoria(p)
            item = dict(
                id=ident,
                simbolo=p["simbolo"],
                autor=p["autor"],
                classe=d.get("classe", "—"),
                regime=p.get("regime") or d.get("regime") or "indeterminado",
                padrao=p.get("padrao", "—"),
                versao=p.get("versao") or rodada.get("versao", "—"),
                versao_estudo=VERSAO_ESTUDO,
                placar=placar,
                grupo=placar if sim >= 3 else GRUPOS[-1],
                principal=categoria == "Aprovada",
                experimental=_comparar(p, rodada, categoria) if lab_ok else None,
                categoria=categoria,
                resultado=obs.get("cancelamento", ROTULOS[obs["estado"]]),
                r=None,
                minutos=None,
                velas=0,
                liquido_pct=None,
                mae_r=None,
            )
            item.update(obs)
            rodada["estudos"].append(item)
            registros.append((fim, rodada, p, item))
    return registros


def _laboratorio(registros):
    """Compara as duas listas de seleção previamente gravadas no mesmo retrato."""
    pares = {}
    for fim, r, _p, e in registros:
        if e["experimental"] is None:
            continue
        key = (r["versao"], r["lab"]["versao"])
        bloco = pares.setdefault(
            key,
            dict(
                principal=key[0],
                experimental=key[1],
                rodadas=set(),
                pares=0,
                divergencias=0,
                ambas_aprovadas=0,
                ambas_rejeitadas=0,
                so_a=0,
                so_b=0,
                principal_r=0.0,
                experimental_r=0.0,
                sem_cobertura=0,
            ),
        )
        bloco["rodadas"].add(r.get("id") or fim)
        decisao = (
            ("ambas_aprovadas" if e["experimental"] else "so_a")
            if e["principal"]
            else ("so_b" if e["experimental"] else "ambas_rejeitadas")
        )
        bloco[decisao] += 1
        if not (e["principal"] or e["experimental"]):
            continue
        if e["estado"] not in LIQUIDADOS | {"sem_entrada"}:
            bloco["sem_cobertura"] += 1
            continue
        bloco["pares"] += 1
        bloco["divergencias"] += e["principal"] != e["experimental"]
        for politica in ("principal", "experimental"):
            if e[politica]:
                bloco[politica + "_r"] += e["r"] or 0.0
    for bloco in pares.values():
        bloco["rodadas"] = len(bloco["rodadas"])
        bloco["delta_r"] = (
            round(bloco["experimental_r"] - bloco["principal_r"], 4) if bloco["pares"] else None
        )
        for politica in ("principal_r", "experimental_r"):
            bloco[politica] = round(bloco[politica], 4) if bloco["pares"] else None
        if bloco["sem_cobertura"]:
            bloco["conclusao"] = (
                "Acompanhamento parcial. Faltam resultados ou há eventos inconclusivos."
            )
        elif bloco["divergencias"] < 30:
            bloco["conclusao"] = "Poucas decisões divergentes para comparar as políticas."
        else:
            bloco["conclusao"] = (
                "Contraste exploratório por tese. Valide em outro período antes de alterar a política."
            )
    return list(pares.values())


def _grupos(estudos):
    resumo = []
    for grupo in GRUPOS:
        itens = [e for e in estudos if e["grupo"] == grupo]
        retornos = [e["r"] for e in itens if e["estado"] in LIQUIDADOS]
        resumo.append(
            dict(
                grupo=grupo,
                total=len(itens),
                conclusivos=len(retornos),
                acerto_pct=round(100 * sum(r > 0 for r in retornos) / len(retornos), 2)
                if retornos
                else None,
                expectativa_r=round(fmean(retornos), 4) if retornos else None,
                categorias=dict(Counter(e["categoria"] for e in itens)),
            )
        )
    return resumo


def _contexto(e, local):
    inicio = local.hour // 4 * 4
    return (
        str(e["versao"])[:24],
        str(e["classe"])[:24],
        str(e["regime"])[:40],
        str(e["padrao"])[:32],
        f"{inicio:02d}–{inicio + 4:02d}h",
    )


def _memorias(registros, ultima, agora):
    """Mantém as ações de autoria, aprovação e veto separadas.

    A descrição do agente ou de uma notícia não é copiada para outro prompt.
    Eventos sem evidências ou operacionalmente inválidos ficam só no diagnóstico.
    """
    memorias = {}
    for papel, orientacao in AGENTES.items():
        curto = deque(maxlen=3)
        contagens, problemas = Counter(), Counter()
        historico = defaultdict(list)
        for fim, _r, p, e in registros:
            if e["autor"] == papel:
                acao = "propostas"
            else:
                voto = next((v for v in p.get("votos", []) if v.get("agente") == papel), {})
                acao = {"aprovar": "aprovações", "vetar": "vetos"}.get(voto.get("decisao"))
            if not acao:
                continue
            contagens[acao] += 1
            local = datetime.fromtimestamp(fim, BR)
            if agora - fim <= 24 * 3600:
                curto.append(
                    f"{local:%d/%m %H:%M} · {acao} · {e['simbolo'][:22]} · {e['resultado']}"
                )
            if (
                e["categoria"] in ("Operacional", "Dados", "Bloqueio da mesa", "Risco")
                or e["estado"] == "invalido"
            ):
                if acao in ("propostas", "vetos"):
                    problemas["Revisar impedimentos de " + e["categoria"].lower()] += 1
                continue
            if e["estado"] == "pendente":
                continue
            chave = (acao,) + _contexto(e, local)
            historico[chave].append((local.date(), e))
            if e["estado"] in LIQUIDADOS:
                if acao == "propostas" and e["r"] < 0:
                    problemas["Teses próprias com perda teórica"] += 1
                if acao == "aprovações" and e["r"] < 0:
                    problemas["Aprovações com perda teórica"] += 1
                if acao == "vetos" and e["r"] > 0:
                    problemas["Vetos com ganho teórico a investigar"] += 1
        longo = []
        recomendacao = "Amostra insuficiente para sugerir mudança. " + orientacao
        for chave, casos in sorted(historico.items(), key=lambda x: -len(x[1])):
            realizados = [(dia, e["r"]) for dia, e in casos if e["estado"] in LIQUIDADOS]
            n = len(realizados)
            if n < 30 or n / len(casos) < 0.7 or len({dia for dia, _ in realizados}) < 5:
                continue
            retorno = fmean(valor for _, valor in realizados)
            acao, versao, classe, regime, padrao, horas = chave
            segmento = f"{classe} · {regime} · {padrao} · {horas} BRT"
            longo.append(
                f"{acao.capitalize()} · {segmento} · v{versao} · {n}/{len(casos)} · média {retorno:+.2f}R"
            )
            if len(longo) == 1:
                recomendacao = (
                    f"Compare outra janela cronológica em {segmento}. Preserve os limites da mesa."
                )
            if (acao == "vetos" and retorno > 0) or (acao != "vetos" and retorno < 0):
                recomendacao = f"Revise {acao} em {segmento} no laboratório. " + orientacao
            if len(longo) >= 4:
                break
        recente = list(curto)
        if ultima:
            recente.insert(0, ultima)
        memorias[papel] = dict(
            curto=recente,
            longo=longo,
            erros=[f"{rotulo} · {n}" for rotulo, n in problemas.most_common(4)],
            recomendacao=recomendacao,
            propostas=contagens["propostas"],
            votos=contagens["aprovações"] + contagens["vetos"],
            vetos=contagens["vetos"],
        )
    return memorias


def _desempenho(registros, memorias):
    """Resultados das teses próprias, vetos únicos e pares de votos sobre os mesmos fatos."""
    previsoes = []
    pares = {}
    retornos = defaultdict(list)
    eventos = defaultdict(Counter)
    contextos = defaultdict(lambda: defaultdict(list))
    for fim, _rodada, p, e in registros:
        if e["categoria"] not in ("Aprovada", "Mérito") or e["estado"] in ("pendente", "invalido"):
            continue
        autor = e["autor"]
        local = datetime.fromtimestamp(fim, BR)
        contextos[autor][_contexto(e, local)].append((local.date(), e.get("r")))
        if e["estado"] not in LIQUIDADOS:
            continue
        q = p.get("quantitativo_final") or p.get("quantitativo") or {}
        taxa = q.get("taxa_alvo_pct")
        if q.get("suficiente") and type(taxa) in (int, float):
            previsoes.append((taxa / 100, e["estado"] == "alvo"))
        r = e["r"]
        retornos[autor].append(r)
        decisoes = {}
        for v in p.get("votos", []):
            agente = v["agente"]
            decisao = decisoes[agente] = v["decisao"]
            if v.get("mudou") is True:
                eventos[agente]["mudancas"] += 1
            if decisao == "vetar" and e["placar"] == "4/5":
                eventos[agente]["vetos_decisivos"] += 1
                eventos[agente]["perdas_evitadas"] += r < 0
        erros = set()
        for a, b in combinations(sorted(decisoes), 2):
            item = pares.setdefault((a, b), dict(agentes=[a, b], n=0, acordos=0, erros_comuns=0))
            item["n"] += 1
            if decisoes[a] == decisoes[b]:
                item["acordos"] += 1
                if (decisoes[a] == "aprovar" and r < 0) or (decisoes[a] == "vetar" and r > 0):
                    item["erros_comuns"] += 1
                    erros.update([a, b])
        for papel in erros:
            eventos[papel]["erros_comuns"] += 1
    for agente, m in memorias.items():
        valores = retornos[agente]
        n = len(valores)
        ordenados = []
        for grupo, casos in contextos[agente].items():
            completos = [x for x in casos if x[1] is not None]
            if (
                len(completos) >= 30
                and len(completos) / len(casos) >= 0.7
                and len({x[0] for x in completos}) >= 5
            ):
                ordenados.append((fmean(x[1] for x in completos), " · ".join(grupo)))
        ordenados.sort()
        m["desempenho"] = dict(
            n=n,
            acerto_pct=round(100 * sum(r > 0 for r in valores) / n, 2) if n else None,
            expectativa_r=round(fmean(valores), 4) if n else None,
            melhor=ordenados[-1][1] if len(ordenados) > 1 else None,
            pior=ordenados[0][1] if len(ordenados) > 1 else None,
            **{
                k: eventos[agente][k]
                for k in ("erros_comuns", "vetos_decisivos", "perdas_evitadas", "mudancas")
            },
        )
    return list(pares.values()), calibrar(previsoes)


def observar_triagem(rodadas, corte):
    """Mede só deslocamento após a triagem, sem presumir direção ou entrada executada."""
    grupos = defaultdict(Counter)
    pendentes = defaultdict(list)
    for fim, r in rodadas:
        inicio = instante(r.get("inicio"))
        cfg = r.get("politica", {})
        if not inicio or not cfg or fim > corte:
            continue
        for s, d in r.get("mercado", {}).items():
            if s in pendentes:
                ts = instante(d.get("instante"))
                ate = instante(d.get("fim_5m"))
                if ts and ate and ate <= min(fim, ts) and not d.get("divergencia"):
                    serie = {
                        int(ate) - 300 * i: b for i, b in enumerate(reversed(d.get("serie_5m", [])))
                    }
                    restantes = []
                    for grupo, eventos, piso in pendentes[s]:
                        if ate < eventos[-1]:
                            restantes.append((grupo, eventos, piso))
                            continue
                        if all(
                            t in serie and len(serie[t]) >= 4 and 0 < serie[t][2] <= serie[t][1]
                            for t in eventos
                        ):
                            referencia = serie[eventos[0]][0]
                            if referencia > 0:
                                supera = any(
                                    max(serie[t][1] / referencia - 1, 1 - serie[t][2] / referencia)
                                    > piso
                                    for t in eventos
                                )
                                grupo["observados"] += 1
                                grupo["superaram"] += int(supera)
                    pendentes[s] = restantes
            leitura = d.get("leitura") or {}
            v = d.get("viabilidade") or {}
            piso = v.get("piso_pct")
            if (
                not d.get("valido")
                or not leitura.get("posicao_final")
                or not piso
                or v.get("horizonte_min", 0) < 5
            ):
                continue
            grupo = grupos[(r["versao"], d["classe"], bool(d["selecionado"]))]
            grupo["total"] += 1
            ultima = inicio + 60 * v["horizonte_min"]
            if corte < ultima:
                grupo["pendentes"] += 1
                continue
            eventos = range(ceil(inicio / 300) * 300 + 300, int(ultima) + 1, 300)
            if eventos:
                pendentes[s].append((grupo, eventos, piso / 100))
    return [
        dict(
            versao=k[0],
            classe=k[1],
            selecionado=k[2],
            total=g["total"],
            observados=g["observados"],
            pendentes=g["pendentes"],
            superaram=g["superaram"],
            cobertura_pct=round(100 * g["observados"] / (g["total"] - g["pendentes"]), 1)
            if g["total"] > g["pendentes"]
            else None,
        )
        for k, g in grupos.items()
    ]


def revisar(hist, recuperar=None, agora=None):
    """Reconstrói estudos congelados e memória até o relógio solicitado.

    Somente o campo derivado estudos é atualizado nas simulações. recuperar é
    uma função opcional de leitura, com intervalo [início, fim) em datetime UTC.
    """
    corte = instante(datetime.now(UTC) if agora is None else agora)
    if not corte:
        raise ValueError("O relógio do professor precisa de fuso horário.")
    vistos, rodadas = set(), []
    for r in hist:
        if r.get("modo") not in ("simulacao", "coleta"):
            continue
        t = instante(r.get("fim"))
        if not t or t > corte:
            continue
        ident = r.get("id") or (r["modo"], t)
        if ident not in vistos:
            vistos.add(ident)
            rodadas.append((t, r))
    rodadas.sort(key=lambda par: par[0])
    registros = _carteira(rodadas, corte, recuperar)
    estudos = [e for _, _, _, e in registros]
    estados = Counter(e["estado"] for e in estudos)
    total = len(estudos)
    concluidos = sum(estados[k] for k in LIQUIDADOS)
    vencidos = total - estados["pendente"]
    ultima = None
    if rodadas and corte - rodadas[-1][0] <= 86400:
        t, r = rodadas[-1]
        dados = r.get("mercado", {})
        validos = sum(bool(d.get("valido")) for d in dados.values())
        if dados:
            ultima = f"{datetime.fromtimestamp(t, BR):%d/%m %H:%M} BRT · última coleta · {validos}/{len(dados)} válidos"
    memorias = _memorias(registros, ultima, corte)
    pares, calibracao = _desempenho(registros, memorias)
    vieses = [
        "Abertura do próximo minuto completo para entrada imediata. As velas não comprovam execução.",
        "A média em R considera entradas com desfecho. A cobertura inclui casos em que não houve entrada.",
        "Os votos não isolam causalidade. O mesmo mercado pode afetar várias hipóteses.",
        "O laboratório soma resultados unitários na mesma seleção disponível, sem composição da carteira.",
        "Desempenho individual usa teses próprias com desfecho avaliável. Veto decisivo exige 4/5 e nenhum outro impedimento. Erros comuns são aprovações com perda ou vetos de mérito com ganho, a investigar.",
        "Calibração de alvo em entradas com desfecho e amostra anterior suficiente. As políticas e os regimes podem mudar entre períodos.",
    ]
    if estados["ambiguo"] + estados["lacuna"] + estados["sem_volume"]:
        vieses.append(
            "Há janelas incompletas ou sequência de toques indefinida. Essas teses ficam fora das médias."
        )
    recomendacoes = []
    if total == 0:
        recomendacoes.append(
            "Ainda não há teses de simulação. Registre uma rodada para iniciar o acompanhamento."
        )
    elif estados["pendente"]:
        recomendacoes.append(
            "Volte a consultar após o prazo das teses pendentes para completar o estudo."
        )
    if estados["lacuna"]:
        recomendacoes.append(
            "Verifique a cobertura de velas de um minuto antes de comparar as estratégias."
        )
    for agente, memoria in memorias.items():
        if memoria["longo"]:
            recomendacoes.append(f"{agente.capitalize()} · {memoria['recomendacao']}")
    if total and not any(m["longo"] for m in memorias.values()):
        recomendacoes.append(
            "Acumule 30 resultados no mesmo contexto, em pelo menos cinco dias, antes de testar ajustes."
        )
    evolucao5 = memoria5.evoluir(rodadas, registros, memorias, corte)
    if not total and evolucao5["abstencoes"]:
        recomendacoes[0] = (
            "Os autores se abstiveram. Revise os impedimentos e as leituras incertas."
        )
    return dict(
        evolucao5=evolucao5,
        pares=pares,
        calibracao=calibracao,
        total=total,
        conclusivos=concluidos,
        cobertura_pct=round(100 * (concluidos + estados["sem_entrada"]) / vencidos, 2)
        if vencidos
        else None,
        estados=dict(estados),
        memorias=memorias,
        grupos=_grupos(estudos),
        laboratorio=_laboratorio(registros),
        triagem=observar_triagem(rodadas, corte),
        vieses=vieses,
        recomendacoes=recomendacoes,
    )
