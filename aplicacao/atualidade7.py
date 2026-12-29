"""Relógios e observações de mercado. Os resultados posteriores não reescrevem o retrato inicial."""

from datetime import UTC, datetime
from statistics import median
from collections import Counter
import os
import cotacoes
import fluxo4
import motor as m
import mt5xp
import radar


def xp(s):
    return mt5xp.ativo() and cotacoes._ATIVOS.get(s, [None])[0] == "acao_br"


def autorizar(modo):
    if modo == "simulacao" and os.getenv("MESA_MT5") == "1" and os.getenv("MESA_MT5_IA") != "1":
        raise RuntimeError(
            "Modo XP local. Use Coletar sem IA. Para análise externa, confirme previamente a autorização da XP e configure MESA_MT5_IA=1."
        )


def anteriores(hist, versao, agora):
    if not hist or hist[-1].get("versao") != versao:
        return []
    return [
        x
        for x in hist[-1].get("inteligencia7", {}).get("observacoes", [])
        if x.get("estado") == "Aguardando" and (m.hora(x.get("validade")) or agora) > agora
    ]


def renovar_xp(dados, opcoes, detalhar=True):
    """Mantém séries, negócio e ofertas na mesma fonte. Não promove leitura inválida de outro provedor."""
    nomes = [s for s in dados if xp(s)]
    if not nomes:
        return
    lote = {s: cotacoes._coletar_um(s) for s in nomes}
    if "BOVA11.SA" not in lote and "BOVA11.SA" in cotacoes._ATIVOS:
        lote["BOVA11.SA"] = cotacoes._coletar_um("BOVA11.SA")
    radar.medir_mercado(lote)
    for s in nomes:
        d = lote[s]
        antigo = dados[s]
        antes, agora = m.hora(antigo.get("instante")), m.hora(d.get("instante"))
        if antes and agora and agora < antes:
            d["erro"] = "O horário do negócio XP retrocedeu."
        if d.get("fonte") != "XP MT5":
            d["erro"] = "Sem retrato próprio do terminal XP."
        if antigo.get("divergencia"):
            d["divergencia"] = True
        for k in ("social", "sentimento_extra"):
            if k in antigo:
                d[k] = antigo[k]
        if detalhar and s in opcoes and not d.get("erro") and not d.get("divergencia"):
            d.update(radar._processar(s, d, [], {}))
        dados[s] = d


def virada(dados, opcoes, agora, avisar):
    """Releitura dirigida, incluindo o restante do universo ao mudar a vela durante as séries."""
    alvos = {
        s: d
        for s, d in dados.items()
        if not xp(s)
        and s not in opcoes
        and s in cotacoes._ATIVOS
        and fluxo4._recuperavel(d, agora.timestamp())
    }
    if not alvos:
        return 0
    avisar(avisar.n, f"Virada de cinco minutos · conferindo {len(alvos)} séries", fase="Sincronia")
    novos = fluxo4.reler(alvos, agora)
    trocas = {s: d for s, d in novos.items() if d is not alvos[s]}
    for s, d in trocas.items():
        for k in ("sentimento_extra", "social"):
            if k in dados[s]:
                d[k] = dados[s][k]
    if trocas:
        dados.update(trocas)
        radar.medir_mercado(dados)
    return len(trocas)


def observar(reg, instante):
    """Leitura pós-análise do buffer já aberto. Não representa ordem, prova ou atualização retroativa."""
    atuais = []
    for s, d in reg["mercado"].items():
        if not d.get("selecionado"):
            continue
        base = m.hora(d.get("instante"))
        if not base or not m.numero(d.get("preco")) or d["preco"] <= 0:
            continue
        novo = None
        if xp(s):
            linha = mt5xp.retrato(s)
            if linha and not linha.get("erro") and mt5xp.valida(linha, instante):
                novo = linha
        elif d["classe"] == "cripto":
            f = fluxo4._ATUAL.get()
            x = f.ultimo(fluxo4._CB, s, instante.timestamp()) if f else None
            if x:
                novo = dict(
                    instante=m.iso(datetime.fromtimestamp(x["ts"], UTC)),
                    preco=x.get("preco"),
                    fonte="Coinbase Exchange",
                )
        ts = m.hora(novo.get("instante")) if novo else None
        if (
            not ts
            or not (base < ts <= instante and (instante - ts).total_seconds() <= 15)
            or not m.numero(novo.get("preco"))
        ):
            continue
        atuais.append(
            dict(
                simbolo=s,
                fonte=novo["fonte"],
                instante=novo["instante"],
                preco=novo["preco"],
                variacao_pct=round(100 * (novo["preco"] / d["preco"] - 1), 5),
            )
        )
    return atuais


def qualidade(r):
    ds = list(r.get("mercado", {}).values())

    def grupo(k):
        xs = [d for d in ds if d.get("classe") == k and not d.get("somente_referencia")]

        def idade(d):
            t = m.hora(d.get("instante"))
            if t:
                return (m.hora(r["inicio"]) - t).total_seconds()

        ts = sorted(t for d in xs if (t := idade(d)) is not None and t >= 0)
        return dict(
            classe=k,
            total=len(xs),
            validos=sum(bool(d.get("valido")) for d in xs),
            ofertas=sum(
                bool(d.get("valido") and m.numero(d.get("bid")) and m.numero(d.get("ask")))
                for d in xs
            ),
            mediana_s=round(median(ts), 1) if ts else None,
            p95_s=round(ts[max(0, (95 * len(ts) + 99) // 100 - 1)], 1) if ts else None,
            motivos=Counter(d.get("motivo") for d in xs if d.get("motivo")).most_common(3),
        )

    return [grupo(c) for c in ("acao_br", "acao_us", "cripto", "forex", "commodity")]
