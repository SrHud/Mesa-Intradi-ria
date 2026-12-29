"""Seleção e reavaliação manual de estudos. Nenhuma rotina abre ordens ou altera votos."""

from __future__ import annotations
from collections import Counter
from datetime import timedelta
from math import ceil
import cobertura4
import fontes
import gatilhos
import motor as m
import quantitativo as q
import estrategia6

ABERTOS = ("Aguardando confirmação", "Aguardando entrada")
PRONTO = "Pronta para votação"
INVALIDA = "Invalidada"


def dupla(d):
    b, a = d.get("bid"), d.get("ask")
    return m.numero(b) and m.numero(a) and b <= a


def acompanhar(hist, agora):
    if not hist:
        return []
    r = hist[-1]
    itens = r.get("esperas6", []) + r.get("fila6", {}).get("itens", [])
    return list(
        dict.fromkeys(
            x["simbolo"]
            for x in itens
            if x.get("estado") in (*ABERTOS, PRONTO)
            and m.hora(x.get("validade"))
            and m.hora(x["validade"]) > agora
        )
    )


def intercalar_mercados(ordenados, mercado, faixa):
    """Cada mercado ganha uma vez antes da próxima volta na mesma faixa de prioridade."""
    contagens = Counter()
    prioridades = []
    for simbolo in ordenados:
        nivel = faixa(simbolo)
        dados = mercado[simbolo]
        grupo = (nivel, dados.get("proxy") or dados["classe"])
        prioridades.append((nivel, contagens[grupo], simbolo))
        contagens[grupo] += 1
    # A ordenação estável preserva o ranking do radar dentro de cada volta.
    return [s for _, _, s in sorted(prioridades, key=lambda item: item[:2])]


def enriquecer(mercado, fila, cfg, instante, docs, status):
    """A lista de pesquisa aceita cotações indicativas depois das executáveis."""
    pos = {}
    for s, d in mercado.items():
        if (
            not d.get("valido")
            or d.get("somente_referencia")
            or d.get("divergencia")
            or not d.get("leitura")
        ):
            d["selecionado"] = False
            continue
        fim = m.limite(d, instante, cfg)
        d["agenda6"] = list(
            dict.fromkeys(
                cobertura4.lacunas(s, instante, fim, status)
                + fontes.vetos(s, instante, fim, docs, status)
            )
        )
        pos[s] = d["leitura"].get("posicao_final")
        d["selecionado"] = False
        d["leitura"].pop("posicao_final", None)
    elegiveis = [
        s for s in pos if pos[s] and (mercado[s].get("tempos") or mercado[s].get("historico_5m"))
    ]
    ordem = {
        PRONTO: 0,
        "Aguardando entrada": 1,
        "Aguardando confirmação": 2,
        "Em formação": 3,
        INVALIDA: 4,
    }

    def classe(s):
        d = mercado[s]
        item = d.get("estrategia6", {})
        return (not dupla(d), bool(d["agenda6"]), ordem.get(item.get("estado"), 4))

    # Dentro de condições operacionais equivalentes, uma praça com mais
    # símbolos não consome todas as vagas restantes depois da primeira volta.
    chaves = sorted(elegiveis, key=lambda s: (pos[s], s))
    chaves = intercalar_mercados(
        chaves, mercado,
        lambda s: (classe(s), (mercado[s].get("plano5") or {}).get("estado") != "Investigar"),
    )
    extras = sum(classe(s) <= (False, False, 1) for s in chaves)
    limite = min(cfg.get("candidatos_max6", 20), cfg["candidatos"] + extras)
    final = chaves[:limite]
    classes = {mercado[s]["classe"] for s in final}
    for s in chaves[limite:]:
        if len(final) >= cfg.get("candidatos_max6", 20):
            break
        if mercado[s]["classe"] not in classes:
            final.append(s)
            classes.add(mercado[s]["classe"])
    limite = len(final)
    grupo = set(final)
    chaves = final + [s for s in chaves if s not in grupo]
    for i, s in enumerate(chaves, 1):
        mercado[s]["leitura"]["posicao_final"] = i
        mercado[s]["selecionado"] = i <= limite
    for x in fila.get("itens", []):
        d = mercado.get(x.get("simbolo"), {})
        if d.get("oferta6") or d.get("oferta7"):
            x["oferta6"] = d.get("oferta7") or d["oferta6"]
        x["agenda6"] = d.get("agenda6", [])
        x["finalista"] = bool(d.get("selecionado"))
        if x["estado"] == PRONTO and (x["simbolo"] not in elegiveis or not x["finalista"]):
            x.update(
                estado="Aguardando confirmação",
                pronto=False,
                motivo="Falta análise ampliada e validação da agenda entre os finalistas.",
            )
        if x["agenda6"] and x["estado"] == PRONTO:
            x.update(estado="Aguardando confirmação", pronto=False, motivo=x["agenda6"][0])
        if x.get("simbolo") in mercado:
            d["estrategia6"] = x
    fila["resumo"] = dict(Counter(x["estado"] for x in fila.get("itens", [])))
    fila["capacidade"] = limite
    fila["finalistas"] = final
    fila["indicativos"] = sum(not dupla(mercado[s]) for s in final)
    return {s: mercado[s] for s in final}


