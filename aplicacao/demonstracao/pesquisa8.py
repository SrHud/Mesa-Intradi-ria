"""V8. Acompanhamento contrafactual das hipóteses rejeitadas, sem capital ou ordens.

Os três conjuntos são isolados da carteira. Uma observação sem níveis não vira
posição. Só trajetórias verificáveis após a decisão produzem retorno em R.
"""

import json
from math import isclose, isfinite
import re


def migrar(db):
    """V1 para V2. DDL aditivo na trava e transação do escritor, sem replay retroativo."""
    for sql in (
        """CREATE TABLE pesquisa_planos (
          id INTEGER PRIMARY KEY, rodada INTEGER NOT NULL REFERENCES rodadas(id),
          conta TEXT NOT NULL REFERENCES contas(id), autor TEXT NOT NULL, simbolo TEXT NOT NULL,
          estrategia TEXT NOT NULL, modo TEXT NOT NULL CHECK(modo IN ('local','ia')),
          abertura_s REAL NOT NULL, decisao_s REAL NOT NULL, marca_s REAL NOT NULL,
          atualizado_s REAL NOT NULL, fechamento_s REAL,
          estado TEXT NOT NULL CHECK(estado IN ('aberta','alvo','stop','tempo','inconclusiva')),
          r REAL, r_so_spread REAL, dados TEXT NOT NULL,
          CHECK((estado='aberta')=(fechamento_s IS NULL)),
          CHECK((estado IN ('aberta','inconclusiva'))=(r IS NULL)),
          CHECK((r IS NULL)=(r_so_spread IS NULL)),
          UNIQUE(conta,autor,simbolo,abertura_s)
        ) STRICT""",
        """CREATE UNIQUE INDEX pesquisa_em_curso ON pesquisa_planos(conta,autor,simbolo)
           WHERE estado='aberta'""",
        "CREATE INDEX pesquisa_encerramento ON pesquisa_planos(conta,fechamento_s DESC)",
        """CREATE TABLE pesquisa_revisoes (
           plano INTEGER NOT NULL REFERENCES pesquisa_planos(id),
           agente TEXT NOT NULL, decisao TEXT NOT NULL CHECK(decisao IN ('aprovar','abster','vetar')),
           PRIMARY KEY(plano,agente)
           ) WITHOUT ROWID, STRICT""",
        """CREATE TABLE pesquisa_observacoes (
           id INTEGER PRIMARY KEY, rodada INTEGER NOT NULL REFERENCES rodadas(id),
           conta TEXT NOT NULL REFERENCES contas(id), autor TEXT NOT NULL, simbolo TEXT NOT NULL,
           instante_s REAL NOT NULL, dados TEXT NOT NULL,
           UNIQUE(rodada,autor,simbolo)
           ) STRICT""",
        "CREATE INDEX pesquisa_memoria ON pesquisa_observacoes(conta,instante_s DESC)",
        "PRAGMA user_version=2",
    ):
        db.execute(sql)


def _disponivel(db):
    return db is not None and db.execute("PRAGMA user_version").fetchone()[0] == 2


def desde(db, conta):
    if not _disponivel(db):
        return ()
    return db.execute(
        """SELECT simbolo,min(marca_s) FROM pesquisa_planos
       WHERE estado='aberta' AND (? IS NULL OR conta=?) GROUP BY simbolo""",
        (conta, conta),
    )


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _pares(a, chave):
    itens = a.get(chave)
    if isinstance(itens, list):
        for h in itens:
            if not isinstance(h, dict):
                continue
            autor, simbolo = h.get("autor"), h.get("simbolo")
            if (
                isinstance(autor, str)
                and isinstance(simbolo, str)
                and re.fullmatch(r"[A-Z0-9]{4,12}", simbolo)
            ):
                yield autor, simbolo, h


