"""Professor V5. Diagnósticos independentes, abstenções e validação temporal.

Recebe apenas rodadas disponíveis no corte do Professor. Não interpreta lucro
de uma abstenção, não reabre decisões antigas e nunca altera as políticas.
"""

from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from math import ceil
from statistics import fmean

from quantitativo import instante, velas_fechadas

BR = timezone(timedelta(hours=-3))
NOMES = {
    "scout": "Escoute",
    "macro": "Macro",
    "noticias": "Notícias",
    "tecnico": "Técnico",
    "sentimento": "Sentimento",
    "risco": "Risco",
    "auditor": "Auditor",
    "advogado": "Advogado do Diabo",
    "quantitativo": "Quantitativo",
    "professor": "Professor",
}
AUTORES = tuple(NOMES)[:6]
LIQUIDADOS = {"alvo", "stop", "prazo"}
CONHECIDOS = LIQUIDADOS | {"sem_entrada"}
DIRECOES = {"alta", "baixa", "incerto", "lateral"}
ACOES = {
    "scout": "Verifique espaço líquido até a barreira antes de investigar aceleração.",
    "macro": "Confira a agenda do país, o fuso e a transmissão dos juros ao instrumento.",
    "noticias": "Localize o original e contraste o movimento com pares após a divulgação.",
    "tecnico": "Confira a ordem dos toques e a continuidade das velas de confirmação.",
    "sentimento": "Distinga repetição de interesse e confronte posicionamento com fluxo.",
    "risco": "Reavalie a pior entrada, o custo máximo tolerável e o risco comum.",
    "auditor": "Revalide as provas rápidas no fim da rodada e confira a origem comum.",
    "advogado": "Exija uma hipótese rival mensurável, uma observação e o prazo do teste.",
    "quantitativo": "Separe os casos semelhantes dos que permitem verificar a execução.",
    "professor": "Reserve datas futuras e compare apenas pares com a mesma regra de entrada.",
}
MOTIVOS = (
    (
        "Custo ou espaço",
        ("custo", "espaço", "resistência", "2r", "retorno/risco", "retorno líquido"),
    ),
    ("Liquidez ou execução", ("liquidez", "spread", "executáve", "reteste", "rompimento")),
    ("Calendário ou regime", ("agenda", "regime", "juro", "macro", "calendário")),
    ("Fonte ou catalisador", ("fonte", "primári", "divulgação", "notícia", "catalisador")),
    ("Fluxo ou posicionamento", ("fluxo", "posicionamento", "agressão", "financiamento")),
    ("Cobertura ou tempo", ("dado", "histórico", "amostra", "defas", "evidência", "vencid")),
)


def _motivo(tese):
    texto = str(tese)[:900].casefold()
    return next(
        (nome for nome, partes in MOTIVOS if any(p in texto for p in partes)), "Outro motivo"
    )


