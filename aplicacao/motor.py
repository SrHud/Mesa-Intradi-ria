"""Regras da mesa simulada. Somente este módulo decide se uma tese é publicada."""

import json
import math
from datetime import UTC, datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import auditoria
import gatilhos

PAPEIS = ("scout", "macro", "noticias", "tecnico", "sentimento", "risco")
EXTERNOS = {"macro", "noticias", "sentimento"}
BR = timezone(timedelta(hours=-3))
BASE = Path(__file__).resolve().parent


def numero(x):
    return type(x) in (int, float) and 0 < x < 1e14 and math.isfinite(x)


def parametros():
    cfg = json.loads((BASE / "parametros.json").read_text(encoding="utf-8-sig"))
    for chave, limite in dict(
        idade_max_s=300,
        janela_min=180,
        desvio_max_bps=100,
        rr_min=50,
        exposicao_max_pct=100,
        risco_max_pct=5,
        estresse_max_pct=10,
        risco_dia_pct=10,
        timeout_s=900,
    ).items():
        if not numero(cfg[chave]) or cfg[chave] > limite:
            raise ValueError(f"Parâmetro fora do intervalo permitido em {chave}")
    for classe in ("acao_br", "acao_us", "forex", "cripto", "commodity"):
        if not numero(cfg["piso_custo_bps"][classe]):
            raise ValueError(f"Custo ausente para {classe}")
    if (
        type(cfg["candidatos"]) is not int
        or not 1 <= cfg["candidatos"] <= 20
        or type(cfg.get("candidatos_max6", 20)) is not int
        or not cfg["candidatos"] <= cfg.get("candidatos_max6", 20) <= 20
        or not 0 < cfg["correlacao_limite"] <= 1
        or not numero(cfg["alcance_atr"])
        or not numero(cfg["laboratorio"]["rr_min"])
    ):
        raise ValueError("Configuração de triagem ou risco inválida.")
    import estrategia6

    estrategia6.validar_custos(cfg)
    return cfg


def hora(s):
    try:
        t = datetime.fromisoformat(s)
        if t.tzinfo is not None:
            return t.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def iso(t):
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def link(url):
    """Somente referências HTTPS. Não requisita links fornecidos pelo modelo."""
    if not isinstance(url, str) or len(url) > 2048 or any(c.isspace() for c in url):
        return ""
    try:
        p = urlsplit(url)
        if (
            p.scheme != "https"
            or not p.hostname
            or "." not in p.hostname
            or p.username
            or p.password
            or p.port not in (443, None)
            or "\\" in url
        ):
            return ""
        pares = [
            (k, v)
            for k, v in parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")
        ]
        return urlunsplit(("https", p.hostname, p.path.rstrip("/"), urlencode(sorted(pares)), ""))
    except ValueError:
        return ""