def _plano(p, d, t, modo):
    # Importação tardia mantém o motor da carteira como única fonte dos limites.
    from .carteira_demo import CFG, LIMITES, _positivo, _precos, _texto

    s = p["simbolo"]
    origem = p.get("origem", "rejeitada")
    bloqueios = p.get("bloqueios")
    bloqueios = [v[:400] for v in bloqueios if _texto(v)] if isinstance(bloqueios, list) else []
    # Uma aprovação redundante não é evidência de um veto ou de sinal perdido.
    if p.get("duplicada_exposicao") is True or bloqueios == [
        "Exposição já reservada por outra tese sobre o mesmo ativo."
    ]:
        return None
    if (
        p.get("aprovada") is not False
        or origem not in ("rejeitada", "experimental")
        or p.get("modo", modo) != modo
        or not _texto(p.get("estrategia"))
        or not _texto(p.get("motivo"))
        or not _precos(d, t)
        or d.get("classe") not in ("acao_br", "forex")
        or d.get("classe") != p.get("classe", d.get("classe"))
        or d.get("simbolo") != s
        or d.get("tick_utc_s") != p.get("tick_utc_s")
    ):
        return None
    ts = d["tick_utc_s"]
    validade = p.get("validade_s")
    if not _positivo(validade) or not t < validade <= ts + LIMITES["janela_min"] * 60 + 0.001:
        return None
    provas = p.get("evidencias")
    if (
        not isinstance(provas, list)
        or not provas
        or not all(
            isinstance(x, dict)
            and _texto(x.get("motivo"))
            and _texto(x.get("fonte"))
            and _positivo(x.get("instante_s"))
            and x["instante_s"] <= t + 0.001
            for x in provas
        )
    ):
        return None
    lado = p.get("lado")
    if lado not in ("compra", "venda"):
        return None
    compra = lado == "compra"
    e, stop, alvo = (p.get(k) for k in ("entrada", "stop", "alvo"))
    bid, ask = d["bid"], d["ask"]
    if (
        not all(map(_positivo, (e, stop, alvo)))
        or not isclose(e, ask if compra else bid, rel_tol=1e-10)
        or not (stop < bid < ask < alvo if compra else alvo < bid < ask < stop)
    ):
        return None
    # Entrada e saída já estão em lados opostos do livro. O adicional completa o piso.
    spread = (ask - bid) * 10000 / e
    adicional = p.get("custo_bps", 0)
    informado = p.get("custo_total_bps", 0)
    viabilidade = p.get("viabilidade")
    original = viabilidade.get("custo_total_bps", 0) if isinstance(viabilidade, dict) else 0
    if not all(
        type(v) in (int, float) and 0 <= v < 10000 for v in (adicional, informado, original)
    ):
        return None
    total = max(CFG["piso_custo_bps"][d["classe"]], spread + adicional, informado, original)
    if not isfinite(total) or total >= 10000:
        return None
    adicional = total - spread
    risco = abs(e - stop) / e + adicional / 10000
    rr = (abs(alvo - e) / e - adicional / 10000) / risco
    if not isfinite(rr):
        return None
    return dict(
        autor=p["autor"],
        simbolo=s,
        classe=d["classe"],
        estrategia=p["estrategia"][:100],
        modo=modo,
        origem=origem,
        bloqueios=bloqueios,
        motivo_rejeicao=bloqueios[0] if bloqueios else p["motivo"][:600],
        lado=lado,
        entrada=e,
        stop=stop,
        alvo=alvo,
        abertura_s=ts,
        decisao_s=t,
        validade_s=validade,
        marca_s=ts,
        bid=bid,
        ask=ask,
        preco=bid if compra else ask,
        custo_bps=adicional,
        spread_bps=spread,
        custo_total_bps=total,
        rr=rr,
        estado="aberta",
        fechamento_s=None,
        saida=None,
        lacuna=False,
        motivo_original=p["motivo"][:600],
        motivo="Aguardando ticks após a decisão.",
        r=None,
        r_so_spread=None,
    )


