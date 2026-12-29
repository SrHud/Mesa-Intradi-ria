"""Carteira de estudo do demonstrador. Nunca acessa o MT5 nem o banco da mesa.

O saldo é expresso em unidades fictícias. Exposição é nocional e não representa
lotes, alavancagem, margem ou conversão cambial. A saída usa o lado executável
de cada cotação, em ordem cronológica, sem inferir uma trajetória a partir de velas.
"""

from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from math import isfinite, isclose
from pathlib import Path
import re
import sqlite3
from time import time

from . import pesquisa8

AUTORES = ("scout", "macro", "noticias", "tecnico", "sentimento", "risco")
APOIO = ("quantitativo", "auditor", "advogado", "professor")
EQUIPE = AUTORES + APOIO
CAPITAL = 10_000.0
APP = 0x444D4F37
CFG = json.loads((Path(__file__).resolve().parents[1] / "parametros.json").read_bytes())
LIMITES = {
    k: min(float(CFG[k]), v)
    for k, v in dict(
        idade_max_s=15,
        janela_min=30,
        exposicao_max_pct=10,
        risco_max_pct=0.25,
        estresse_max_pct=0.5,
        risco_dia_pct=1,
    ).items()
}
RR = max(2.0, float(CFG["rr_min"]))
_DDL = f"""
CREATE TABLE IF NOT EXISTS contas(
    id TEXT PRIMARY KEY, atualizado REAL NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS rodadas(
    id INTEGER PRIMARY KEY, conta TEXT NOT NULL REFERENCES contas(id),
    instante REAL NOT NULL, chave TEXT NOT NULL, analise TEXT NOT NULL,
    UNIQUE(conta,chave)
) STRICT;
CREATE INDEX IF NOT EXISTS por_conta ON rodadas(conta,id);
CREATE TABLE IF NOT EXISTS propostas(
    id INTEGER PRIMARY KEY, rodada INTEGER NOT NULL REFERENCES rodadas(id),
    autor TEXT NOT NULL, aprovada INTEGER NOT NULL CHECK(aprovada IN (0,1)),
    dados TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS por_rodada ON propostas(rodada,id);
CREATE TABLE IF NOT EXISTS avaliacoes(
    proposta INTEGER NOT NULL REFERENCES propostas(id), agente TEXT NOT NULL,
    decisao TEXT NOT NULL, PRIMARY KEY(proposta,agente)
) STRICT, WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS posicoes(
    id INTEGER PRIMARY KEY REFERENCES propostas(id), conta TEXT NOT NULL REFERENCES contas(id),
    simbolo TEXT NOT NULL, estado TEXT NOT NULL CHECK(estado IN ('aberta','alvo','stop','tempo','inconclusiva')),
    marca_s REAL NOT NULL, abertura_s REAL NOT NULL, fechamento_s REAL,
    risco REAL NOT NULL, resultado REAL, r REAL, dados TEXT NOT NULL,
    UNIQUE(conta,simbolo,abertura_s)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS uma_por_ativo ON posicoes(conta,simbolo) WHERE estado='aberta';
CREATE INDEX IF NOT EXISTS desfechos ON posicoes(conta,fechamento_s DESC);
PRAGMA application_id={APP};
PRAGMA user_version=1;
"""


def _conta(v):
    return isinstance(v, str) and re.fullmatch(r"[0-9a-fA-F]{32}", v) is not None


def _positivo(v):
    return type(v) in (int, float) and 0 < v < 1e15 and isfinite(v)


def _texto(v):
    return isinstance(v, str) and bool(v.strip())


def _lista(v):
    return v if isinstance(v, list) else []


def _sanear(v):
    if isinstance(v, dict):
        return {
            k: _sanear(x)
            for k, x in v.items()
            if isinstance(k, str)
            and k.lower()
            not in {
                "conta",
                "conta_id",
                "login",
                "account",
                "account_info",
                "account_id",
                "server",
                "servidor",
                "password",
                "senha",
                "token",
                "api_key",
                "chave_api",
                "terminal",
                "credenciais",
            }
        }
    if isinstance(v, (list, tuple)):
        return [_sanear(x) for x in v]
    if v is None or type(v) in (bool, str, int) or (isinstance(v, float) and isfinite(v)):
        return v
    return None