def checar(dados, agora, cfg):
    import ofertas6
    import mt5xp

    saida = {}
    for simbolo, linha in dados.items():
        d = linha.copy()
        ts, fechamento = hora(d.get("instante")), hora(d.get("fim_sessao"))
        vela = hora(d.get("fim_5m"))
        idade = (agora - ts).total_seconds() if ts else None
        # Revalidar o mesmo retrato só pode acrescentar bloqueios. Para recuperar
        # um instrumento é necessário um novo registro vindo da fonte.
        motivo = d.get("erro") or (
            d.get("motivo") or "Preço já bloqueado." if d.get("valido") is False else ""
        )
        if motivo:
            pass
        elif d.get("simbolo") != simbolo or not numero(d.get("preco")) or not link(d.get("url")):
            motivo = "Cotação incompleta ou sem origem."
        elif (d.get("bid") is not None or d.get("ask") is not None) and not (
            numero(d.get("bid")) and numero(d.get("ask")) and d["bid"] <= d["ask"]
        ):
            motivo = "Preços de compra e venda incompletos ou invertidos."
        elif (d.get("fonte") == "XP MT5" or d.get("oferta7")) and not mt5xp.valida(d, agora):
            motivo = "Oferta ou negócio XP ausente, vencido ou incompatível."
        elif not ofertas6.valida(d, agora):
            motivo = "Oferta complementar vencida ou inconsistente."
        elif idade is None or idade < 0:
            motivo = "Horário ausente, sem fuso ou no futuro."
        elif idade > cfg["idade_max_s"]:
            motivo = "Preço desatualizado."
        elif d.get("divergencia") or d.get("somente_referencia"):
            motivo = "Divergência de dados ou ativo de referência."
        elif d.get("classe") == "commodity":
            motivo = "Série contínua apenas para observação. Contrato indefinido."
        elif d.get("sessao") != ("continua" if d.get("classe") == "cripto" else "regular"):
            motivo = "Sessão indisponível."
        elif d.get("classe") != "cripto" and (
            not fechamento or fechamento <= agora + timedelta(minutes=5)
        ):
            motivo = "Fechamento próximo ou desconhecido."
        elif vela and not 0 <= (agora - vela).total_seconds() < 300:
            motivo = "Última vela de cinco minutos fora da janela atual."
        elif (
            not vela
            or not 0 <= (ts - vela).total_seconds() < 300
            or d.get("barras", 0) < 4
            or len(d.get("ohlcv_5m", [])) < 4
        ):
            motivo = "Histórico intradiário incompleto."
        d.update(valido=not motivo, motivo=motivo, idade_s=math.ceil(idade) if ts else None)
        saida[simbolo] = d
    return saida


def limite(d, inicio, cfg):
    local = inicio.astimezone(BR)
    virada = local.replace(hour=23, minute=59, second=59, microsecond=0)
    fim = hora(d.get("fim_sessao"))
    ate = min(inicio + timedelta(minutes=cfg["janela_min"]), virada)
    return min(ate, fim - timedelta(minutes=5)) if fim else ate


def passar(motivo):
    return dict(
        simbolo="",
        lado="",
        tese=motivo,
        entrada=None,
        stop=None,
        alvo=None,
        custo_bps=None,
        exposicao_pct=None,
        fontes=[],
        objecao="",
    )


def leituras(respostas, mercado):
    # Congela somente a leitura do próprio avaliador. Nenhuma identidade é enviada aos demais.
    resultado = {}
    for agente in PAPEIS:
        recebidas = respostas.get(agente, {}).get("diagnosticos", [])
        validas = {}
        for d in recebidas:
            s = d["simbolo"]
            if (
                s in mercado
                and min(len(d[k].strip()) for k in ("fundamento", "invalida")) >= 12
                and sum(x["simbolo"] == s for x in recebidas) == 1
            ):
                validas[s] = dict(d)
        resultado[agente] = validas
    return resultado


def independencia(lista):
    pares = coincidentes = repeticoes = mudancas = 0
    for p in lista:
        if not p["simbolo"]:
            continue
        vistas = set()
        votos = [v for v in p["votos"] if v.get("diagnostico")]
        for x, y in combinations(votos, 2):
            pares += 1
            coincidentes += int(x["diagnostico"]["leitura"] == y["diagnostico"]["leitura"])
        for v in votos:
            mudancas += int(bool(v.get("mudou")))
            fontes = {
                f["familia"]
                for f in v.get("fontes", [])
                if f.get("familia") and f["origem"] in {"web", "documento"}
            }
            repeticoes += len(vistas & fontes)
            vistas.update(fontes)
    return dict(pares=pares, coincidentes=coincidentes, repeticoes=repeticoes, mudancas=mudancas)


