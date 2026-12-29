"""Observação pública agregada. As janelas de cada canal têm denominadores próprios."""

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import motor as m
import quantitativo as q
import radar
from observacao4 import _resultado
from social4 import _comparar


def enriquecer(social, dados, docs, hist, agora):
    corte = m.hora(social.get("consultado_em"))
    if not corte or corte > agora:
        return
    resultados = {}
    antigos = []
    for r in reversed(hist[-60:]):
        t = m.hora(r.get("social", {}).get("consultado_em"))
        if (
            t
            and timedelta(minutes=1) <= corte - t <= timedelta(hours=24)
            and m.hora(r["fim"]) <= corte
        ):
            antigos.append((t, r["social"].get("ativos", {})))
    for s, x in social.get("ativos", {}).items():
        d = dados.get(s, {})
        base = x.get("mencoes")
        xs = x.get("x") or {}
        reddit = x.get("reddit") or {}
        bsky = x.get("bluesky")
        if not (base or xs or bsky or reddit or x.get("alerta")):
            continue
        serie = [
            (t, prev[s]["mencoes"])
            for t, prev in antigos
            if type(prev.get(s, {}).get("mencoes")) is int
        ]
        delta = horas = None
        if serie and type(base) is int:
            delta = base - serie[0][1]
            horas = round((corte - serie[0][0]).total_seconds() / 60, 1)
        velocidade = None
        arr = xs.get("por_minuto") or []
        if len(arr) == 10 and all(type(i) is int and i >= 0 for i in arr) and sum(arr) >= 10:
            velocidade = round(sum(arr[-3:]) / 3 - sum(arr[:7]) / 7, 2)
        canais = []
        if base:
            canais.append("Ranking")
        if xs.get("atual"):
            canais.append("X")
        if bsky:
            canais.append("Bluesky")
        if reddit.get("mencoes"):
            canais.append("Reddit")
        # Ranking de Reddit e Reddit manual têm possível sobreposição.
        distintos = len({"Reddit" if i == "Ranking" else i for i in canais})
        riscos = []
        if x.get("risco_repeticao"):
            riscos.append("Textos repetidos")
        if (
            reddit.get("autores")
            and reddit.get("mencoes", 0) >= 10
            and reddit["autores"] / reddit["mencoes"] <= 0.3
        ):
            riscos.append("Poucos autores distintos")
        precos = d.get("variacao_15m_pct") if d.get("valido") else None
        tom = x.get("sentimento")
        if tom is not None and precos is not None and tom * precos < 0:
            riscos.append("Tom e preço em sentidos opostos")
        jornal = [e for e in docs if e.get("simbolo") == s and not e.get("agenda")]
        sinais = {
            "simbolo": s,
            "canais": canais,
            "redes": distintos,
            "variacao_contagem": delta,
            "intervalo_min": horas,
            "aceleracao_x": velocidade,
            "avisos": riscos,
            "autores": reddit.get("autores"),
            "preco_pct": precos,
            "alerta": x.get("alerta", False),
            "noticias": len(jornal),
            "primarios": sum(not bool(e.get("pista")) for e in jornal),
            "observacao": not d.get("valido"),
            "prioridade": bool(x.get("alerta") and not riscos and distintos >= 2),
        }
        if (
            x.get("alerta")
            or x.get("risco_repeticao")
            or riscos
            or distintos >= 2
            or d.get("selecionado")
        ):
            resultados[s] = sinais
            if d.get("social") is not None:
                d["social"]["cruzamento5"] = sinais
    social["convergencia5"] = resultados


def _amostra(ativo, canal, obs):
    """Contagens comparáveis. O ranking é uma fotografia de 24 h, o X usa 5 min fechados."""
    if canal == "Ranking":
        dados, atual, fim = ativo, ativo.get("mencoes"), obs
    elif canal == "X":
        dados = ativo.get("x") or {}
        atual, fim = dados.get("atual"), m.hora(dados.get("fim"))
        if not fim or fim > obs:
            return None
    else:
        return None
    base = dados.get("anterior")
    if type(base) is not int or base < 5 or type(atual) is not int or atual < 0:
        return None
    _, alerta = _comparar(atual, base)
    if canal == "X" and dados.get("alerta") is not alerta:
        return None
    return {"anterior": base, "atual": atual, "fim": fim, "alerta": alerta}