def reter(lista, reg, dados, inicio, cfg, agora):
    """A decisão de aguardar não equivale a lançar uma proposta ou a votar."""
    for p in lista:
        s = p.get("simbolo")
        if (
            not s
            or p.get("tipo_entrada") != "condicional"
            or not str(p.get("versao", "")).startswith(("6.", "7.", "8."))
        ):
            continue
        d = dados.get(s, {})
        erros = list(p["vetos"])
        if not gatilhos.valida(p):
            erros.append("Gatilho condicional inválido.")
        if not d.get("valido") or not dupla(d):
            erros.append("Sem preço executável.")
        if not erros:
            erros.extend(m.risco(p, d, cfg))
            if not erros and p["custo_bps"] < estrategia6.custo(d, cfg)["total_bps"]:
                erros.append("Custo abaixo da taxa aplicável.")
        fim = m.hora(p.get("validade")) or inicio
        prazo = (p.get("regra") or {}).get("prazo_min")
        if m.numero(prazo):
            fim = min(fim, agora + timedelta(minutes=min(30, prazo)))
        if gatilhos.valida(p) and p["regra"].get("periodo"):
            passo = int(p["regra"]["periodo"][0]) * 60
            if ceil(agora.timestamp() / passo) * passo + passo + 60 > fim.timestamp():
                erros.append("Sem tempo para confirmar e observar a entrada.")
        if agora >= fim:
            erros.append("Estudo expirado antes da confirmação.")
        item = {
            k: p.get(k)
            for k in (
                "autor",
                "id",
                "simbolo",
                "lado",
                "entrada",
                "stop",
                "alvo",
                "custo_bps",
                "exposicao_pct",
                "regra",
                "gatilho",
                "tese",
                "tipo_entrada",
                "limites_execucao",
            )
        }
        item.update(
            estado=INVALIDA
            if erros
            else ABERTOS[1 if (p.get("regra") or {}).get("modo") == "toque" else 0],
            motivo=" · ".join(erros)
            or "Acompanhar em uma rodada posterior. A ativação exige nova análise.",
            criado_em=m.iso(agora),
            validade=m.iso(fim),
            fonte=d.get("fonte"),
            moeda=d.get("moeda"),
        )
        reg.setdefault("esperas6", []).append(item)
        p.update(
            m.passar("Estudo condicional de " + s + " · " + item["motivo"]),
            vetos=erros,
            validade="",
            tipo_entrada="",
            estudo6=item["id"],
            gatilho="",
            regra={},
            rr=None,
            perda_pct=None,
            estresse_pct=None,
        )
        p.pop("limites_execucao", None)