def registrar(db, conta, rodada, t, a, ds, relogio):
    from .carteira_demo import AUTORES, _avaliacoes, _texto

    modo = a.get("modo", "local")
    if modo not in ("local", "ia"):
        return
    for autor, s, h in _pares(a, "hipoteses"):
        if (
            autor not in AUTORES
            or not _texto(h.get("motivo"))
            or h.get("etapa") not in ("observacao", "investigacao")
            or all(h.get(k) is not None for k in ("entrada", "stop", "alvo"))
        ):
            continue
        obs = {
            k: h[k][:400]
            for k in (
                "estrategia",
                "regime",
                "motivo",
                "etapa",
                "gatilho",
                "invalida",
                "rival",
                "lado",
            )
            if _texto(h.get(k))
        }
        obs.update(autor=autor, simbolo=s, instante_s=t, modo=modo)
        db.execute(
            """INSERT INTO pesquisa_observacoes(rodada,conta,autor,simbolo,instante_s,dados)
             VALUES (?,?,?,?,?,?) ON CONFLICT(rodada,autor,simbolo) DO NOTHING""",
            (rodada, conta, autor, s, t, _json(obs)),
        )
    if not relogio:
        return
    aceitos = {(autor, s) for autor, s, p in _pares(a, "propostas") if p.get("aprovada") is True}
    for autor, s, p in _pares(a, "pesquisa"):
        if autor not in AUTORES or (autor, s) in aceitos:
            continue
        novo = _plano(p, ds.get(s, {}), t, modo)
        if novo is None:
            continue
        recente = db.execute(
            """SELECT estado,fechamento_s,abertura_s FROM pesquisa_planos
           WHERE conta=? AND autor=? AND simbolo=? ORDER BY abertura_s DESC LIMIT 1""",
            (conta, autor, s),
        ).fetchone()
        if recente and (
            recente["estado"] == "aberta"
            or max(recente["fechamento_s"], recente["abertura_s"]) >= novo["abertura_s"]
        ):
            continue
        pid = db.execute(
            """INSERT INTO pesquisa_planos(rodada,conta,autor,simbolo,estrategia,modo,
                abertura_s,decisao_s,marca_s,atualizado_s,estado,dados)
                VALUES(?,?,?,?,?,?,?,?,?,?,'aberta',?)""",
            (
                rodada,
                conta,
                autor,
                s,
                novo["estrategia"],
                modo,
                novo["abertura_s"],
                t,
                novo["marca_s"],
                t,
                _json(novo),
            ),
        ).lastrowid
        if novo["origem"] == "experimental":
            # Estudos pré-votação nunca contam como cédulas dos revisores.
            continue
        db.executemany(
            "INSERT INTO pesquisa_revisoes(plano,agente,decisao) VALUES(?,?,?)",
            ((pid, agente, decisao) for agente, decisao in _avaliacoes(p)),
        )


def acompanhar(db, conta, t, ds, marcar):
    """Mesmo trajeto da carteira. O nocional unitário só existe para calcular R."""
    linhas = db.execute(
        "SELECT id,dados FROM pesquisa_planos WHERE conta=? AND estado='aberta'", (conta,)
    ).fetchall()
    for row in linhas:
        p = json.loads(row["dados"])
        p.update(
            nocional=1.0,
            risco=abs(p["entrada"] - p["stop"]) / p["entrada"] + p["custo_bps"] / 10000,
        )
        marcar(p, ds.get(p["simbolo"], {}), t)
        for k in ("nocional", "risco", "resultado"):
            p.pop(k, None)
        if p["estado"] in ("aberta", "inconclusiva"):
            p["r"] = None
        else:
            # Contrafactual sem o adicional. A trilha principal conserva todos os custos.
            p["r_so_spread"] = (p["saida"] - p["entrada"]) / (p["entrada"] - p["stop"])
        db.execute(
            """UPDATE pesquisa_planos SET estado=?,marca_s=?,fechamento_s=?,atualizado_s=?,
           r=?,r_so_spread=?,dados=? WHERE id=? AND conta=? AND estado='aberta'""",
            (
                p["estado"],
                p["marca_s"],
                p["fechamento_s"],
                t,
                p["r"],
                p["r_so_spread"],
                _json(p),
                row["id"],
                conta,
            ),
        )