def propostas(respostas, ids, mercado, inicio, cfg, contexto):
    lista = []
    for autor, ident in zip(PAPEIS, ids, strict=True):
        r = respostas.get(autor) or passar("Autor indisponível.")
        s = r["simbolo"]
        d = mercado.get(s, {})
        fontes, ok = auditoria.auditar(r, d, autor, r.get("_web", []), contexto)
        p = {k: v for k, v in r.items() if not k.startswith("_") and k != "diagnosticos"}
        p.update(
            id=ident,
            autor=autor,
            regime=d.get("regime", "indefinido"),
            versao=contexto["versao"],
            votos=[],
            vetos=[],
            aprovada=False,
            rr=None,
            perda_pct=None,
            estresse_pct=None,
            fontes=fontes,
            validade=iso(limite(d, inicio, cfg)) if s else "",
        )
        if not s:
            p.update(passar(r["tese"] or "Sem tese."))
            p.update(fontes=fontes, objecao=r.get("objecao", ""))
        else:
            p["limites_execucao"] = {
                k: cfg[k] for k in ("desvio_max_bps", "rr_min", "risco_max_pct", "estresse_max_pct")
            }
            if not gatilhos.valida(p):
                p["vetos"].append("Gatilho executável ausente ou inválido.")
            else:
                p["gatilho"] = gatilhos.descrever(p)
                if p["regra"].get("volume_min") is not None and d.get("classe") == "forex":
                    p["vetos"].append("Volume de câmbio indicativo não sustenta essa condição.")
            if not contexto.get("diagnosticos", {}).get(autor, {}).get(s):
                p["vetos"].append("Diagnóstico independente do autor ausente.")
            if not d.get("valido"):
                p["vetos"].append("Preço inicial inválido ou ativo fora do universo.")
            if (
                not p.get("padrao")
                or not p.get("tipo_entrada")
                or min(len(p.get(k, "").strip()) for k in ("gatilho", "teste_contrario")) < 12
            ):
                p["vetos"].append("Gatilho ou teste contrário sem definição.")
            if not ok or len(p["tese"].strip()) < 25:
                p["vetos"].append("Proposta sem evidência rastreável suficiente.")
            if p["objecao"].strip():
                p["vetos"].append("Objeção do autor pendente.")
        lista.append(p)
    return lista


def risco(p, d, cfg):
    """Exposição nocional como percentual do patrimônio fictício, sem conversão em lotes."""
    e, stop, alvo, exp, bps = [
        p.get(k) for k in ("entrada", "stop", "alvo", "exposicao_pct", "custo_bps")
    ]
    if not all(map(numero, (e, stop, alvo, exp, bps))):
        return ["Níveis, custo ou exposição ausentes ou inválidos."]
    direcao = 1 if p.get("lado") == "compra" else -1 if p.get("lado") == "venda" else 0
    if not (direcao * (e - stop) > 0 and direcao * (alvo - e) > 0):
        return ["Entrada, stop e alvo incompatíveis com a direção."]
    if d.get("classe") not in cfg["piso_custo_bps"]:
        return ["Classe sem modelo de risco."]
    motivos = []
    piso = cfg["piso_custo_bps"][d["classe"]]
    if str(p.get("versao", "")).startswith(("6.", "7.", "8.")):
        import estrategia6

        motivos.extend(estrategia6.bloqueios(p, d, cfg))
    if numero(d.get("bid")) and numero(d.get("ask")):
        piso = max(piso, (d["ask"] - d["bid"]) * 10000 / e)
    if bps < piso:
        motivos.append("Custo abaixo do piso ou do spread observado.")
    custo = max(bps, piso) / 10000
    distancia = abs(e - stop) / e
    perda = exp * (distancia + custo)
    estresse = exp * (2 * distancia + custo)
    rr = (abs(alvo - e) / e - custo) / (distancia + custo)
    p.update(rr=round(rr, 5), perda_pct=round(perda, 8), estresse_pct=round(estresse, 8))
    if rr + 1e-10 < cfg["rr_min"]:
        motivos.append("Retorno/risco líquido insuficiente.")
    if exp > cfg["exposicao_max_pct"] or perda > cfg["risco_max_pct"] + 1e-12:
        motivos.append("Exposição ou risco individual acima do teto.")
    if estresse > cfg["estresse_max_pct"] + 1e-12:
        motivos.append("Perda de estresse acima do teto.")
    return motivos


def entradas_observadas(p, d):
    yield p.get("entrada")
    if p.get("tipo_entrada") == "imediata" and d.get("valido"):
        lado = d.get("ask" if p["lado"] == "compra" else "bid")
        yield lado if numero(lado) else d["preco"]


