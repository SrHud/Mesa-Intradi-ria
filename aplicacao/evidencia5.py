"""Contratos de análise e revalidação da mesa. Sem acesso à rede."""

import math
import re
from datetime import date, timedelta
from urllib.parse import urlsplit
import motor as m
import quantitativo as q

VARIAVEIS = ("preco", "variacao_15m_pct", "volume_relativo", "forca_relativa", "spread_bps")


def finito(v):
    return type(v) in (int, float) and math.isfinite(v) and abs(v) < 1e14


def medida(d, k):
    if k == "spread_bps":
        a, b = d.get("ask"), d.get("bid")
        return (
            round(20000 * (a - b) / (a + b), 6) if m.numero(a) and m.numero(b) and a >= b else None
        )
    return d[k] if k in VARIAVEIS and finito(d.get(k)) else None


def contraprova(p, dados, agora, inicio, etapa):
    """Um critério fixado antes do debate. Mede o retrato, não supõe a trajetória entre leituras."""
    obj = p.get("contestacao", {})
    c = obj.get("criterio") or {}
    k, op, v, prazo = [c.get(x) for x in ("variavel", "sentido", "limite", "prazo_min")]
    d = dados.get(p["simbolo"], {})
    vela = k in ("volume_relativo", "variacao_15m_pct", "forca_relativa")
    marca = d.get("fim_5m" if vela else "instante")
    oferta = d.get("oferta7") or d.get("oferta6")
    if k == "spread_bps" and oferta:
        marca = oferta.get("instante")
    ts = m.hora(marca)
    anterior = next(
        (m.hora(i.get("instante")) for i in reversed(obj.get("medicoes", [])) if i.get("instante")),
        None,
    )
    x = medida(d, k)
    erro = ""
    if (
        k not in VARIAVEIS
        or op not in ("abaixo_ou_igual", "acima_ou_igual")
        or not finito(v)
        or (k == "preco" and v <= 0)
        or (k in ("volume_relativo", "spread_bps") and v < 0)
        or (k == "variacao_15m_pct" and v < -100)
        or type(prazo) is not int
        or not 1 <= prazo <= 30
    ):
        erro = "Critério adverso inválido."
    elif (
        not d.get("valido")
        or x is None
        or not ts
        or not 0 <= (agora - ts).total_seconds() <= (300 if vela else 90)
        or ts <= inicio
        or (anterior and ts < anterior)
        or agora > inicio + timedelta(minutes=prazo)
    ):
        erro = "Teste adverso sem medição válida dentro do prazo."
    elif x <= v if op == "abaixo_ou_igual" else x >= v:
        erro = "Condição contrária observada na " + etapa + "."
    obj.setdefault("medicoes", []).append(
        dict(
            etapa=etapa,
            valor=x,
            instante=marca,
            mesma_leitura=bool(ts and anterior == ts),
            motivo=erro,
        )
    )
    if erro:
        p["vetos"].append(erro)