def _avaliar_espera(x, d, agora, cfg):
    if x["estado"] == PRONTO:
        x = dict(x, estado=ABERTOS[1])

    def estado(nome, texto):
        return dict(x, estado=nome, motivo=texto, verificado_em=m.iso(agora))

    criado, fim = m.hora(x.get("criado_em")), m.hora(x.get("validade"))
    if not criado or not fim or agora < criado or agora >= fim or not gatilhos.valida(x):
        return estado(INVALIDA, "Prazo encerrado ou regra inválida.")
    if not d or not d.get("valido") or not dupla(d):
        return estado(x["estado"], "Sem cotação executável nesta rodada.")
    if (x["fonte"], x["moeda"]) != (d.get("fonte"), d.get("moeda")):
        return estado(INVALIDA, "Praça ou moeda mudou.")
    t = m.hora(d.get("instante"))
    if not t or not criado < t <= agora or (agora - t).total_seconds() > cfg["idade_max_s"]:
        return estado(x["estado"], "Falta leitura nova e válida.")
    if m.cruzamento(x, d, criado) or not min(x["stop"], x["alvo"]) < d["bid"] <= d["ask"] < max(
        x["stop"], x["alvo"]
    ):
        return estado(INVALIDA, "Stop ou alvo já alcançado na atualização.")
    inicio = ceil(criado.timestamp() / 60) * 60
    fim_velas = int(t.timestamp() // 60) * 60
    velas = q.velas_fechadas(d.get("historico_1m"), 60, t.timestamp())
    linhas = [velas.get(i) for i in range(inicio, fim_velas, 60)]
    if not linhas or None in linhas:
        return estado(x["estado"], "Sem sequência de minutos completos desde a criação.")
    compra = x["lado"] == "compra"
    if any(
        (l[2] <= x["stop"] or l[1] >= x["alvo"])
        if compra
        else (l[1] >= x["stop"] or l[2] <= x["alvo"])
        for l in linhas
    ):
        return estado(INVALIDA, "Stop ou alvo tocado antes da nova avaliação.")
    modo = x["regra"]["modo"]
    indice = 0
    if modo != "toque":
        passo = int(x["regra"]["periodo"][0])
        indice = None
        for i in range((-inicio // 60) % passo, len(linhas) - passo + 1, passo):
            grupo = linhas[i : i + passo]
            vol = x["regra"].get("volume_min")
            if vol and any(not m.numero(l[4]) for l in grupo):
                return estado(x["estado"], "Sem confirmação do volume.")
            fechamento = grupo[-1][3]
            if (
                (fechamento > x["entrada"])
                if modo.endswith("acima")
                else (fechamento < x["entrada"])
            ) and (not vol or sum(l[4] for l in grupo) >= vol):
                indice = i + passo
                break
        if indice is None:
            return estado(ABERTOS[0], "Aguardando fechamento e volume previstos.")
    if modo.startswith("reteste") or modo == "toque":
        if not any(l[2] <= x["entrada"] <= l[1] for l in linhas[indice:]):
            return estado(ABERTOS[1], "Falta um toque em vela completa após a confirmação.")
    hipotese = dict(x, tipo_entrada="imediata")
    preco = d["ask" if compra else "bid"]
    motivo = gatilhos.cancelar_abertura(hipotese, preco)
    if motivo:
        return estado(ABERTOS[1], motivo)
    if not d.get("selecionado") or d.get("agenda6") is None:
        return estado(ABERTOS[1], "Requer revalidação das séries e da agenda.")
    if (fim - agora).total_seconds() < 120:
        return estado(INVALIDA, "Restam menos de dois minutos.")
    falhas = estrategia6.bloqueios(hipotese, d, cfg) + d.get("agenda6", [])
    if falhas:
        return estado(ABERTOS[1], falhas[0])
    return estado(
        PRONTO, "Gatilho observado. Uma tese nova precisa validar as provas e obter cinco votos."
    )


def revisitar(hist, mercado, agora, cfg):
    if not hist:
        return []
    return [
        _avaliar_espera(x, mercado.get(x["simbolo"]), agora, cfg)
        for x in hist[-1].get("esperas6", [])
        if x.get("estado") in (*ABERTOS, PRONTO)
    ]


def conferir(p, dados, agora, inicio, etapa):
    """Um indicador fechado só é testável na primeira vela após a criação da tese."""
    import evidencia5

    obj = p.get("contestacao", {})
    if str(p.get("versao", "")).startswith(("6.", "7.", "8.")):
        inicio = max(inicio, m.hora(obj.get("fixado_em")) or inicio)
    crit = obj.get("criterio") or {}
    var = crit.get("variavel")
    prazo = crit.get("prazo_min")
    if (
        etapa == "revisão"
        and str(p.get("versao", "")).startswith(("6.", "7.", "8."))
        and var in ("volume_relativo", "variacao_15m_pct", "forca_relativa")
        and type(prazo) is int
        and 1 <= prazo <= 30
    ):
        ts = (int(inicio.timestamp()) // 300 + 1) * 300
        fim = inicio + timedelta(minutes=prazo)
        fim = min(fim, m.hora(p.get("validade")) or fim)
        if agora.timestamp() < ts <= fim.timestamp():
            obj.setdefault("medicoes", []).append(
                dict(
                    etapa=etapa,
                    instante=None,
                    valor=None,
                    pendente=True,
                    motivo="Aguardando o primeiro fechamento posterior à tese. Confirmar antes da decisão.",
                )
            )
            return
    evidencia5.contraprova(p, dados, agora, inicio, etapa)