def preco(p, d, cfg):
    if not d.get("valido"):
        return d.get("motivo") or "Preço indisponível."
    e, stop, alvo = (p.get(k) for k in ("entrada", "stop", "alvo"))
    if not all(map(numero, (e, stop, alvo))):
        return "Níveis incompletos."
    atual = d["preco"]
    if p.get("tipo_entrada") == "imediata" and p.get("lado"):
        lado = d.get("ask" if p["lado"] == "compra" else "bid")
        atual = lado if numero(lado) else atual
    if not min(stop, alvo) < atual < max(stop, alvo):
        return "Preço já fora da estrutura."
    if p.get("tipo_entrada") == "condicional" and str(p.get("versao", "")).startswith(("6.", "7.", "8.")):
        return "Condição em espera. Requer nova análise após o gatilho."
    if abs(atual - e) > min(e * cfg["desvio_max_bps"] / 10000, abs(e - stop) * 0.25):
        return "Preço distante da entrada."
    return ""


def cruzamento(p, d, inicio):
    """Veta toques possíveis até na vela que contém o início da tese."""
    fim = hora(d.get("fim_5m"))
    if not fim or not all(numero(p.get(k)) for k in ("stop", "alvo")):
        return False
    parcial = d.get("parcial_5m")
    if parcial and (
        parcial[2] <= min(p["stop"], p["alvo"]) or parcial[1] >= max(p["stop"], p["alvo"])
    ):
        return True
    for i, vela in enumerate(reversed(d.get("serie_5m", []))):
        if fim - timedelta(minutes=i * 5) <= inicio:
            break
        if vela[2] <= min(p["stop"], p["alvo"]) or vela[1] >= max(p["stop"], p["alvo"]):
            return True
    return False


def anexar_votos(lista, cedulas, consulta, contexto):
    """Uma cédula por processo. Uma cédula inconsistente não pode somar um único sim."""
    for agente in PAPEIS:
        esperadas = [p for p in lista if p["autor"] != agente]
        cedula = cedulas.get(agente) or {}
        linhas = cedula.get("votos", [])
        por_id = {v["id"]: v for v in linhas}
        integra = len(linhas) == 5 and set(por_id) == {p["id"] for p in esperadas}
        for p in esperadas:
            v = por_id.get(p["id"]) if integra else None
            if v is None:
                voto = dict(
                    decisao="ausente",
                    motivo=cedula.get("_erro") or "Cédula ausente ou inválida.",
                    fontes=[],
                    objecao="",
                )
            else:
                voto = dict(v)
                fontes, ok = auditoria.auditar(
                    v, consulta.get(p["simbolo"], {}), agente, cedula.get("_web", []), contexto
                )
                voto["fontes"] = fontes
                diagnostico = contexto.get("diagnosticos", {}).get(agente, {}).get(p["simbolo"])
                voto["diagnostico"] = diagnostico
                if not p["simbolo"]:
                    voto["decisao"] = "sem_proposta"
                elif v["decisao"] == "aprovar":
                    oposta = "baixa" if p.get("lado") == "compra" else "alta"
                    if (
                        not diagnostico
                        or len(v.get("mudanca", "").strip()) < 12
                        or v.get("categoria")
                        or (diagnostico.get("leitura") == oposta and not v.get("mudou"))
                    ):
                        voto.update(
                            decisao="vetar",
                            categoria="dados",
                            motivo="Leitura inicial ausente ou mudança de parecer sem explicação.",
                        )
                    elif v["objecao"].strip() or not ok or len(v["motivo"].strip()) < 15:
                        voto["decisao"] = "vetar"
                        voto["categoria"] = "dados"
                        voto["motivo"] = (
                            "Objeção em aberto. "
                            if v["objecao"].strip()
                            else "Evidência insuficiente. "
                        ) + v["motivo"]
                elif v["decisao"] != "vetar":
                    voto["decisao"] = "ausente"
                elif not v.get("categoria"):
                    voto["categoria"] = "operacional"
            voto["agente"] = agente
            p["votos"].append(voto)