def provas_finais(p, agora, final):
    """A coleta mais nova jamais renova o horário da evidência que sustentou o voto."""
    fontes = (
        p.get("fontes", [])
        + p.get("contestacao", {}).get("fontes", [])
        + [f for v in p.get("votos", []) for f in v.get("fontes", [])]
    )
    p["validacao5"] = []
    for f in fontes:
        chave = f.get("chave")
        if chave not in ("P", "S", "W") or not f.get("origem"):
            continue
        ts = m.hora(f.get("instante"))
        idade = (agora - ts).total_seconds() if ts else None
        limite = 36 * 3600 if chave == "W" else 300
        erro = ""
        if chave == "S":
            visto = m.hora(f.get("consultado_em"))
            if not visto or not 0 <= (agora - visto).total_seconds() <= 600:
                erro = "Consulta de posicionamento vencida."
            if f.get("tipo") == "agressao_spot":
                limite = 90
                antes = f.get("valor")
                itens = (final.get("sentimento_extra") or {}).get("medidas", [])
                nova = next(
                    (
                        i
                        for i in itens
                        if i.get("tipo") == "agressao_spot"
                        and i.get("origem") == "Coinbase"
                        and i.get("simbolo") == p["simbolo"]
                    ),
                    {},
                )
                t = m.hora(nova.get("instante"))
                valor = nova.get("valor")
                if not (
                    finito(antes)
                    and finito(valor)
                    and t
                    and ts
                    and ts <= t <= agora
                    and (agora - t).total_seconds() <= 90
                ):
                    erro = "Fluxo final sem confirmação."
                elif (antes - 50) * (valor - 50) < 0:
                    erro = "A agressão mudou de lado."
            elif f.get("tipo") in ("short_interest", "cot_futuros"):
                idade = (agora - visto).total_seconds() if visto else None
                limite = 600
                origem, dias = ("CFTC", 14) if f["tipo"] == "cot_futuros" else ("FINRA", 35)
                try:
                    valido = 0 <= (agora.date() - date.fromisoformat(f["referencia"])).days <= dias
                except (KeyError, TypeError, ValueError):
                    valido = False
                medidas = (final.get("sentimento_extra") or {}).get("medidas", [])
                if not valido or not any(
                    i.get("simbolo") == p["simbolo"]
                    and not i.get("local", True)
                    and i.get("origem") == origem
                    and all(
                        f.get(k) is not None and i.get(k) == f[k]
                        for k in ("tipo", "referencia", "url", "valor", "fato")
                    )
                    and visto
                    and (hora_nova := m.hora(i.get("consultado_em")))
                    and visto <= hora_nova <= agora
                    for i in medidas
                ):
                    erro = "Posicionamento vencido, alterado ou sem reconfirmação."
            else:
                erro = "Tipo de prova de posicionamento desconhecido."
        if chave == "P":
            atual = final.get("derivativos") or {}
            novots = m.hora(atual.get("instante"))
            a, b = f.get("funding"), atual.get("funding_relativo_pct")
            if (
                not ts
                or not novots
                or not ts <= novots <= agora
                or atual.get("contrato") != f.get("contrato")
                or atual.get("url") != f.get("url")
            ):
                erro = "Derivativo sem reconfirmação na mesma origem."
            elif finito(a) and (not finito(b) or a * b < 0):
                erro = "Financiamento alterado de lado ou indisponível."
        if idade is None or not 0 <= idade <= limite:
            erro = f"Prova {chave} vencida ou fora de ordem no encerramento."
        if erro:
            p["vetos"].append(erro)
        p["validacao5"].append(
            dict(
                chave=chave,
                idade_s=round(idade, 1) if idade is not None else None,
                limite_s=limite,
                motivo=erro,
            )
        )