def _json(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


@contextmanager
def _banco(arquivo, gravar=False):
    arq = Path(arquivo).resolve()
    if not gravar and not arq.exists():
        yield None
        return
    if gravar:
        arq.parent.mkdir(exist_ok=True, parents=True)
    uri = arq.as_uri() + ("?mode=rwc" if gravar else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=4, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if not gravar:
            db.execute("PRAGMA query_only=ON")
        else:
            db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE" if gravar else "BEGIN")
        try:
            # Verificar, criar e migrar sob uma única trava. executescript faria COMMIT
            # antecipado e um segundo processo poderia refazer a versão 1 no intervalo.
            if (
                gravar
                and db.execute("PRAGMA application_id").fetchone()[0] == 0
                and not db.execute("SELECT 1 FROM sqlite_master").fetchone()
            ):
                for sql in _DDL.split(";"):
                    if sql.strip():
                        db.execute(sql)
            versao = db.execute("PRAGMA user_version").fetchone()[0]
            if db.execute("PRAGMA application_id").fetchone()[0] != APP or versao not in (1, 2):
                raise ValueError("Arquivo incompatível com a carteira de demonstração.")
            if gravar and versao == 1:
                pesquisa8.migrar(db)
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def desde(arquivo, conta_id=None):
    """O terminal pode ler o menor intervalo comum antes de identificar a conta."""
    with _banco(arquivo) as c:
        if c is None:
            return {}
        marcas = dict(
            c.execute(
                """SELECT simbolo,min(marca_s) FROM posicoes
            WHERE estado='aberta' AND (? IS NULL OR conta=?) GROUP BY simbolo""",
                (conta_id, conta_id),
            )
        )
        # O estudo jamais antecipa a âncora das posições da carteira oficial.
        for simbolo, instante in pesquisa8.desde(c, conta_id):
            marcas.setdefault(simbolo, instante)
        return marcas


def _instante(agora_s):
    t = time() if agora_s is None else agora_s
    if not _positivo(t):
        raise ValueError("Instante da simulação inválido.")
    return t


def _pregao(t):
    return ((t - 10800) // 86400) * 86400 + 10800


def _precos(d, t):
    ts, bid, ask = (d.get(k) for k in ("tick_utc_s", "bid", "ask"))
    return (
        d.get("apto") is True
        and _positivo(ts)
        and -0.001 <= t - ts <= LIMITES["idade_max_s"]
        and _positivo(bid)
        and _positivo(ask)
        and bid < ask
    )


def _tick(x):
    return isinstance(x, (list, tuple)) and len(x) == 3 and all(map(_positivo, x)) and x[1] < x[2]


def _trajeto(p, d, t):
    """Recorta na âncora da própria posição, inclusive em visitas alternadas de contas."""
    if not _precos(d, t) or d.get("completo") is not True:
        return None
    inicio = p["marca_s"]
    anterior = [inicio, p["bid"], p["ask"]]
    ancora = d.get("ancora")
    if not _tick(ancora) or d.get("desde_s", ancora[0]) != ancora[0] or ancora[0] > inicio:
        return None
    lote = _lista(d.get("ticks"))
    ultimo = ancora
    recorte = 0
    for i, x in enumerate(lote):
        if not _tick(x) or x[0] < ultimo[0] or x[0] <= ancora[0]:
            return None
        ultimo = x
        if x[0] <= inicio:
            recorte = i + 1
    if list(ultimo) != [d["tick_utc_s"], d["bid"], d["ask"]]:
        return None
    if list(lote[recorte - 1] if recorte else ancora) != anterior:
        return None
    return lote[recorte:]


def _marcar(p, preco):
    sinal = 1 if p["lado"] == "compra" else -1
    retorno = sinal * (preco - p["entrada"]) / p["entrada"] - p["custo_bps"] / 10000
    p.update(preco=preco, resultado=p["nocional"] * retorno)
    p["r"] = p["resultado"] / p["risco"]


def _acompanhar(p, d, t):
    if (
        _precos(d, t)
        and [d["tick_utc_s"], d["bid"], d["ask"]] == [p["marca_s"], p["bid"], p["ask"]]
        and t < p["validade_s"]
    ):
        # Reconsultar a mesma marca não significa perda de cobertura.
        return
    lote = _trajeto(p, d, t)
    if lote is None:
        p.update(lacuna=True, motivo="Cobertura de ticks incompleta. Aguardando nova leitura.")
        if t >= p["validade_s"]:
            p.update(
                estado="inconclusiva",
                motivo="Janela vencida sem cobertura completa dos ticks.",
                fechamento_s=t,
                resultado=None,
                r=None,
            )
        return
    p.update(lacuna=False, motivo="Acompanhando ticks confirmados.")
    compra = p["lado"] == "compra"
    for ts, bid, ask in lote:
        p.update(marca_s=ts, bid=bid, ask=ask)
        if ts <= p.get("decisao_s", 0):
            # Não atribuir ao estudo movimentos entre o tick-base e a decisão.
            continue
        preco = bid if compra else ask
        _marcar(p, preco)
        if preco <= p["stop"] if compra else preco >= p["stop"]:
            p.update(estado="stop", motivo="Stop pelo preço observado, incluindo salto adverso.")
        elif ts >= p["validade_s"]:
            p.update(estado="tempo", motivo="Fim da janela no primeiro preço disponível.")
        elif preco >= p["alvo"] if compra else preco <= p["alvo"]:
            # Uma oferta favorável além do alvo não garante ganho extra.
            _marcar(p, p["alvo"])
            p.update(estado="alvo", motivo="Alvo alcançado no lado de saída.")
        if p["estado"] != "aberta":
            p.update(fechamento_s=ts, saida=p["preco"])
            return
    if t >= p["validade_s"] and p["marca_s"] < p["validade_s"]:
        p.update(lacuna=True, motivo="Aguardando primeiro tick após o prazo.")


def _persistir(db, conta, p):
    db.execute(
        """INSERT INTO posicoes(id,conta,simbolo,estado,marca_s,abertura_s,fechamento_s,risco,resultado,r,dados)
        VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
        estado=excluded.estado,marca_s=excluded.marca_s,fechamento_s=excluded.fechamento_s,
        resultado=excluded.resultado,r=excluded.r,dados=excluded.dados""",
        (
            p["id"],
            conta,
            p["simbolo"],
            p["estado"],
            p["marca_s"],
            p["abertura_s"],
            p["fechamento_s"],
            p["risco"],
            p["resultado"],
            p["r"],
            _json(p),
        ),
    )


def _abertas(db, conta):
    return [
        json.loads(r[0])
        for r in db.execute(
            "SELECT dados FROM posicoes WHERE conta=? AND estado='aberta' ORDER BY id DESC",
            (conta,),
        )
    ]


def _recursos(db, conta, t):
    abertas = _abertas(db, conta) if db is not None else []
    realizado = perdido = 0.0
    if db is not None:
        realizado, perdido = db.execute(
            """SELECT coalesce(sum(resultado),0),
              coalesce(sum(CASE WHEN fechamento_s>=? THEN
                CASE WHEN estado='inconclusiva' THEN risco ELSE max(0,-resultado) END ELSE 0 END),0)
            FROM posicoes WHERE conta=? AND fechamento_s IS NOT NULL""",
            (_pregao(t), conta),
        ).fetchone()
    saldo = CAPITAL + realizado
    aberto = sum(p["resultado"] for p in abertas)
    reservado = sum(p["risco"] for p in abertas)
    # Um orçamento estável não desconta duas vezes o spread já provisionado.
    base = max(0.0, min(CAPITAL, saldo))
    dia = 100 * (perdido + reservado) / base if base > 0 else 100.0
    exp = (
        max(
            sum(p["exposicao_pct"] for p in abertas),
            sum(p["nocional"] for p in abertas) * 100 / base,
        )
        if base > 0
        else 100.0
    )
    return dict(
        capital_inicial=CAPITAL,
        saldo=saldo,
        patrimonio=saldo + aberto,
        resultado=realizado,
        resultado_aberto=aberto,
        exposicao_pct=exp,
        risco_dia_pct=dia,
        risco_disponivel_pct=max(0.0, LIMITES["risco_dia_pct"] - dia),
        posicoes=abertas,
        abertas=len(abertas),
    )


def _cedulas(lista, esperados):
    if not isinstance(lista, list) or any(not isinstance(x, dict) for x in lista):
        return False
    return (
        len(lista) == len(esperados)
        and {str(x.get("agente")) for x in lista} == esperados
        and all(
            x.get("decisao") == "aprovar" and _texto(x.get("motivo")) and not _pendente(x)
            for x in lista
        )
    )


def _pendente(p):
    return any(
        p.get(k)
        for k in ("objecao", "objecoes", "objeção", "objeções", "pendencias", "vetos", "bloqueios")
    )


def _candidata(p, d, t, rec):
    autor, s, esq = p.get("autor"), p.get("simbolo"), p.get("lado")
    if autor not in AUTORES or not _texto(s) or esq not in ("compra", "venda"):
        return None, "Autor, ativo ou lado inválido."
    if p.get("aprovada") is not True or _pendente(p) or not _texto(p.get("motivo")):
        return None, "Não houve aprovação sem pendências."
    if "parecer_ia" in p and (
        not isinstance(p["parecer_ia"], dict) or p["parecer_ia"].get("decisao") != "aprovar"
    ):
        return None, "O autor não confirmou a tese."
    if not _cedulas(p.get("votos"), set(AUTORES) - {autor}):
        return None, "Exigidas cinco aprovações distintas sem voto próprio."
    if not _cedulas(p.get("auxiliares"), set(APOIO)):
        return None, "Os quatro auxiliares precisam validar a tese."
    provas = _lista(p.get("evidencias"))
    if not provas or not all(
        isinstance(e, dict)
        and _texto(e.get("fonte"))
        and _texto(e.get("motivo"))
        and _positivo(e.get("instante_s"))
        and e["instante_s"] <= t + 0.001
        for e in provas
    ):
        return None, "Prova incompleta ou posterior à decisão."
    if not _precos(d, t) or d.get("classe") not in ("forex", "acao_br"):
        return None, "Cotação inelegível, atrasada ou inválida."
    if (
        p.get("tick_utc_s", d["tick_utc_s"]) != d["tick_utc_s"]
        or p.get("classe", d["classe"]) != d["classe"]
    ):
        return None, "A proposta foi calculada sobre outro retrato."
    if any(x["simbolo"] == s for x in rec["posicoes"]):
        return None, "Já existe posição aberta neste ativo."
    if any(x["lacuna"] for x in rec["posicoes"]):
        return None, "Exposição com lacuna de cobertura. Aguarde reconciliação."
    e, stop, alvo = (p.get(k) for k in ("entrada", "stop", "alvo"))
    compra = esq == "compra"
    bid, ask = d["bid"], d["ask"]
    if not all(map(_positivo, (e, stop, alvo))) or not isclose(
        e, ask if compra else bid, rel_tol=1e-10
    ):
        return None, "Entrada incompatível com o preço de execução."
    if not (stop < bid < ask < alvo if compra else alvo < bid < ask < stop):
        return None, "Níveis incompatíveis ou stop já atingido."
    ts = d["tick_utc_s"]
    validade = p.get("validade_s", ts + LIMITES["janela_min"] * 60)
    if not _positivo(validade) or not t < validade <= ts + LIMITES["janela_min"] * 60 + 0.001:
        return None, "Janela vencida ou maior que a permitida."
    spread = (ask - bid) * 10000 / e
    adicional = p.get("custo_bps", 0)
    if adicional != 0 and not _positivo(adicional):
        return None, "Custo inválido."
    piso = float(CFG["piso_custo_bps"][d["classe"]])
    custo = max(adicional, piso - spread, 0.0) / 10000
    distancia = abs(e - stop) / e
    perda = distancia + custo
    estresse = 2 * distancia + custo
    rr = (abs(alvo - e) / e - custo) / perda
    if not isfinite(rr) or rr + 1e-10 < RR:
        return None, "Relação líquida abaixo do mínimo."
    base = min(CAPITAL, rec["saldo"], rec["patrimonio"])
    teto = min(
        LIMITES["exposicao_max_pct"] - rec["exposicao_pct"],
        LIMITES["risco_max_pct"] / perda,
        LIMITES["estresse_max_pct"] / estresse,
        rec["risco_disponivel_pct"] / perda,
    )
    exp = p.get("exposicao_pct", teto)
    if base <= 0 or not _positivo(exp) or teto <= 1e-9 or exp > teto + 1e-8:
        return None, "Exposição, risco por tese, estresse ou orçamento diário excedido."
    nocional = exp * base / 100
    x = dict(
        autor=autor,
        simbolo=s,
        lado=esq,
        entrada=e,
        stop=stop,
        alvo=alvo,
        abertura_s=ts,
        validade_s=validade,
        marca_s=ts,
        bid=bid,
        ask=ask,
        exposicao_pct=exp,
        risco_pct=exp * perda,
        nocional=nocional,
        risco=nocional * perda,
        custo_bps=custo * 10000,
        spread_bps=spread,
        rr=rr,
        estado="aberta",
        fechamento_s=None,
        saida=None,
        lacuna=False,
        motivo="Aguardando ticks posteriores à entrada.",
    )
    _marcar(x, bid if compra else ask)
    return x, "Posição fictícia aberta."


def _avaliacoes(p):
    autor = p.get("autor")
    for chave, grupo in (("votos", AUTORES), ("auxiliares", APOIO)):
        itens = [x for x in _lista(p.get(chave)) if isinstance(x, dict)]
        for agente in grupo:
            cedulas = [x for x in itens if x.get("agente") == agente]
            if len(cedulas) == 1 and autor != agente:
                decisao = cedulas[0].get("decisao")
                if decisao in ("aprovar", "abster", "vetar"):
                    yield agente, decisao


def _analise(db, conta, t, a, ds, chave, avisos, relogio):
    if not isinstance(a, dict):
        raise ValueError("Análise da demonstração inválida.")
    a = _sanear(a)
    agentes = _lista(a.get("agentes"))
    equipe = len(agentes) == 10 and {
        str(x.get("id")) for x in agentes if isinstance(x, dict)
    } == set(EQUIPE)
    propostas = _lista(a.get("propostas"))
    if not all(isinstance(p, dict) for p in propostas):
        raise ValueError("Formato inválido de proposta.")
    id_rodada = db.execute(
        """INSERT INTO rodadas(conta,instante,chave,analise) VALUES (?,?,?,?)
        ON CONFLICT(conta,chave) DO NOTHING""",
        (conta, t, chave, _json(a)),
    )
    if not id_rodada.rowcount:
        avisos.append("Esta amostra já foi analisada. Nenhuma proposta repetida.")
        return
    autores = Counter(str(p.get("autor")) for p in propostas)
    for p in propostas:
        autor, s = str(p.get("autor", "")), str(p.get("simbolo", ""))
        nova = None
        if not relogio:
            motivo = "Relógio não confirmado."
        elif not equipe or len(propostas) > 6 or autores[autor] > 1:
            motivo = "Equipe incompleta ou proposta repetida pelo mesmo autor."
        else:
            nova, motivo = _candidata(p, ds.get(s, {}), t, _recursos(db, conta, t))
            if (
                nova
                and db.execute(
                    """SELECT 1 FROM posicoes WHERE conta=? AND simbolo=?
                AND (abertura_s>=? OR fechamento_s>=?) LIMIT 1""",
                    (conta, s, nova["abertura_s"], nova["abertura_s"]),
                ).fetchone()
            ):
                nova, motivo = None, "É necessária uma cotação posterior ao encerramento anterior."
        registro = dict(
            p,
            aprovada_agentes=p.get("aprovada") is True,
            aprovada=nova is not None,
            motivo_carteira=motivo,
            instante_s=t,
        )
        pid = db.execute(
            "INSERT INTO propostas(rodada,autor,aprovada,dados) VALUES (?,?,?,?)",
            (id_rodada.lastrowid, autor, nova is not None, _json(registro)),
        ).lastrowid
        db.executemany(
            "INSERT INTO avaliacoes(proposta,agente,decisao) VALUES (?,?,?)",
            ((pid, agente, decisao) for agente, decisao in _avaliacoes(p)),
        )
        if nova:
            _persistir(db, conta, dict(nova, id=pid))
        elif p.get("aprovada") is True:
            avisos.append(f"{s} · {motivo}")
    pesquisa8.registrar(db, conta, id_rodada.lastrowid, t, a, ds, relogio)


def _totais():
    return dict(
        rodadas=0,
        propostas=0,
        aprovadas=0,
        rejeitadas=0,
        votos=0,
        avaliacoes=0,
        participacoes=0,
        vetos=0,
        abstencoes=0,
        abertas=0,
        fechadas=0,
        inconclusivas=0,
        ganhos=0,
        perdas=0,
        acerto_pct=None,
        r_total=0.0,
        r_medio=None,
        resultado=0.0,
    )


def _resumo(db, conta, t):
    perf = {a: dict(_totais(), id=a, tipo="autor" if a in AUTORES else "auxiliar") for a in EQUIPE}
    out = dict(
        _totais(),
        agentes=list(perf.values()),
        ultimas=[],
        historico=[],
        avisos=[],
        ultima_analise=None,
    )
    out.update(_recursos(db, conta, t))
    out["pesquisa"] = pesquisa8.resumo(db, conta, t)
    if db is None or not conta:
        return out
    out["rodadas"] = db.execute("SELECT count(*) FROM rodadas WHERE conta=?", (conta,)).fetchone()[
        0
    ]
    ultima = db.execute(
        "SELECT analise FROM rodadas WHERE conta=? ORDER BY id DESC LIMIT 1", (conta,)
    ).fetchone()
    if ultima:
        out["ultima_analise"] = json.loads(ultima[0])
    out["registros"] = [
        dict(x)
        for x in db.execute(
            """
        SELECT instante, json_extract(analise,'$.modo') modo,
               json_extract(analise,'$.avaliados') avaliados,
               json_extract(analise,'$.total') total,
               json_extract(analise,'$.votos') votos,
               json_array_length(analise,'$.propostas') propostas,
               (SELECT count(*) FROM propostas p WHERE p.rodada=r.id AND aprovada=1) AS entradas
        FROM rodadas r WHERE conta=? ORDER BY id DESC LIMIT 30""",
            (conta,),
        )
    ]
    out["ultimas"] = [
        dict(json.loads(x["dados"]), proposta_id=x["id"])
        for x in db.execute(
            """SELECT p.* FROM propostas p JOIN rodadas r ON p.rodada=r.id WHERE r.conta=?
           ORDER BY p.id DESC LIMIT 30""",
            (conta,),
        )
    ]
    out["historico"] = [
        json.loads(x[0])
        for x in db.execute(
            """SELECT dados FROM posicoes
        WHERE conta=? AND fechamento_s IS NOT NULL ORDER BY fechamento_s DESC,id DESC LIMIT 50""",
            (conta,),
        )
    ]
    for x in db.execute(
        """SELECT p.autor,count(*) n,sum(p.aprovada) a,
         count(x.fechamento_s)-sum(CASE WHEN x.estado='inconclusiva' THEN 1 ELSE 0 END) fechadas,
         count(x.id)-count(x.fechamento_s) abertas,
         sum(CASE WHEN x.estado='inconclusiva' THEN 1 ELSE 0 END) inconclusivas,
         sum(CASE WHEN x.fechamento_s IS NOT NULL AND x.resultado>0 THEN 1 ELSE 0 END) ganhos,
         sum(CASE WHEN x.fechamento_s IS NOT NULL AND x.resultado<0 THEN 1 ELSE 0 END) perdas,
         sum(CASE WHEN x.fechamento_s IS NOT NULL THEN coalesce(x.resultado,0) ELSE 0 END) resultado,
         sum(CASE WHEN x.fechamento_s IS NOT NULL THEN coalesce(x.r,0) ELSE 0 END) r_total
         FROM rodadas r JOIN propostas p ON p.rodada=r.id LEFT JOIN posicoes x ON p.id=x.id
         WHERE r.conta=? GROUP BY p.autor""",
        (conta,),
    ):
        a = perf.get(x["autor"], _totais())
        a.update(propostas=x["n"], aprovadas=x["a"], rejeitadas=x["n"] - x["a"])
        for k in ("fechadas", "inconclusivas", "ganhos", "perdas", "r_total"):
            a[k] = x[k]
            out[k] += x[k]
        a.update(abertas=x["abertas"], resultado=x["resultado"])
        for k in ("propostas", "aprovadas", "rejeitadas"):
            out[k] += a[k]
    for x in db.execute(
        """SELECT v.agente,count(*) n,sum(v.decisao='vetar') vetos,
           sum(v.decisao='abster') abstencoes FROM avaliacoes v JOIN propostas p ON p.id=v.proposta
           JOIN rodadas r ON p.rodada=r.id WHERE r.conta=? GROUP BY v.agente""",
        (conta,),
    ):
        a = perf[x["agente"]]
        a.update(
            avaliacoes=x["n"],
            votos=x["n"] if x["agente"] in AUTORES else 0,
            vetos=x["vetos"],
            abstencoes=x["abstencoes"],
        )
        for k in ("avaliacoes", "votos", "vetos", "abstencoes"):
            out[k] += a[k]
    for a in [out, *perf.values()]:
        a["participacoes"] = a["avaliacoes"] + a["propostas"]
        a["rodadas"] = out["rodadas"]
        if a["fechadas"]:
            a.update(
                acerto_pct=100 * a["ganhos"] / a["fechadas"], r_medio=a["r_total"] / a["fechadas"]
            )
    if any(p["lacuna"] for p in out["posicoes"]):
        out["avisos"].append(
            "Cotação parcial. A carteira mantém a última marca e aguarda cobertura dos ticks."
        )
    return out


def resumo(arquivo, conta_id=None, agora_s=None):
    """Consulta isolada. Sem conta explícita, exibe somente a última conta consultada."""
    with _banco(arquivo) as db:
        if db is not None and conta_id is None:
            linha = db.execute(
                "SELECT id FROM contas ORDER BY atualizado DESC,rowid DESC LIMIT 1"
            ).fetchone()
            conta_id = linha[0] if linha else None
        return _resumo(db, conta_id, _instante(agora_s))


def registrar(arquivo, amostra, analise=None, agora_s=None):
    t = _instante(agora_s)
    conta = amostra.get("conta_id")
    if amostra.get("ok") is not True or not _conta(conta):
        saida = resumo(arquivo, conta, t) if _conta(conta) else _resumo(None, None, t)
        saida["avisos"].append(
            "Amostra inválida ou conta demo não confirmada. Carteira preservada."
        )
        return saida
    relogio = amostra.get("relogio") or {}
    confirmado = relogio.get("estado") == "confirmado" and relogio.get("confirmacoes", 0) >= 2
    linhas = [
        x
        for x in _lista(amostra.get("instrumentos"))
        if isinstance(x, dict) and _texto(x.get("simbolo"))
    ]
    unicos = Counter(x["simbolo"] for x in linhas)
    ds = {d["simbolo"]: d for d in linhas if unicos[d["simbolo"]] == 1}
    avisos = []
    with _banco(arquivo, gravar=True) as db:
        anterior = db.execute("SELECT atualizado FROM contas WHERE id=?", (conta,)).fetchone()
        if anterior and t < anterior[0]:
            out = _resumo(db, conta, anterior[0])
            out["avisos"].append("Relógio local retrocedeu. Carteira preservada.")
            return out
        db.execute(
            """INSERT INTO contas(id,atualizado) VALUES (?,?)
            ON CONFLICT(id) DO UPDATE SET atualizado=excluded.atualizado""",
            (conta, t),
        )
        if not confirmado:
            avisos.append("Relógio não confirmado. Sem marcação ou liquidação.")
        else:
            for p in _abertas(db, conta):
                _acompanhar(p, ds.get(p["simbolo"], {}), t)
                _persistir(db, conta, p)
            pesquisa8.acompanhar(db, conta, t, ds, _acompanhar)
        if analise is not None:
            chave = (
                amostra.get("consulta_utc")
                or [(s, d.get("tick_utc_s")) for s, d in sorted(ds.items())]
                or t
            )
            _analise(
                db,
                conta,
                t,
                analise,
                ds,
                sha256(_json(_sanear(chave)).encode()).hexdigest(),
                avisos,
                confirmado,
            )
        out = _resumo(db, conta, t)
        out["avisos"].extend(avisos)
        return out