# Autores distintos podem registrar o mesmo ativo no mesmo milissegundo.
# Expor também o número de marcas únicas evita confundi-los com testes independentes.
_METRICAS = """count(*) propostas,
   count(distinct simbolo || ':' || cast(round(abertura_s*1000) AS integer))
     FILTER(WHERE r IS NOT NULL) marcas_distintas,
   count(*) FILTER(WHERE estado='aberta') abertas,
   count(*) FILTER(WHERE estado='inconclusiva') inconclusivas,
   count(r) fechadas,
   count(*) FILTER(WHERE r>0) ganhos,
   count(*) FILTER(WHERE r<0) perdas,
   count(*) FILTER(WHERE estado='alvo') alvos,
   coalesce(sum(r),0) r_total,
   avg(r) r_medio,
   avg(r_so_spread) r_medio_so_spread,
   count(distinct cast((decisao_s-10800)/86400 AS integer)) FILTER(WHERE r IS NOT NULL) dias"""


def _metricas(linha):
    dados = dict(linha)
    n = dados["fechadas"]
    dados["acerto_pct"] = 100 * dados["ganhos"] / n if n else None
    dados["alvo_pct"] = 100 * dados["alvos"] / n if n else None
    return dados


def resumo(db, conta, t):
    out = dict(
        propostas=0,
        abertas=0,
        fechadas=0,
        inconclusivas=0,
        observacoes=0,
        marcas_distintas=0,
        ganhos=0,
        perdas=0,
        alvos=0,
        dias=0,
        acerto_pct=None,
        alvo_pct=None,
        r_medio=None,
        r_total=0.0,
        r_medio_so_spread=None,
        grupos=[],
        grupos_experimentais=[],
        revisores=[],
        posicoes=[],
        historico=[],
        hipoteses=[],
    )
    if not conta or not _disponivel(db):
        return out
    # A data de processamento impede usar um desfecho de que a mesa ainda não sabia.
    args = (conta, t)
    out.update(
        _metricas(
            db.execute(
                "SELECT "
                + _METRICAS
                + """
        FROM pesquisa_planos WHERE conta=? AND atualizado_s<=?""",
                args,
            ).fetchone()
        )
    )
    for r in db.execute(
        "SELECT autor,estrategia,modo,coalesce(json_extract(dados,'$.origem'),'rejeitada') origem,"
        + _METRICAS
        + """
        FROM pesquisa_planos WHERE conta=? AND atualizado_s<=?
        GROUP BY autor,estrategia,modo,origem ORDER BY fechadas DESC,autor,estrategia,modo""",
        args,
    ):
        chave = "grupos_experimentais" if r["origem"] == "experimental" else "grupos"
        out[chave].append(_metricas(r))
    out["revisores"] = [
        dict(x)
        for x in db.execute(
            """
        SELECT v.agente, count(*) avaliacoes,
               sum(v.decisao='vetar') vetos, sum(v.decisao='abster') abstencoes,
               count(p.r) FILTER(WHERE v.decisao='vetar') vetos_medidos,
               count(*) FILTER(WHERE v.decisao='vetar' AND p.r<0) vetos_com_perda,
               count(*) FILTER(WHERE v.decisao='vetar' AND p.r>0) vetos_com_ganho
        FROM pesquisa_planos p JOIN pesquisa_revisoes v ON p.id=v.plano
        WHERE p.conta=? AND p.atualizado_s<=? GROUP BY v.agente ORDER BY v.agente""",
            args,
        )
    ]
    out["posicoes"] = [
        dict(json.loads(x["dados"]), id=x["id"])
        for x in db.execute(
            """
        SELECT id,dados FROM pesquisa_planos WHERE conta=? AND atualizado_s<=?
        AND estado='aberta' ORDER BY id DESC""",
            args,
        )
    ]
    out["historico"] = [
        dict(json.loads(x["dados"]), id=x["id"])
        for x in db.execute(
            """
        SELECT id,dados FROM pesquisa_planos WHERE conta=? AND atualizado_s<=?
        AND fechamento_s IS NOT NULL ORDER BY fechamento_s DESC,id DESC LIMIT 60""",
            args,
        )
    ]
    out["observacoes"] = db.execute(
        """SELECT count(*) FROM pesquisa_observacoes
        WHERE conta=? AND instante_s<=?""",
        args,
    ).fetchone()[0]
    out["hipoteses"] = [
        json.loads(x[0])
        for x in db.execute(
            """
        SELECT dados FROM pesquisa_observacoes WHERE conta=? AND instante_s<=?
        ORDER BY instante_s DESC,id DESC LIMIT 60""",
            args,
        )
    ]
    return out