def minuto(d):
    fim = q.instante(d.get("instante"))
    if not fim:
        return None
    barras = q.velas_fechadas(d.get("historico_1m"), 60, fim)
    inicio = int(fim // 60) * 60 - 15 * 60
    janela = range(inicio, inicio + 900, 60)
    return dict(
        formato="abertura UTC em segundos, O,H,L,C,V",
        velas=[[t, *barras[t]] for t in janela if t in barras],
        lacunas=[t for t in janela if t not in barras],
    )


def recorte(d, papel):
    """Detalhe por mandato, relógios preservados e dados indisponíveis ausentes."""
    campos = set(
        """simbolo classe moeda instrumento proxy fonte preco via instante recebido_em inicio_sessao fim_sessao sessao valido idade_s motivo aviso erro divergencia comparacao bid ask oferta6 oferta7 oferta_em fechamento_anterior parcial_5m fim_5m min_20 max_20 atr_14 vwap score volume_relativo volume_horario amostra_horario variacao_15m_pct variacao_60m_pct fase regime benchmark forca_relativa sentido_benchmark rompimento_falso aceleracao_pp""".split()
    )
    if papel in ("tecnico", "scout", "risco", "auditor", "advogado"):
        campos.update(("serie_5m", "livro", "perfil_volume"))
    else:
        campos.add("ohlcv_5m")
    if papel in ("tecnico", "scout", "auditor", "advogado", "risco"):
        campos.add("tempos")
    if papel in ("auditor", "advogado", "sentimento"):
        campos.update(("sentimento_extra", "derivativos", "posicionamento"))
    if papel in ("noticias", "sentimento", "scout", "auditor", "advogado"):
        campos.add("social")
    r = {k: v for k, v in d.items() if k in campos and v is not None and v != ""}
    if papel in ("tecnico", "auditor", "advogado"):
        r["execucao_1m"] = minuto(d)
    if d.get("plano5"):
        p = d["plano5"]
        r["plano5"] = (
            p
            if papel in ("tecnico", "risco", "scout", "auditor", "advogado")
            else {k: p.get(k) for k in ("estado", "motivo", "prazo_min", "piso_atr", "custo_bps")}
        )
    for nome, chaves in [
        ("viabilidade", ("n", "frequencia_pct", "piso_pct", "horizonte_min", "custo_bps")),
        ("cobertura_1m", ("analogos", "completos", "cobertura_pct", "lacunas", "conflitos")),
    ]:
        if d.get(nome):
            r[nome] = {k: d[nome].get(k) for k in chaves}
    return r


def indice_docs(docs, ativos, papel):
    """Preserva IDs de prova e agenda. Nenhuma pista fica parecendo fonte primária."""
    saida = []
    for doc in docs:
        s = doc.get("simbolo")
        if (
            s not in ativos
            and s != "GLOBAL"
            and not (s == "CRIPTO" and any(x.endswith("-USD") for x in ativos))
        ):
            continue
        if papel in ("auditor", "advogado", "noticias"):
            saida.append(doc)
        else:
            campos = "id fato_id simbolo fonte titulo instante agenda agendado_em referencia pista reserva critico horario_incerto pais consultado_em".split()
            if papel in ("macro", "sentimento"):
                campos += ["url", "origem", "reacao", "primeira_observacao"]
            saida.append({k: doc[k] for k in campos if doc.get(k) is not None and doc.get(k) != ""})
    return saida


def diferencas(d, antes):
    saida = {}
    for k in ("preco", "bid", "ask", "variacao_15m_pct", "forca_relativa", "volume_relativo"):
        if finito(d.get(k)) and finito(antes.get(k)) and d[k] != antes[k]:
            saida[k] = [antes[k], d[k]]
    return dict(de=antes.get("instante"), ate=d.get("instante"), anterior_atual=saida)


def jornal(docs, hist, agora):
    """Associar relatos por texto e emissor, sem somar reputação ou inferir causalidade."""
    originais = {}
    for r in hist[-60:]:
        t = m.hora(r.get("fim"))
        if not t or t > agora or agora - t > timedelta(days=3):
            continue
        for e in r.get("eventos", []):
            if e.get("agenda"):
                continue
            obs = m.hora(e.get("primeira_observacao") or e.get("consultado_em"))
            if obs and obs <= t:
                originais.setdefault(e.get("id"), obs)
    grupos = []
    for e in sorted(docs, key=lambda y: y.get("instante") or ""):
        if e.get("agenda") or not e.get("instante"):
            continue
        pub = m.hora(e["instante"])
        obs = m.hora(e.get("primeira_observacao") or e.get("consultado_em"))
        if not pub or not obs or pub > obs or obs > agora:
            continue
        obs = min(obs, originais.get(e.get("id"), obs))
        if pub > obs:
            continue
        e["primeira_observacao"] = m.iso(obs)
        e["latencia_s"] = int((obs - pub).total_seconds())
        palavras = set(re.findall(r"[a-zà-ú0-9]{3,}", e.get("titulo", "").casefold())) - {
            "the",
            "with",
            "com",
            "por",
            "and",
            "para",
            "uma",
            "que",
            "dos",
            "das",
        }
        emissor = e.get("simbolo")
        if not emissor or emissor in ("GLOBAL", "CRIPTO") or len(palavras) < 3:
            continue
        grupo = next(
            (
                g
                for g in grupos
                if g[0] == emissor
                and abs((g[2] - pub).total_seconds()) <= 86400
                and len(g[1] & palavras) / len(g[1] | palavras) >= 0.55
            ),
            None,
        )
        if grupo is None:
            grupo = [emissor, palavras, pub, []]
            grupos.append(grupo)
        grupo[3].append(e)
    for _, _, _, itens in grupos:
        candidatos = [
            e["id"]
            for e in itens
            if e.get("fonte") in ("SEC", "CVM", "Coinbase", "Fed")
            and not e.get("pista")
            and not e.get("horario_incerto")
        ]
        dominios = {urlsplit(e.get("url") or "").hostname for e in itens}
        for e in itens:
            e["rastro5"] = dict(
                primeiro_id=itens[0]["id"],
                primeira_publicacao=itens[0]["instante"],
                origens=len(dominios - {None}),
                relatos=len(itens),
                candidatos_primarios=[i for i in candidatos if i != e["id"]],
                criterio="Texto e ativo semelhantes. Conferir o original.",
            )
