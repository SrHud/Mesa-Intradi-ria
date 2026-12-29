"""Inicie manualmente com Iniciar.cmd ou python -B mesa.py."""

import argparse
import gzip
import json
import os
import secrets
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import analistas
import atualidade7
import inteligencia7
import mt5xp
import repositorio7
import operacao6
import estrategia6
import laboratorio6
import professor6
import fluxo4
import integracao4
import evidencia5
import social5
import series5
import cobertura4
import observacao4
import andamento
import aprendizado
import cotacoes
import fontes
import motor as m
import politicas
import quantitativo
import radar
import sentimento as complemento
from painel import renderizar


def agora():
    return datetime.now(UTC)


def salvar(arquivo, conteudo):
    arquivo.parent.mkdir(exist_ok=True, parents=True)
    fd, temp = tempfile.mkstemp(prefix=".gravando-", dir=arquivo.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(conteudo)
        os.replace(temp, arquivo)
    finally:
        Path(temp).unlink(missing_ok=True)


def gravar_json(arquivo, dados):
    salvar(arquivo, json.dumps(dados, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


@contextmanager
def exclusivo(raiz):
    """Trava liberada pelo sistema até em caso de interrupção."""
    with (raiz / "historico" / ".controle").open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError(
                "Não foi possível iniciar. Confira se outra rodada está aberta."
            ) from None
        yield


def historico(raiz):
    """Os JSON originais são imutáveis. O índice derivado guarda os estudos reconstituíveis."""
    hist = []
    arquivo = raiz / "historico" / "estudos.cache"
    cache = {}
    if arquivo.is_file():
        try:
            cache = json.loads(arquivo.read_text(encoding="utf8"))
            if not isinstance(cache, dict) or not all(
                isinstance(v, list) and all(isinstance(e, dict) and "id" in e for e in v)
                for v in cache.values()
            ):
                cache = {}
        except (ValueError, OSError):
            cache = {}
    for arquivo in sorted((raiz / "historico").glob("*.json")):
        r = json.loads(arquivo.read_text(encoding="utf8"))
        if (
            r["modo"] not in ("simulacao", "coleta")
            or not m.hora(r.get("fim"))
            or r["id"] != arquivo.stem
        ):
            raise RuntimeError("Histórico inválido. Não é possível verificar as reservas do dia.")
        r["estudos"] = cache.get(r["id"], [])
        hist.append(r)
    recuperar_series(hist, raiz)
    return hist


def recuperar_series(hist, raiz):
    """Só reabre arquivos de barras relevantes a hipóteses ainda não resolvidas."""
    pendentes = {}
    for r in hist:
        fim = m.hora(r["fim"])
        pendentes = {s: t for s, t in pendentes.items() if t >= fim}
        if pendentes and r.get("sha256_series") and pendentes.keys() & r["mercado"].keys():
            arq = raiz / "historico" / (r["id"] + ".series.gz")
            dados = arq.read_bytes()
            if sha256(dados).hexdigest() != r["sha256_series"]:
                raise ValueError("O arquivo de séries não corresponde à rodada registrada.")
            for s, barras in json.loads(gzip.decompress(dados)).items():
                if s in pendentes and s in r["mercado"]:
                    r["mercado"][s]["historico_1m"] = barras.get("historico_1m", [])
        fechados = {
            e["id"]
            for e in r["estudos"]
            if e.get("estado") in aprendizado.FECHADOS
            and e.get("versao_estudo") == aprendizado.VERSAO_ESTUDO
        }
        for p in r["propostas"]:
            if p["simbolo"] and p["id"] not in fechados:
                pendentes[p["simbolo"]] = m.hora(p["validade"]) + timedelta(days=1)


def compacto(d):
    return {k: v for k, v in d.items() if k not in {"historico_1m", "historico_5m", "fontes_radar"}}


def extrato(hist, professor):
    # A memória considera todo o arquivo, a tela abrange as 40 rodadas recentes.
    resumos = []
    for r in hist[-40:]:
        resumo = {k: v for k, v in r.items() if k not in ("etapas", "mercado")}
        resumo["mercado"] = {s: compacto(d) for s, d in r["mercado"].items()}
        resumos.append(resumo)
    return resumos, professor


def atualizar_estudos(hist, raiz, consultar=False):
    corte = agora()

    def buscar(s, inicio, fim):
        if fim > corte or (corte - fim).days >= 7:
            return []
        return radar.recuperar(s, inicio, fim)

    prof = aprendizado.revisar(hist, buscar if consultar else None, corte)
    prof["professor6"] = professor6.revisar(hist, raiz)
    gravar_json(
        raiz / "historico" / "estudos.cache",
        {r["id"]: r["estudos"] for r in hist if r.get("estudos")},
    )
    return prof


def registrar(raiz, r):
    serie = {
        s: {k: v for k, v in d.items() if k in ("historico_1m", "historico_5m", "fontes_radar")}
        for s, d in r["mercado"].items()
        if d.get("historico_5m") or d.get("historico_1m")
    }
    arq = raiz / "historico" / (r["id"] + ".json")
    if arq.exists():
        raise RuntimeError("Identificador de rodada já existente.")
    saida = {**r, "mercado": {s: compacto(d) for s, d in r["mercado"].items()}}
    if serie:
        dados = gzip.compress(analistas.codificar(serie).encode(), compresslevel=3, mtime=0)
        arquivo = arq.with_suffix(".series.gz")
        arquivo.write_bytes(dados)
        saida["arquivo_series"] = arquivo.name
        saida["sha256_series"] = sha256(dados).hexdigest()
    gravar_json(arq, saida)
    if serie:
        r.update(arquivo_series=arquivo.name, sha256_series=saida["sha256_series"])


def candidatos(mercado, maximo, acompanhar=()):
    def prioridade(s):
        return (not operacao6.dupla(mercado[s]), s not in acompanhar)

    ordenados = sorted(
        (s for s, d in mercado.items() if d["valido"]),
        key=lambda s: (prioridade(s), -mercado[s].get("score", 0), s),
    )
    # Reserve uma primeira vaga por mercado, inclusive os indicativos já
    # elegíveis. Nas demais, intercale praças de mesma qualidade e prioridade.
    classes = {}
    for s in ordenados:
        classes.setdefault(mercado[s].get("proxy") or mercado[s]["classe"], s)
    restantes = operacao6.intercalar_mercados(ordenados, mercado, prioridade)
    return list(dict.fromkeys([*classes.values(), *restantes]))[:maximo]


def atualizar_pre_selecao(dados, opcoes, cfg, avisar):
    """As primeiras cotações podem envelhecer durante uma varredura ampla."""
    expirando = [s for s in opcoes if (dados[s].get("idade_s") or 0) > cfg["idade_max_s"] * 0.30]
    if not expirando:
        return
    referencias = set(cotacoes.REFERENCIAS) | ({dados[s].get("benchmark") for s in opcoes} - {None})
    avisar(avisar.n, "Atualizando os preços mais antigos da pré-seleção e as referências")
    atual = cotacoes.coletar(sorted(set(expirando) | referencias))
    medidos = radar.medir_mercado(fluxo4.reler(atual, agora()))
    for s in medidos:
        t = m.hora(dados.get(s, {}).get("instante"))
        novo = m.hora(medidos[s].get("instante"))
        if t and novo and novo < t:
            medidos[s]["erro"] = "O horário da nova cotação retrocedeu."
    dados.update(m.checar(medidos, agora(), cfg))


def preparar(cfg, amplo, avisar, simulacao=False, lote=None, hist=()):
    marco = 14 if simulacao else 42
    fim = 23 if simulacao else 82
    avisar(7, "Consultando cotações e índices de referência", fase="Radar")
    coletor = lote.escanear if lote else radar.escanear
    bruto = coletor(amplo, progresso=andamento.fracao(avisar, 7, marco, "Cotações"))
    atualidade7.renovar_xp(bruto, [], False)
    bruto = radar.medir_mercado(fluxo4.reler(bruto, agora()))
    dados = m.checar(bruto, agora(), cfg)
    acompanhar = list(operacao6.acompanhar(hist, agora()))
    if hist:
        acompanhar.extend(
            x["simbolo"] for x in atualidade7.anteriores(hist, politicas.versoes(cfg)[0], agora())
        )
    opcoes = candidatos(dados, 2 * cfg["candidatos"], acompanhar)
    if lote:
        lote.ampliar(opcoes, dados)
    if amplo:
        atualizar_pre_selecao(dados, opcoes, cfg, avisar)
    avisar(marco, f"Pré-seleção · {len(opcoes)} instrumentos para detalhar", fase="Séries e fontes")
    # As tarefas concorrentes contribuem para o avanço proporcionalmente a seus lotes.
    parcelas = [0.0, 0.0, 0.0]
    from threading import Lock

    trava = Lock()
    tarefas = ("Séries", "Fontes", "Posicionamento")

    def monitor(k):
        def emitir(i, total, nome):
            with trava:
                parcelas[k] = i / max(total, 1)
                n = marco + int(
                    (fim - marco) * (0.65 * parcelas[0] + 0.25 * parcelas[1] + 0.1 * parcelas[2])
                )
                if n > avisar.n or i == total:
                    avisar(n, f"{tarefas[k]} · {i}/{total} · {nome}")

        return emitir

    def fluxos():
        try:
            return complemento.extras(opcoes, agora()), ""
        except Exception as exc:
            return {}, f"Indisponível ({type(exc).__name__})"
        finally:
            monitor(2)(1, 1, "Consulta encerrada")

    with ThreadPoolExecutor(max_workers=2) as pool:
        papeis_b3 = [s for s, d in dados.items() if d.get("classe") == "acao_br" and not d.get("somente_referencia")]
        eventos = pool.submit(fontes.coletar, agora(), opcoes, progresso=monitor(1), acompanhar_b3=papeis_b3)
        sentimento = pool.submit(fluxos)
        detalhes = radar.enriquecer(dados, opcoes, progresso=monitor(0))
        docs, status = eventos.result()
        medidas, erro = sentimento.result()
        if erro:
            status["Complemento de sentimento"] = erro
    for s, d in detalhes.items():
        dados[s].update(d)
    for s, extras in medidas.items():
        if s in dados:
            dados[s]["sentimento_extra"] = extras
    if lote:
        lote.juntar(dados, docs, status)
    if fluxo4._ATUAL.get():
        qtd = atualidade7.virada(dados, opcoes, agora(), avisar)
        if qtd:
            avisar(avisar.n, f"{qtd} releituras adicionais concluídas")
    fluxo4.atualizar_finalistas(dados, opcoes, agora())
    atualidade7.renovar_xp(dados, opcoes)
    avisar(fim, "Comparando oscilação, horário e custos", "quantitativo", "ativo", "Viabilidade")
    t = agora()
    dados = m.checar(dados, t, cfg)
    radar.selecionar(dados, opcoes, cfg, t)
    fontes.reacoes(docs, dados)
    t = agora()
    dados = m.checar(dados, t, cfg)
    for d in dados.values():
        d["selecionado"] = bool(d.get("selecionado") and d.get("valido"))
    n = sum(d["selecionado"] for d in dados.values())
    avisar(
        26 if simulacao else 91,
        f"{n} na triagem inicial · {len(docs)} registros de fontes",
        "quantitativo",
        "concluido",
    )
    return dados, t, docs, status, politicas.cenarios(dados, radar.contexto(dados), docs, t, cfg)


def renovar(mercado, simbolos, cfg, detalhar):
    """Revisa calendário e instrumentos em paralelo. O último relógio prevalece."""
    if not simbolos:
        return {}, agora(), {}
    referencias = {mercado[s].get("benchmark") for s in simbolos} - {None}
    nomes = sorted(set(simbolos) | referencias | set(cotacoes.REFERENCIAS))

    def derivativos():
        if not any(s.endswith("-USD") for s in simbolos):
            return {}
        try:
            resposta = radar._consulta(radar._TICKERS)
            radar._sincronizar({radar._TICKERS: resposta})
            return {s: radar._ticker(resposta, s) for s in simbolos if s.endswith("-USD")}
        except Exception:
            return {}

    with ThreadPoolExecutor(max_workers=4) as pool:
        dados_p = None if detalhar else pool.submit(derivativos)
        recortes = pool.submit(integracao4.canais, agora(), simbolos)
        eventos = pool.submit(fontes.coletar, agora(), simbolos)
        fluxo = pool.submit(complemento.extras, simbolos, agora())
        bruto = radar.medir_mercado(fluxo4.reler(cotacoes.coletar(nomes), agora()))
        novos = m.checar({s: bruto[s] for s in simbolos}, agora(), cfg)
        if detalhar:
            detalhes = radar.enriquecer(novos, simbolos)
            for s, d in detalhes.items():
                novos[s].update(d)
        if dados_p:
            for s, d in dados_p.result().items():
                if s in novos:
                    novos[s]["derivativos"] = d
        for s, d in fluxo.result().items():
            if s in novos:
                novos[s]["sentimento_extra"] = d
        docs, status = eventos.result()
        extras, estados = recortes.result()
        docs.extend(extras)
        status.update(estados)
    fluxo4.atualizar_finalistas(novos, simbolos, agora(), detalhar=detalhar)
    atualidade7.renovar_xp(novos, simbolos, detalhar)
    novos = m.checar(novos, agora(), cfg)
    for s, d in novos.items():
        if s in mercado and "social" in mercado[s]:
            d["social"] = deepcopy(mercado[s]["social"])
            if isinstance(d["social"], dict) and d["social"].pop("cruzamento5", None):
                d["social"]["uso"] = "Observação inicial, sem nova consulta social."
    if detalhar:
        radar.selecionar(novos, simbolos, cfg, agora())
    for s, d in novos.items():
        d["benchmark"] = mercado[s].get("benchmark")
        d["selecionado"] = True
    if detalhar:
        fontes.reacoes(docs, {**bruto, **novos})
    t = agora()
    novos = m.checar(novos, t, cfg)
    if detalhar:
        estrategia6.avaliar(novos, [], cfg, t)
        for s, d in novos.items():
            if d.get("valido"):
                fim = m.limite(d, t, cfg)
                d["agenda6"] = list(
                    dict.fromkeys(
                        cobertura4.lacunas(s, t, fim, status)
                        + fontes.vetos(s, t, fim, docs, status)
                    )
                )
    todas = m.checar({**bruto, **novos}, t, cfg)
    contexto = politicas.cenarios(todas, radar.contexto(todas), docs, t, cfg)
    return novos, t, dict(eventos=docs, status=status, contexto=contexto)


def serie_final(revisao, final):
    """Mede o contexto da decisão com o preço final e as últimas velas já fechadas."""
    if not final.get("valido"):
        return {}
    serie = {x[0]: x for x in revisao.get("historico_5m", [])}
    for barra in radar._historico_curto(final):
        antiga = serie.get(barra[0])
        if antiga and any(
            abs(a - b) > max(1e-7, abs(a) * 1e-5)
            for a, b in zip(antiga[1:5], barra[1:5], strict=True)
        ):
            return {}
        serie[barra[0]] = barra
    return dict(
        final,
        historico_5m=[serie[t] for t in sorted(serie)],
        historico_1m=revisao.get("historico_1m", []),
    )


def checar_eventos(teses, ctx, atual, tempo=None):
    if not atual:
        return
    if tempo:
        anteriores = dict(fim=m.iso(tempo), eventos=list(ctx.get("docs", {}).values()))
        evidencia5.jornal(atual["eventos"], [anteriores], tempo)
    ctx["status_fontes"] = {**ctx.get("status_fontes", {}), **atual["status"]}
    ctx["ambiente"] = atual["contexto"]
    ctx["docs"] = {e["id"]: e for e in atual["eventos"]}
    for p in teses:
        s = p["simbolo"]
        janela = m.hora(p["validade"])
        p["vetos"].extend(cobertura4.lacunas(s, ctx["inicio"], janela, atual["status"]))
        p["vetos"].extend(fontes.vetos(s, ctx["inicio"], janela, atual["eventos"], atual["status"]))
        for f in (
            p["fontes"]
            + p.get("contestacao", {}).get("fontes", [])
            + [f for v in p["votos"] for f in v["fontes"]]
        ):
            if f.get("documento") and f["documento"] not in ctx["docs"]:
                p["vetos"].append("Documento citado indisponível na revalidação.")


def revalidar_analogos(teses, experimentais, inicial, revisao, final, fim, cfg):
    """Uma medição por tese, mesmo corte e mesmo horizonte para os dois braços."""
    pares = {p["id"]: p for p in experimentais}
    for p in teses:
        s = p["simbolo"]
        distancia = (
            abs(p["alvo"] - p["entrada"])
            if m.numero(p.get("alvo")) and m.numero(p.get("entrada"))
            else 0
        )
        # A dependência do alcance persiste se o alvo foi extremo em qualquer
        # etapa. O campo distancia_atr foi arredondado apenas para exibição.
        extremo = any(
            m.numero(atr) and distancia / atr > cfg["alcance_atr"]
            for atr in (dados.get(s, {}).get("atr_14") for dados in (inicial, revisao, final))
        )
        if not (extremo or p.get("depende_historico") or p["quantitativo"].get("suficiente")):
            continue
        q = quantitativo.analisar(p, serie_final(revisao.get(s, {}), final.get(s, {})), fim, cfg)
        for tese in (p, pares.get(p["id"])):
            if tese is None:
                continue
            tese["quantitativo_final"] = dict(q)
            tese["alcance_exige_analogos"] = extremo


def risco_renovado(teses, dados, ctx, correlacoes, etapa):
    for p in teses:
        d = dados.get(p["simbolo"], {})
        if not d.get("valido"):
            p["vetos"].append(f"{etapa} · sem preço válido para reavaliar o risco.")
            continue
        amostra = dict(p, vetos=[])
        if etapa == "final" and "quantitativo_final" in p:
            amostra["quantitativo"] = p["quantitativo_final"]
        revisado = politicas.adaptar(amostra, d, ctx, correlacoes)
        if etapa == "final":
            q = p.get("quantitativo_final", {})
            if p.get("alcance_exige_analogos") and not all(
                estudo.get("suficiente") and m.numero(estudo.get("taxa_alvo_pct"))
                for estudo in (p["quantitativo"], q)
            ):
                motivo = "Alvo extremo sem amostra suficiente de alvos atingidos na confirmação."
                revisado.update(ok=False, motivo_alcance=motivo)
                p["vetos"].append(motivo)
            if p.get("depende_historico") and not (
                q.get("suficiente") and m.numero(q.get("expectativa_r"))
            ):
                revisado["ok"] = False
                p["vetos"].append("Evidência histórica insuficiente no horizonte restante.")
        p["risco_" + etapa] = revisado
        risco = p["risco"]
        if not revisado["ok"]:
            p["vetos"].append(f"Risco na etapa {etapa} acima dos limites ou sem confirmação.")
            risco["ok"] = False
        risco["limite_pct"] = min(risco["limite_pct"], revisado["limite_pct"])
        p["limites_execucao"]["risco_max_pct"] = risco["limite_pct"]
        risco["correlatos"] = sorted(set(risco["correlatos"]) | set(revisado["correlatos"]))


def relogio(ctx, t):
    ctx["agora"] = t
    return ctx


def votar(cli, ctx, revisao, lista, avisos, avisar):
    teses = [p for p in lista if p["simbolo"] in revisao]
    cedulas = analistas.fase(cli, ctx, revisao, avisos, lista)
    m.anexar_votos(lista, cedulas, revisao, ctx)
    if teses:
        avisar(76, "Conferindo as provas de cada voto e de cada objeção")
        analistas.conferir(cli, relogio(ctx, agora()), teses, avisos, revisao)
    if avisos or any(v["decisao"] == "ausente" for p in lista for v in p["votos"]):
        avisos.append("Matriz ou investigação incompleta. Rodada bloqueada.")
        for p in lista:
            if p["simbolo"]:
                p["vetos"].append("Rodada incompleta.")


def simular(reg, cli, ctx, selecionados, avisar):
    inicio = ctx["inicio"]
    cfg = ctx["cfg"]
    avisos = reg["avisos"]
    ids = [secrets.token_hex(6) for _ in m.PAPEIS]
    if not selecionados:
        motivo = "Nenhum ativo elegível após a triagem. IA dispensada."
        avisos.append(motivo)
        lista = m.propostas({a: m.passar(motivo) for a in m.PAPEIS}, ids, {}, inicio, cfg, ctx)
        m.anexar_votos(lista, {}, {}, ctx)
        reg["propostas"] = lista
        return
    avisar(28, "Seis leituras independentes antes do debate", "", "", "Teses")
    ctx["evento"] = andamento.paralelo(avisar, 28, 41, 6)
    if cli is None:
        cli = analistas.verificar()
    respostas = analistas.fase(cli, ctx, selecionados, avisos)
    reg["respostas_ia"] = [a for a in m.PAPEIS if a in respostas]
    ctx["diagnosticos"] = m.leituras(respostas, selecionados)
    reg["diagnosticos"] = ctx["diagnosticos"]
    lista = m.propostas(respostas, ids, selecionados, inicio, cfg, ctx)
    operacao6.reter(lista, reg, selecionados, inicio, cfg, agora())
    teses = [p for p in lista if p["simbolo"] in selecionados]
    ativos = sorted({p["simbolo"] for p in teses})
    for p in lista:
        if p["simbolo"] and p["simbolo"] not in selecionados:
            p["vetos"].append("Instrumento fora da seleção fornecida.")
    reg["propostas"] = lista
    if not any(p["simbolo"] for p in lista):
        # Não abrir outras seis sessões para avaliar apresentações vazias.
        for p in lista:
            p["votos"] = [
                dict(
                    id=p["id"],
                    agente=k,
                    decisao="sem_proposta",
                    motivo="Nenhuma ideia apresentada.",
                    fontes=[],
                    objecao="",
                )
                for k in m.PAPEIS
                if k != p["autor"]
            ]
        reg.update(
            fim=m.iso(agora()),
            independencia=m.independencia(lista),
            lab=politicas.laboratorio(lista, ctx),
        )
        numero = len(reg["respostas_ia"])
        leituras = sum(len(v) for v in reg["diagnosticos"].values())
        avisar(
            87,
            f"{numero}/6 respostas · {leituras} leituras · sem proposta para votar.",
            "",
            "",
            "Decisão",
        )
        return
    checar_eventos(
        teses,
        ctx,
        {
            "contexto": ctx["ambiente"],
            "eventos": list(ctx["docs"].values()),
            "status": reg.get("status_fontes", {}),
        },
    )
    avisar(42, "Medindo análogos e exposição comum", "quantitativo", "ativo", "Revisão")
    correlacoes = politicas.correlacionados(
        selecionados, [*ativos, *[x[0] for x in ctx["posicoes"]]]
    )
    for p in teses:
        d = selecionados[p["simbolo"]]
        p["quantitativo"] = quantitativo.analisar(p, d, inicio, cfg)
        p["risco"] = politicas.adaptar(p, d, ctx, correlacoes)
        p["limites_execucao"]["risco_max_pct"] = p["risco"]["limite_pct"]
    avisar(48, f"{len(teses)} propostas avaliadas pelo Quantitativo", "quantitativo", "concluido")
    if teses:
        ctx["evento"] = andamento.paralelo(avisar, 49, 60, len(teses) + 2)
        avisar(49, "Auditor e Advogado do Diabo examinam as teses e pedem réplicas")
        analistas.investigar(cli, relogio(ctx, agora()), teses, selecionados, avisos)
        fixado = m.iso(agora())
        for p in teses:
            if p.get("contestacao") and str(p.get("versao", "")).startswith(("6.", "7.", "8.")):
                p["contestacao"]["fixado_em"] = fixado
    avisar(61, "Renovando preços, agenda, séries e regime", "", "", "Revalidação")
    revisao, meio, dados_meio = renovar(selecionados, ativos, cfg, True)
    checar_eventos(teses, ctx, dados_meio, meio)
    ctx["base5"] = selecionados
    for p in teses:
        operacao6.conferir(p, revisao, meio, inicio, "revisão")
    correcoes = politicas.correlacionados(revisao, [*ativos, *[x[0] for x in ctx["posicoes"]]])
    risco_renovado(teses, revisao, ctx, correcoes, "revisao")
    relogio(ctx, meio)
    avisar(68, "Votos anônimos e conferência independente das provas", "", "", "Votação")
    ctx["evento"] = andamento.paralelo(
        avisar, 68, 86, (7 if teses else 6) * (2 if ctx.get("laboratorio") and teses else 1)
    )
    alternativa = None
    falhas = []
    if ctx.get("laboratorio") and teses:
        alternativa = deepcopy(lista)
        try:
            outro = politicas.variante(ctx)
        except (OSError, UnicodeError):
            outro = None
            falhas.append("Arquivo de instruções experimentais indisponível.")
    with ThreadPoolExecutor(max_workers=1) as pool:
        if alternativa and not falhas:
            tarefa = pool.submit(
                votar, cli, outro, revisao, alternativa, falhas, lambda *args: None
            )
        votar(cli, ctx, revisao, lista, avisos, avisar)
        if alternativa and not falhas:
            try:
                tarefa.result()
            except Exception as erro:
                falhas.append("Erro na comparação · " + type(erro).__name__)
    reg["independencia"] = m.independencia(lista)
    avisar(87, "Revalidando mercado, eventos e orçamento do dia", "", "", "Decisão")
    final, fim, dados_fim = renovar(selecionados, ativos, cfg, False)
    checar_eventos(teses, ctx, dados_fim, fim)
    experimentais = (
        [p for p in alternativa if p["simbolo"] in ativos] if alternativa and not falhas else []
    )
    revalidar_analogos(teses, experimentais, selecionados, revisao, final, fim, cfg)
    risco_renovado(teses, final, ctx, correcoes, "final")
    if experimentais:
        checar_eventos(experimentais, ctx, dados_fim, fim)
        risco_renovado(experimentais, final, ctx, correcoes, "final")
    fim = max(fim, agora())
    for conjunto in (teses, alternativa if alternativa and not falhas else []):
        for p in conjunto:
            if p["simbolo"] in ativos:
                operacao6.conferir(p, final, fim, inicio, "decisão")
                evidencia5.provas_finais(p, fim, final.get(p["simbolo"], {}))
    avisar(92, "Conferindo unanimidade, pendências, validade e risco conjunto")
    rel = m.decidir(lista, selecionados, revisao, final, inicio, fim, cfg, ctx["anteriores"])
    reg.update(
        relatorio=rel,
        fim=m.iso(fim),
        etapas={
            "hora_revisao": m.iso(meio),
            "revisao": {s: compacto(d) for s, d in revisao.items()},
            "encerramento": final,
            "fontes_revisao": dados_meio,
            "fontes_finais": dados_fim,
        },
    )
    # O radar mostra o retrato comum da triagem. O relatório retém os preços de decisão.
    if alternativa and not falhas:
        m.decidir(alternativa, selecionados, revisao, final, inicio, fim, cfg, ctx["anteriores"])
        reg["lab"] = politicas.laboratorio(alternativa, outro)
        reg["etapas"]["experimento"] = alternativa
    elif alternativa:
        reg["lab"] = dict(segunda_votacao=True, avisos=falhas, descricao="Comparação indisponível.")
        reg["avisos"].append("A segunda votação falhou. O resultado principal é independente.")
    else:
        reg["lab"] = politicas.laboratorio(lista, ctx)


def rodar(modo, amplo, hist, prof, avisar, laboratorio=False):
    cfg = m.parametros()
    versao, lab = politicas.versoes(cfg)
    cli = analistas.verificar() if modo == "simulacao" else None
    nomes = cotacoes.AMPLIADO if amplo else cotacoes.UNIVERSO + list(cotacoes.REFERENCIAS)
    with fluxo4.Rodada(nomes) as fluxo:
        with integracao4.Lote(nomes, avisar, agora(), hist if amplo else ()) as lote:
            retrato = preparar(cfg, amplo, avisar, modo == "simulacao", lote, hist)
        reg = consolidar(
            modo,
            amplo,
            hist,
            prof,
            avisar,
            laboratorio,
            cfg,
            versao,
            lab,
            cli,
            retrato,
            lote.social,
        )
        reg["fluxo"] = fluxo.resumo()
        reg["status_fontes"].update(reg["fluxo"].get("fontes", {}))
        return reg


def consolidar(
    modo, amplo, hist, prof, avisar, laboratorio, cfg, versao, lab, cli, retrato, social
):
    mercado, inicio, docs, status, ambiente = retrato
    evidencia5.jornal(docs, hist, inicio)
    social5.enriquecer(social, mercado, docs, hist, inicio)
    anterior = [
        p
        for r in hist
        if r["modo"] == "simulacao"
        and m.hora(r["fim"]).astimezone(m.BR).date() == inicio.astimezone(m.BR).date()
        for p in r["relatorio"]
    ]
    if any(m.hora(r["fim"]) > inicio for r in hist):
        raise ValueError("O relógio local retrocedeu em relação ao histórico.")
    posicoes = [[p["simbolo"], p["perda_pct"], p["validade"]] for p in anterior]
    avisar(
        27 if modo == "simulacao" else 92,
        "Medindo a estrutura de 5, 15 e 60 minutos e revisando a fila",
        fase="Critérios",
    )
    comparacao = laboratorio6.fotografia(mercado, cfg, inicio)
    fila = estrategia6.avaliar(mercado, hist, cfg, inicio)
    selecao = operacao6.enriquecer(mercado, fila, cfg, inicio, docs, status)
    esperas = operacao6.revisitar(hist, mercado, inicio, cfg)
    avisar(
        27 if modo == "simulacao" else 93,
        f"{len(selecao)} finalistas · {fila['indicativos']} indicativos · {len(esperas)} estudos de autores reavaliados",
    )
    ctx = dict(
        laboratorio=laboratorio,
        inicio=inicio,
        agora=inicio,
        ambiente=ambiente,
        docs={e["id"]: e for e in docs},
        status_fontes=status,
        cfg=cfg,
        memorias=prof["memorias"],
        professor6=prof.get("professor6", {}),
        versao=versao,
        versao_lab=lab,
        anteriores=anterior,
        posicoes=posicoes,
        perdas=politicas.sequencia(hist, inicio),
    )
    reg = dict(
        id=inicio.strftime("%Y%m%dT%H%M%S%fZ"),
        inicio=m.iso(inicio),
        fim=m.iso(inicio),
        modo=modo,
        versao=versao,
        amplo=amplo,
        politica=cfg,
        laboratorio6=comparacao,
        fila6=fila,
        esperas6=esperas,
        mercado=mercado,
        contexto=ambiente,
        propostas=[],
        eventos=docs,
        social=social,
        status_fontes=status,
        avisos=[],
        relatorio=[],
        estudos=[],
    )
    ctx["memoria7"] = (
        repositorio7.memoria(prof["_raiz7"], versao, list(selecao), inicio)
        if prof.get("_raiz7")
        else {}
    )
    ctx["observacoes7"] = atualidade7.anteriores(hist, versao, inicio)
    reg["inteligencia7"] = inteligencia7.preparar(selecao, ctx, mercado)
    if modo == "simulacao":
        simular(reg, cli, ctx, selecao, avisar)
    instante = agora()
    inteligencia7.revisar(reg, instante)
    reg["pulso7"] = atualidade7.observar(reg, instante) if modo == "simulacao" else []
    return reg


def treinar(raiz, hist, avisar):
    import treinamento

    r = next((x for x in reversed(hist) if x.get("sha256_series")), None)
    if not r:
        raise RuntimeError(
            "Faça uma coleta de preços com histórico intradiário antes do treinamento."
        )
    avisar(10, "Verificando o arquivo de preços da coleta", "professor", "ativo", "Arquivo")
    dados = (raiz / "historico" / (r["id"] + ".series.gz")).read_bytes()
    if sha256(dados).hexdigest() != r["sha256_series"]:
        raise ValueError("A série arquivada foi alterada. Treinamento bloqueado.")
    series = json.loads(gzip.decompress(dados))
    mercado = {
        s: {**r["mercado"][s], "historico_5m": d["historico_5m"]}
        for s, d in series.items()
        if d.get("historico_5m") and s in r["mercado"]
    }
    if not mercado:
        raise RuntimeError("Faltam séries de cinco minutos. Faça uma nova coleta antes de treinar.")
    avisar(
        18,
        "Simulando decisões históricas em ordem temporal",
        "quantitativo",
        "ativo",
        "Treinamento",
    )
    cfg = m.parametros()
    resultado = treinamento.executar(
        mercado, m.hora(r["inicio"]), cfg, andamento.fracao(avisar, 18, 61, "Controles")
    )
    avisar(
        64,
        "Comparando 3 metas em 4 horizontes, com dois períodos de pivôs",
        "quantitativo",
        "ativo",
        "Laboratório",
    )
    resultado["laboratorio6"] = laboratorio6.estudar(series, mercado, cfg, m.hora(r["inicio"]))
    avisar(
        90, "Conferindo previsões, custos e resultados", "quantitativo", "concluido", "Comparação"
    )
    resultado.update(
        origem=r["id"],
        corte=r["inicio"],
        calculado_em=m.iso(agora()),
        versao=politicas.versoes(cfg)[0],
        sha256_series=r["sha256_series"],
    )
    gravar_json(raiz / "historico" / "treinamento.cache", resultado)
    return resultado


def executar(modo="painel", amplo=False, raiz=m.BASE, progresso=None, laboratorio=False):
    if modo not in ("coleta", "simulacao", "painel", "treinamento"):
        raise ValueError("Modo de rodada inexistente.")
    if (laboratorio and modo != "simulacao") or (amplo and modo == "treinamento"):
        raise ValueError("Opções incompatíveis com o modo escolhido.")
    avisar = andamento.Andamento(progresso)
    (raiz / "historico").mkdir(exist_ok=True, parents=True)
    rodada = modo in ("coleta", "simulacao")
    with exclusivo(raiz):
        atualidade7.autorizar(modo)
        eventos7 = []
        if rodada:
            gravar_json(raiz / "Relatorio.json", [])
        avisar(3, "Recompondo resultados e memória individual", "professor", "ativo")
        hist = historico(raiz)
        prof = atualizar_estudos(hist, raiz, rodada)
        avisar(6, "Memória conferida", "professor", "concluido")
        if rodada:
            nomes = cotacoes.AMPLIADO if amplo else cotacoes.UNIVERSO + list(cotacoes.REFERENCIAS)
            with series5.rodada(raiz), mt5xp.sessao(nomes):
                r = rodar(modo, amplo, hist, dict(prof, _raiz7=raiz), avisar, laboratorio)
                r["mt57"] = mt5xp.estado()
                r["qualidade7"] = atualidade7.qualidade(r)
            eventos7 = mt5xp.drenar()
            if modo == "coleta":
                gravacao = "Salvando preços e fontes. Coleta sem análise dos seis autores."
            else:
                votos = sum(
                    v.get("decisao") in ("aprovar", "vetar")
                    for p in r["propostas"]
                    for v in p.get("votos", [])
                )
                gravacao = (
                    f"Salvando análise · {votos} votos emitidos · {len(r['relatorio'])} aprovações."
                )
            avisar(94, gravacao, "", "", "Arquivo")
            r["segundos_acumulados"] = avisar.tempos.copy()
            r["progresso_eventos"] = list(avisar.eventos)
            registrar(raiz, r)
            hist.append(r)
            avisar(95, "Atualizando a memória e o laboratório", "professor", "ativo")
            prof = atualizar_estudos(hist, raiz)
            avisar(96, "Estudos atualizados", "professor", "concluido")
        return finalizar_local(raiz,modo,hist,prof,eventos7,avisar)


def finalizar_local(raiz,modo,hist,prof,eventos7,avisar,*,consultar=True):
    """Consolida a interface no processo da mesa, inclusive após uma análise pública."""
    rodada = modo in ("coleta", "simulacao")
    cache = raiz / "historico" / "treinamento.cache"
    if modo == "treinamento":
        prof["treinamento"] = treinar(raiz, hist, avisar)
        avisar(94, "Estudo histórico salvo em separado", "professor", "concluido", "Arquivo")
    elif cache.exists():
        try:
            resultado = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(resultado, dict) and any(
                x.get("id") == resultado.get("origem")
                and x.get("sha256_series") == resultado.get("sha256_series")
                for x in hist
            ):
                prof["treinamento"] = resultado
        except (OSError, ValueError):
            pass
    avisar(97, "Atualizando painel local", "", "", "Painel")
    try:
        prof["observacao_social"] = observacao4.revisar(hist, raiz, agora())
    except (OSError, ValueError, KeyError, TypeError):
        prof["observacao_social"] = {"erro": "Séries incompletas. Comparação indisponível."}
    prof["abertura5"] = social5.abertura(hist, raiz, agora(), consultar=rodada and consultar)
    avisar(98, "Conferindo a memória SQLite e os relógios de mercado", fase="Banco local")
    prof["banco7"] = repositorio7.sincronizar(
        raiz, prof, eventos7, corte_id=hist[-1]["id"] if hist else None
    )
    prof["modo7"] = dict(xp=os.getenv("MESA_MT5") == "1", ia_xp=os.getenv("MESA_MT5_IA") == "1")
    h, p = extrato(hist, prof)
    salvar(raiz / "Painel.html", renderizar(h, p))
    if rodada:
        gravar_json(raiz / "Relatorio.json", hist[-1]["relatorio"])
    avisar(100, "Painel atualizado")
    return h, p


def main():
    parser = argparse.ArgumentParser(description="Mesa V8 · simulação intradiária manual")
    parser.add_argument(
        "modo",
        choices=["painel", "simulacao", "coleta", "abrir", "treinamento"],
        default="abrir",
        nargs="?",
    )
    parser.add_argument("--amplo", action="store_true")
    parser.add_argument("--sem-navegador", action="store_true")
    parser.add_argument("--porta", type=int, default=0, help="Porta local opcional")
    parser.add_argument(
        "--laboratorio", action="store_true", help="Repete as cédulas com instruções experimentais"
    )
    args = parser.parse_args()
    if args.modo == "abrir":
        from servidor import iniciar

        iniciar(executar, abrir=not args.sem_navegador, porta=args.porta)
    else:
        executar(args.modo, args.amplo, laboratorio=args.laboratorio)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        analistas.cancelar()
        print("Encerrado pelo usuário.")
    except Exception as exc:
        print(f"Não foi possível concluir. {exc}", file=sys.stderr)
        sys.exit(1)