def grupo(simbolo):
    if simbolo.endswith(".SA") or simbolo == "BRL=X":
        return "brasil"
    if simbolo.endswith("-USD"):
        return "cripto"
    if simbolo.endswith("=X"):
        return "cambio"
    if simbolo in ("GLD", "GC=F"):
        return "ouro"
    if simbolo in ("USO", "CL=F"):
        return "petroleo"
    return "acoes_us"


def decidir(lista, inicial, revisao, final, inicio, agora, cfg, anteriores=()):
    """Aplica os vetos mesmo à tese do respectivo especialista e avalia concentração em lote."""
    # Não confie no sinal de validade de um retrato que pode ter ficado parado na fila.
    encerramento = checar(final, agora, cfg)
    integra = (
        len(lista) == 6
        and {p["autor"] for p in lista} == set(PAPEIS)
        and len({p["id"] for p in lista}) == 6
        and all(
            len(p["votos"]) == 5
            and {v["agente"] for v in p["votos"]} == set(PAPEIS) - {p["autor"]}
            and all(v["decisao"] != "ausente" and v.get("id") == p["id"] for v in p["votos"])
            for p in lista
        )
    )
    for p in lista:
        p["aprovada"] = False
        s = p["simbolo"]
        if not s:
            continue
        vetos = p["vetos"]
        if not gatilhos.valida(p) or p.get("gatilho") != gatilhos.descrever(p):
            vetos.append("Regra do gatilho inválida ou alterada.")
        elif p["regra"].get("periodo"):
            passo = int(p["regra"]["periodo"][0]) * 60
            prazo = hora(p.get("validade"))
            proxima = math.ceil(agora.timestamp() / passo) * passo
            if (
                not prazo
                or min(prazo.timestamp(), agora.timestamp() + p["regra"]["prazo_min"] * 60)
                < proxima + passo + 60
            ):
                vetos.append("Sem tempo para confirmar e observar a entrada.")
        if not integra:
            vetos.append("Matriz de avaliação incompleta.")
        if len(p["votos"]) != 5 or {v["agente"] for v in p["votos"]} != set(PAPEIS) - {p["autor"]}:
            vetos.append("Composição de avaliadores inválida.")
        for v in p["votos"]:
            if v["decisao"] != "aprovar" or v.get("objecao", "").strip():
                vetos.append(f"{v['agente']} · {v['decisao']}")
        if not hora(p["validade"]) or agora >= hora(p["validade"]) or agora < inicio:
            vetos.append("Janela intradiária expirada ou relógio inconsistente.")
        elif (hora(p["validade"]) - agora).total_seconds() < 120:
            vetos.append("Não resta uma janela mínima de dois minutos.")
        ultimo_ts = None
        cenarios = []
        for etapa, dados in (
            ("Abertura", inicial),
            ("Revisão", revisao),
            ("Encerramento", encerramento),
        ):
            d = dados.get(s, {})
            if str(p.get("versao", "")).startswith(("6.", "7.", "8.")):

                def origem(linha):
                    ref = linha.get("oferta7") or linha.get("oferta6") or {}
                    if not isinstance(ref, dict):
                        return None
                    return (
                        linha.get("moeda"),
                        linha.get("classe"),
                        linha.get("fonte"),
                        ref.get("via"),
                        ref.get("fonte"),
                    )

                if origem(d) != origem(inicial.get(s, {})):
                    vetos.append(etapa + " · Fonte de preço, oferta, classe ou moeda alterada.")
            problema = preco(p, d, cfg)
            if problema:
                vetos.append(etapa + " · " + problema)
            ts = hora(d.get("instante"))
            if ts and ultimo_ts and ts < ultimo_ts:
                vetos.append(etapa + " · Horário do preço retrocedeu.")
            if etapa == "Encerramento" and ts:
                p["referencia"] = dict(
                    preco=d.get("preco"),
                    moeda=d.get("moeda"),
                    instante=d["instante"],
                    url=d.get("url"),
                    decisao_em=iso(agora),
                    idade_s=d.get("idade_s"),
                    preco_expira_em=iso(
                        min(
                            ts + timedelta(seconds=15),
                            (
                                hora((d.get("oferta7") or d.get("oferta6") or {}).get("instante"))
                                or ts
                            )
                            + timedelta(seconds=15),
                        )
                        if d.get("oferta7") or d.get("oferta6")
                        else ts + timedelta(seconds=cfg["idade_max_s"])
                    ),
                    oferta_em=(d.get("oferta7") or d.get("oferta6") or {}).get("instante"),
                    uso="Registro histórico de simulação",
                )
            ultimo_ts = ts
            if etapa != "Abertura" and cruzamento(p, d, inicio):
                vetos.append(etapa + " · Possível toque de um nível de saída.")
            for e in entradas_observadas(p, d):
                amostra = dict(p, entrada=e)
                motivos = risco(amostra, d, cfg)
                vetos.extend(motivos)
                if motivos:
                    continue
                spread = (
                    (d["ask"] - d["bid"]) / e
                    if numero(d.get("ask")) and numero(d.get("bid"))
                    else 0
                )
                choque = p["exposicao_pct"] * (
                    2 * abs(e - p["stop"]) / e + max(1.5 * p["custo_bps"] / 10000, 2 * spread)
                )
                cenarios.append(
                    (amostra["perda_pct"], amostra["rr"], amostra["estresse_pct"], choque)
                )
        if cenarios:
            p.update(
                perda_pct=max(x[0] for x in cenarios),
                rr=min(x[1] for x in cenarios),
                estresse_pct=max(x[2] for x in cenarios),
            )
            adapt = p.setdefault("risco", {})
            adapt["choque_pct"] = round(max(x[3] for x in cenarios), 8)
            if (
                p["perda_pct"] > adapt.get("limite_pct", cfg["risco_max_pct"])
                or adapt["choque_pct"] > cfg["estresse_max_pct"]
            ):
                vetos.append("Risco ou choque acima do teto no preço revalidado.")
                adapt["ok"] = False
        else:
            vetos.append("Nenhum cenário com risco válido.")
        fontes = p["fontes"] + [f for v in p["votos"] for f in v["fontes"]]
        externas = auditoria.origens(fontes)
        if auditoria.conferir_itens(p, p.get("auditoria", {})):
            vetos.append("Auditoria sem cobertura individual das provas.")
        if not p.get("auditoria", {}).get("ok"):
            vetos.append("Auditoria não concluída ou com pendências.")
        if not p.get("contestacao", {}).get("resolvida"):
            vetos.append("Contestação sem resposta suficiente.")
        if not p.get("fontes") or any(not f["origem"] for f in p["fontes"]):
            vetos.append("Fonte do autor insuficiente.")
        if any(
            v["decisao"] == "aprovar"
            and (not v["fontes"] or not all(f["origem"] for f in v["fontes"]))
            for v in p["votos"]
        ):
            vetos.append("Aprovação sem evidência.")
        if not p.get("risco", {}).get("ok"):
            vetos.append("Risco adaptativo acima do limite ou ausente.")
        if len(externas) < 2:
            vetos.append("Menos de duas origens externas distintas.")
        p["vetos"] = list(dict.fromkeys(vetos))

    candidatas = [p for p in lista if p["simbolo"] and not p["vetos"]]
    for p in candidatas:
        g = grupo(p["simbolo"])
        if any(
            q is not p
            and (grupo(q["simbolo"]) == g or q["simbolo"] in p["risco"].get("correlatos", []))
            for q in candidatas
        ):
            p["vetos"].append("Concentração na mesma classe ou fator da rodada.")
        if any(
            (grupo(q["simbolo"]) == g or q["simbolo"] in p["risco"].get("correlatos", []))
            and hora(q["validade"]) > agora
            for q in anteriores
        ):
            p["vetos"].append("Exposição simulada já vigente nesse grupo.")
    restantes = [p for p in candidatas if not p["vetos"]]
    total = sum(p["perda_pct"] for p in [*anteriores, *restantes])
    for p in restantes:
        if total > cfg["risco_dia_pct"] + 1e-10:
            p["vetos"].append("Orçamento de risco do dia excedido.")
        else:
            p["aprovada"] = True
    return [p for p in lista if p["aprovada"]]