def _candidatos(hist, corte):
    vistos = set()
    for r in hist[-60:]:
        social = r.get("social") or {}
        obs = m.hora(social.get("consultado_em"))
        fim = m.hora(r.get("fim"))
        if not obs or not fim or obs > fim or fim > corte:
            continue
        mercado = r.get("mercado", {})
        src = social.get("ativos") or {}
        for s, x in src.items():
            d = mercado.get(s, {})
            abre = m.hora(d.get("inicio_sessao"))
            if (
                not x.get("alerta")
                or d.get("classe") not in ("acao_us", "acao_br")
                or not abre
                or d.get("sessao") != "fora"
                or d.get("valido")
                or d.get("somente_referencia")
                or not fim < abre <= fim + timedelta(days=4)
                or (s, abre) in vistos
            ):
                continue
            vistos.add((s, abre))
            # Congelar a escolha sem consultar retornos ou a disponibilidade de um controle.
            # Quando ambos alertam, o ranking tem precedência, sempre na mesma rodada.
            canal, amostra = None, {}
            for nome in ("Ranking", "X"):
                sinal = _amostra(x, nome, obs)
                if sinal and sinal["alerta"]:
                    canal, amostra = nome, sinal
                    break
            pares = []
            for p, v in src.items():
                a = mercado.get(p, {})
                if (
                    not amostra
                    or v.get("alerta") is not False
                    or a.get("classe") != d.get("classe")
                    or a.get("somente_referencia")
                    or a.get("sessao") != "fora"
                    or a.get("valido")
                    or m.hora(a.get("inicio_sessao")) != abre
                    or not d.get("moeda")
                    or a.get("moeda") != d.get("moeda")
                    or p == s
                ):
                    continue
                par = _amostra(v, canal, obs)
                if par and not par["alerta"] and par["fim"] == amostra["fim"]:
                    pares.append((abs(par["anterior"] - amostra["anterior"]), p))
            yield {
                "simbolo": s,
                "controle": min(pares)[1] if pares else None,
                "observado": m.iso(obs),
                "abre": m.iso(abre),
                "canal": canal,
                "janela_min": {"Ranking": 1440, "X": 5}.get(canal),
                "mencoes": amostra.get("atual"),
                "anterior": amostra.get("anterior"),
                "origem": r.get("id"),
                "resultado": None,
                "referencia": None,
            }


def _completo(registro):
    return all(
        type(registro.get(k)) in (int, float) and abs(registro[k]) < 1e14 for k in ("5", "15", "30")
    )


def _ler_cache(arq):
    try:
        bruto = json.loads(arq.read_text(encoding="utf8"))
    except (ValueError, OSError):
        return {}
    if not isinstance(bruto, dict):
        return {}
    cache = {}
    for k, v in bruto.items():
        if not isinstance(v, dict):
            continue
        if _completo(v) and m.hora(v.get("corte")):
            cache[k] = {campo: v[campo] for campo in ("5", "15", "30", "corte")}
        elif m.hora(v.get("tentativa")):
            cache[k] = {"tentativa": v["tentativa"]}
    return cache


def abertura(hist, raiz, corte, consultar=False):
    """Seleciona o controle na fotografia anterior à abertura, nunca após observar o retorno."""
    arq = Path(raiz) / "historico" / "aberturas5.cache"
    cache = _ler_cache(arq)
    fila = list(_candidatos(hist, corte))[-60:]
    pendentes = {}
    for item in fila:
        t = m.hora(item["abre"])
        if corte < t + timedelta(minutes=30):
            item["estado"] = "Aguardando abertura" if corte < t else "Janela em formação"
            continue
        item["estado"] = "Sem série posterior"
        for campo in ("resultado", "referencia"):
            s = item["simbolo"] if campo == "resultado" else item["controle"]
            if not s:
                continue
            k = sha256((item["abre"] + "|" + s).encode()).hexdigest()
            anterior = cache.get(k, {})
            conhecido = m.hora(anterior.get("corte"))
            if (
                conhecido
                and t + timedelta(minutes=30) <= conhecido <= corte
                and _completo(anterior)
            ):
                item[campo] = anterior
            elif consultar and corte - t < timedelta(days=7):
                pendentes.setdefault(k, (s, t, []))[2].append((item, campo))
    # Uma série pode servir a vários pares. Atender primeiro as inéditas e depois
    # as tentativas mais antigas, sem que seis lacunas bloqueiem as demais rodadas.
    ordem = {k: i for i, k in enumerate(cache)}

    def prioridade(k):
        ultima = m.hora(cache.get(k, {}).get("tentativa"))
        return ultima is not None, ultima, ordem.get(k, 0)

    jobs = {k: pendentes[k] for k in sorted(pendentes, key=prioridade)[:6]}
    if jobs:

        def avaliar(par):
            s, t, _ = par
            try:
                barras = q.velas_fechadas(
                    radar.recuperar(s, t, t + timedelta(minutes=30)), 60, corte.timestamp()
                )
                retorno = {str(w): _resultado(barras, int(t.timestamp()), w) for w in (5, 15, 30)}
                if _completo(retorno):
                    return dict(retorno, corte=m.iso(corte))
            except (ValueError, KeyError, OSError, RuntimeError, TypeError, OverflowError):
                return None

        with ThreadPoolExecutor(max_workers=3) as pool:
            for k, r in zip(jobs, pool.map(avaliar, jobs.values()), strict=True):
                cache.pop(k, None)
                cache[k] = r or {"tentativa": m.iso(corte)}
                if r:
                    for item, campo in jobs[k][2]:
                        item[campo] = r
        from mesa import gravar_json

        gravar_json(arq, dict(list(cache.items())[-800:]))
    for item in fila:
        if item["resultado"]:
            item["estado"] = "Comparável" if item["referencia"] else "Sem par coberto"
            if item["referencia"]:
                item["excesso_pp"] = round(item["resultado"]["30"] - item["referencia"]["30"], 5)
    return {
        "linhas": fila[::-1],
        "estados": dict(Counter(i["estado"] for i in fila)),
        "metodo": "Primeiro alerta antes da sessão. Par sem alerta da mesma classe, moeda e abertura, com base anterior mais próxima no mesmo canal e janela. Ranking de 24 h tem precedência sobre X de 5 min quando ambos alertam. Retorno bruto desde a abertura, sem ajuste de liquidez, execução ou causalidade.",
    }