def _quantidade(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


def _dia(t):
    return datetime.fromtimestamp(t, BR).date().isoformat()


def _media(valores):
    return round(fmean(valores), 5) if valores else None


def _pct(n, total):
    return round(100 * n / total, 2) if total else None


def _direcao(rodadas, recusas, corte):
    """Apenas movimento pós-abstenção. Nunca atribui execução ou retorno em R.

    Usa a primeira publicação disponível de cada barra posterior. Janela fixa
    de 30 minutos a partir da próxima abertura inteira de cinco minutos.
    """
    contagens = defaultdict(Counter)
    necessidades = defaultdict(set)
    medir = []
    proxima = {}
    for fim, papel, simbolo, leitura, d in recusas:
        if leitura not in ("alta", "baixa") or not d.get("valido") or d.get("divergencia"):
            continue
        inicio = ceil(fim / 300) * 300
        ate = inicio + 1800
        chave = (simbolo, d.get("fonte"), d.get("moeda"))
        limite = instante(d.get("fim_sessao"))
        if (limite and ate > limite) or inicio < proxima.get((papel, chave), 0):
            continue
        proxima[papel, chave] = ate
        c = contagens[papel]
        c["direcionais"] += 1
        if ate > corte:
            c["pendentes"] += 1
            continue
        tempos = range(inicio, ate, 300)
        necessidades[chave].update(tempos)
        medir.append((c, chave, tempos, leitura))
    if not medir:
        return contagens
    base = defaultdict(dict)
    for fim, r in rodadas:
        for simbolo, d in r.get("mercado", {}).items():
            chave = (simbolo, d.get("fonte"), d.get("moeda"))
            if (
                not necessidades.get(chave)
                or d.get("divergencia")
                or d.get("simbolo", simbolo) != simbolo
            ):
                continue
            fecho = instante(d.get("fim_5m"))
            ts = instante(d.get("instante"))
            if not fecho or not ts or fecho % 300 or fecho > min(ts, fim):
                continue
            linhas = []
            for i, b in enumerate(reversed(d.get("serie_5m") or []), 1):
                t = int(fecho) - 300 * i
                if t in necessidades[chave] and isinstance(b, (list, tuple)):
                    linhas.append([t, *b])
            barras = velas_fechadas(linhas, 300, fecho)
            base[chave].update(barras)
            necessidades[chave].difference_update(barras)
    for c, chave, tempos, leitura in medir:
        serie = base[chave]
        if not all(t in serie for t in tempos):
            c["lacunas"] += 1
            continue
        delta = serie[tempos[-1]][3] - serie[tempos[0]][0]
        c["observadas"] += 1
        c["mesmo_sentido"] += int(delta > 0 if leitura == "alta" else delta < 0)
    return contagens


def _leituras(rodadas, corte):
    por_papel = defaultdict(Counter)
    motivos = defaultdict(Counter)
    recusas = []
    contagens = Counter()
    versoes = defaultdict(list)
    for fim, r in rodadas:
        if r["modo"] != "simulacao":
            continue
        versoes[r.get("versao") or "—"].append(fim)
        contagens["simulacoes"] += 1
        propostas = r.get("propostas", [])
        if not any(p.get("simbolo") for p in propostas):
            contagens["sem_tese"] += 1
        diagnosticos = r.get("diagnosticos") or {}
        mercado = r.get("mercado") or {}
        for p in propostas:
            papel = p.get("autor")
            if papel not in AUTORES:
                continue
            c = por_papel[papel]
            leituras = {}
            for s, l in (diagnosticos.get(papel) or {}).items():
                if s in mercado and l.get("simbolo", s) == s and l.get("leitura") in DIRECOES:
                    leituras[s] = l["leitura"]
            c.update(leituras.values())
            c["leituras"] += len(leituras)
            if p.get("simbolo"):
                continue
            # A falta de um processo ou de candidatos não é escolha do autor.
            if p.get("tese") == "Autor indisponível.":
                c["falhas"] += 1
            elif leituras:
                c["abstencoes"] += 1
                motivos[papel][_motivo(p.get("tese", ""))] += 1
                recusas.extend((fim, papel, s, l, mercado[s]) for s, l in leituras.items())
            elif diagnosticos or any(d.get("selecionado") for d in mercado.values()):
                c["sem_leitura"] += 1
    direcoes = _direcao(rodadas, recusas, corte)
    for papel, contagem in direcoes.items():
        por_papel[papel].update(contagem)
    return por_papel, motivos, contagens, versoes


def _quatro(registros):
    ultimos = deque(maxlen=16)
    retornos = []
    contagem = Counter()
    por_agente = defaultdict(Counter)
    for fim, _, p, e in registros:
        if e["placar"] != "4/5":
            continue
        contagem["total"] += 1
        if e["categoria"] != "Mérito":
            continue
        veto = next((v for v in p["votos"] if v.get("decisao") == "vetar"), None)
        if not veto or veto.get("categoria") not in ("merito", None, ""):
            continue
        agente = veto["agente"]
        c = por_agente[agente]
        contagem["so_merito"] += 1
        estado = e["estado"]
        r = None
        if estado in LIQUIDADOS:
            r = e["r"]
            retornos.append(r)
            c["com_desfecho"] += 1
            c["com_ganho"] += r > 0
            c["com_perda"] += r < 0
        elif estado == "pendente":
            contagem["pendentes"] += 1
        elif estado == "sem_entrada":
            contagem["sem_entrada"] += 1
        else:
            contagem["inconclusivos"] += 1
        ultimos.appendleft(
            dict(simbolo=e["simbolo"], agente=agente, estado=estado, r=r, data=_dia(fim))
        )
    resumo = dict(
        total=contagem["total"],
        so_merito=contagem["so_merito"],
        outros_bloqueios=contagem["total"] - contagem["so_merito"],
        conclusivos=len(retornos),
        positivos=sum(r > 0 for r in retornos),
        negativos=sum(r < 0 for r in retornos),
        neutros=sum(r == 0 for r in retornos),
        pendentes=contagem["pendentes"],
        inconclusivos=contagem["inconclusivos"],
        sem_entrada=contagem["sem_entrada"],
        media_r=_media(retornos),
        ultimos=list(ultimos),
    )
    return resumo, por_agente


def _resumo_versoes(versoes, registros):
    por_versao = defaultdict(list)
    for _, r, _, e in registros:
        por_versao[r.get("versao") or "—"].append(e)
    linhas = []
    for versao, instantes in versoes.items():
        estudos = por_versao[versao]
        aprovadas = [e for e in estudos if e["principal"]]
        vencidas = [e for e in aprovadas if e["estado"] != "pendente"]
        resultados = [e["r"] for e in vencidas if e["estado"] in LIQUIDADOS]
        linhas.append(
            dict(
                versao=versao,
                inicio=_dia(instantes[0]),
                fim=_dia(instantes[-1]),
                dias=len(set(map(_dia, instantes))),
                simulacoes=len(instantes),
                teses=len(estudos),
                aprovadas=len(aprovadas),
                n=len(resultados),
                media_r=_media(resultados),
                cobertura_pct=_pct(sum(e["estado"] in CONHECIDOS for e in vencidas), len(vencidas)),
            )
        )
    return sorted(linhas, key=lambda v: v["fim"], reverse=True)


def _validar(registros):
    """A/B por versão, usando os cinco primeiros dias elegíveis como referência fixa.

    Só comparar a mesma operação com regra e custos iguais. As versões já
    existiam na decisão original. A unidade é o plano, sem compor a carteira.
    """
    grupos = defaultdict(list)
    for fim, r, p, e in registros:
        if e["experimental"] is None:
            continue
        chave = r["versao"], r["lab"]["versao"]
        grupos[chave].append((fim, p, e))
    saida = []
    for (a, b), itens in grupos.items():
        datas = sorted({_dia(t) for t, _, _ in itens})
        depois = datas[5:]
        resumo = Counter()
        ate = {}
        por_dia = defaultdict(list)
        diferencas = []
        estresse = []
        for fim, p, e in itens:
            dia = _dia(fim)
            if not depois or dia < depois[0] or e["principal"] == e["experimental"]:
                continue
            validade = instante(p.get("validade"))
            if not validade or validade <= fim or _dia(validade) != dia:
                resumo["sem_janela"] += 1
                continue
            if ate.get(e["simbolo"], 0) > fim:
                resumo["sobrepostas"] += 1
                continue
            ate[e["simbolo"]] = validade
            if e["estado"] == "pendente":
                resumo["pendentes"] += 1
                continue
            resumo["vencidas"] += 1
            if e["estado"] not in CONHECIDOS:
                continue
            resumo["observadas"] += 1
            if e["estado"] == "sem_entrada":
                resumo["sem_entrada"] += 1
                continue
            delta = e["r"] if e["experimental"] else -e["r"]
            diferencas.append(delta)
            por_dia[dia].append(delta)
            # Mesmo risco inicial, custo de ida e volta 50% maior, sem mudar o gatilho.
            if e.get("preco_entrada"):
                risco = abs(p["entrada"] - p["stop"]) + p["entrada"] * p["custo_bps"] / 10000
                choque = e["preco_entrada"] * p["custo_bps"] / 20000 / risco
                estresse.append(delta - choque if e["experimental"] else delta + choque)
        n = len(diferencas)
        cobertura = _pct(resumo["observadas"], resumo["vencidas"])
        suficiente = n >= 30 and len(por_dia) >= 5 and n >= 0.7 * resumo["vencidas"]
        # Sensibilidade à exclusão de um só dia. Evitar tratar ativos
        # correlacionados no mesmo pregão como observações independentes.
        dias = [fmean(v) for v in por_dia.values()]
        soma = sum(dias)
        sem_dia = [(soma - m) / (len(dias) - 1) for m in dias] if suficiente else []
        if not depois:
            conclusao = "Os primeiros cinco dias com pares formam a referência. A validação começa no sexto."
        elif not suficiente:
            conclusao = "Amostra insuficiente. São necessários 30 desfechos divergentes em cinco dias posteriores e 70% de cobertura com entrada."
        elif min(sem_dia) <= 0 <= max(sem_dia):
            conclusao = (
                "O sinal da diferença depende de um único dia ou é nulo. Preserve a referência."
            )
        elif len(estresse) == n and fmean(estresse) * fmean(diferencas) <= 0:
            conclusao = (
                "O sinal da diferença não se sustenta sob estresse de custo. Preserve a referência."
            )
        else:
            conclusao = "Comparação exploratória. Verifique a estabilidade por dia e custos antes de qualquer alteração."
        saida.append(
            dict(
                principal=a,
                experimental=b,
                desenvolvimento=min(5, len(datas)),
                validacao=len(depois),
                inicio_validacao=depois[0] if depois else None,
                fim=datas[-1],
                divergencias=n,
                dias_com_desfecho=len(por_dia),
                delta_r=_media(diferencas),
                media_diaria_r=_media(dias),
                delta_estresse_r=_media(estresse) if len(estresse) == n else None,
                sem_um_dia_r=[round(min(sem_dia), 5), round(max(sem_dia), 5)] if sem_dia else None,
                dias_positivos=sum(fmean(v) > 0 for v in por_dia.values()),
                cobertura_pct=cobertura,
                com_entrada_pct=_pct(n, resumo["vencidas"]),
                pendentes=resumo["pendentes"],
                sobrepostas=resumo["sobrepostas"],
                sem_entrada=resumo["sem_entrada"],
                sem_janela=resumo["sem_janela"],
                inconclusivas=resumo["vencidas"] - resumo["observadas"],
                suficiente=suficiente,
                conclusao=conclusao,
            )
        )
    return sorted(saida, key=lambda x: x["fim"], reverse=True)


def evoluir(rodadas, registros, memorias, corte):
    """Enriquece somente o objeto derivado. Nunca encaminha o texto livre da mesa."""
    papeis, motivos, totais, versoes = _leituras(rodadas, corte)
    quatro, veto_por_papel = _quatro(registros)
    validacao = _validar(registros)
    motivos_gerais = Counter()
    for causas in motivos.values():
        motivos_gerais.update(causas)
    categorias = Counter(e["categoria"] for _, _, _, e in registros)
    auditorias = resolvidas = perguntas = positivas = historicos = suficientes = 0
    for _, _, p, _ in registros:
        if p.get("auditoria"):
            auditorias += 1
            positivas += p["auditoria"].get("ok") is True
        if (p.get("contestacao") or {}).get("pergunta"):
            perguntas += 1
            resolvidas += p["contestacao"].get("resolvida") is True
        q = p.get("quantitativo_final") or p.get("quantitativo")
        if q:
            historicos += 1
            suficientes += q.get("suficiente") is True
    fechados = sum(e["estado"] in LIQUIDADOS for _, _, _, e in registros)
    aux = {
        "auditor": (auditorias, positivas, "pareceres finais favoráveis"),
        "advogado": (perguntas, resolvidas, "contestações resolvidas"),
        "quantitativo": (historicos, suficientes, "estudos com amostra suficiente"),
        "professor": (len(registros), fechados, "planos com desfecho"),
    }
    agentes = []
    for papel, nome in NOMES.items():
        c = papeis[papel]
        m = memorias.setdefault(
            papel,
            dict(
                curto=[],
                longo=[],
                erros=[],
                propostas=0,
                votos=0,
                vetos=0,
                recomendacao=ACOES[papel],
            ),
        )
        if papel in aux:
            total, n, rotulo = aux[papel]
            indicador = f"{n}/{total} {rotulo}" if total else "Sem casos para avaliar"
            diagnostico = "Acompanhamento da função auxiliar. Não participa da votação."
            if papel == "professor":
                diagnostico = (
                    _quantidade(totais["simulacoes"], "simulação", "simulações")
                    + f" · {totais['sem_tese']} sem tese. Revisão manual das políticas."
                )
        else:
            indicador = (
                _quantidade(c["abstencoes"], "abstenção", "abstenções")
                + " · "
                + _quantidade(m["propostas"], "proposta", "propostas")
            )
            if c["leituras"]:
                diagnostico = (
                    _quantidade(c["incerto"], "leitura incerta", "leituras incertas")
                    + f" em {c['leituras']}."
                )
                if motivos[papel]:
                    diagnostico += (
                        " Indício de abstenção por "
                        + motivos[papel].most_common(1)[0][0].lower()
                        + "."
                    )
            elif c["falhas"]:
                diagnostico = "Sessão indisponível. Sem avaliação de mérito."
            else:
                diagnostico = "Sem diagnóstico independente registrado."
        proxima = ACOES[papel]
        if c["falhas"] or c["sem_leitura"]:
            proxima += " Confira a integridade das sessões antes de comparar resultados."
        elif c["leituras"] and c["incerto"] * 2 >= c["leituras"]:
            proxima += " Identifique a medida que falta para distinguir as duas hipóteses."
        elif veto_por_papel[papel]["com_desfecho"]:
            proxima += " Releia os vetos únicos de mérito com benefício e perda teóricos."
        if papel == "professor" and not registros:
            proxima = "Acompanhe as abstenções com janelas completas. Evite estimar ganho sem um plano definido."
        dados = dict(
            leituras=c["leituras"],
            incertas=c["incerto"],
            abstencoes=c["abstencoes"],
            falhas=c["falhas"],
            sem_leitura=c["sem_leitura"],
            diagnostico=diagnostico,
            proxima=proxima,
            indicador=indicador,
            por_motivo=dict(motivos[papel]),
            vetos_unicos=dict(veto_por_papel[papel]),
            apos_abstencao={
                k: c[k]
                for k in ("direcionais", "observadas", "mesmo_sentido", "pendentes", "lacunas")
            },
        )
        if papel in aux:
            m["curto"] = [indicador]
            m["recomendacao"] = proxima
        m["observacao5"] = dados
        agentes.append(
            dict(
                id=papel,
                nome=nome,
                propostas=m["propostas"],
                votos=m["votos"],
                vetos=m["vetos"],
                **dados,
            )
        )
    proximo = "Registre uma simulação manual para iniciar os diagnósticos."
    if totais["simulacoes"]:
        proximo = "Compare os impedimentos antes de ajustar os critérios. A abstenção não é uma operação perdida."
    if registros:
        proximo = "Acompanhe as janelas pendentes em coletas futuras e examine os vetos únicos sem alterar a política."
    if any(x["suficiente"] for x in validacao):
        proximo = "Compare o resultado por dia com a média por plano. Confirme a hipótese em outro período."
    return dict(
        simulacoes=totais["simulacoes"],
        sem_tese=totais["sem_tese"],
        teses=len(registros),
        leituras=sum(x["leituras"] for x in agentes),
        abstencoes=sum(x["abstencoes"] for x in agentes),
        falhas=sum(x["falhas"] for x in agentes),
        motivos=dict(categorias),
        abstencoes_por_motivo=dict(motivos_gerais),
        agentes=agentes,
        quatro=quatro,
        versoes=_resumo_versoes(versoes, registros),
        validacao=validacao,
        proximo=proximo,
        metodo="Os temas das abstenções são indícios por palavras-chave. A direção é observada por seis velas completas de cinco minutos após a decisão, sem simular entrada. No grupo 4/5, só o veto único de mérito sem bloqueio adicional entra na comparação. O teste por versão reserva os primeiros cinco dias de Brasília e mede a média de B menos A em R nas entradas divergentes posteriores, sem sobrepor planos do mesmo ativo. Nenhuma regra é alterada automaticamente.",
    )
