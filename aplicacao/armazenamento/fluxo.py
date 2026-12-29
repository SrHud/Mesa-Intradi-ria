"""Registro local de negócios e melhores ofertas. Não abre rede nem envia ordens.

Execute con.executescript(DDL) ao inicializar o esquema, fora da ingestão.
O chamador abre a transação (preferencialmente BEGIN IMMEDIATE), chama gravar_lote
e decide o commit. Em caso de exceção deve reverter a transação inteira.

Cada evento é um dicionário com estas chaves comuns

    {"tipo": "negocio", "origem": "Corretora.B3", "simbolo": "PETR4.SA",
     "moeda": "BRL", "id_evento": "20261228:canal1:928741",
     "fonte_us": 1798466400000000, "recebido_us": 1798466400000100,
     "preco": "35.21", "quantidade": 100}

Em uma oferta, use tipo "oferta" e troque preco e quantidade pelos quatro
campos bid, ask, qtd_bid e qtd_ask. O livro L1 representa as duas pontas em
um mesmo instante. Um feed incremental deve ser consolidado antes da entrega.

Use horários UTC em microssegundos Unix. A identidade é dada por tipo, origem,
símbolo e id_evento. O id deve ser estável e incluir sessão e canal quando
necessário. Não gere uma identidade só com hora, preço e quantidade. Negócios
iguais podem ser distintos. Uma nova recepção do mesmo evento não renova o
relógio. Correções com a mesma identidade e conteúdo diferente são rejeitadas.

Preços e quantidades aceitam int, Decimal, float finito pela representação
decimal curta ou texto decimal com ponto. Prefira texto ou Decimal. A gravação
usa inteiros de 64 bits com escala 10**8 e rejeita frações não representáveis.
O sufixo _e8 indica essa escala. Não há arredondamento ou soma de volumes.
"""

import re
import sqlite3
from decimal import Decimal


ESCALA = 100_000_000
_MAX = 2**63 - 1
_MIN_US = 1_000_000_000_000_000
_MAX_US = 9_999_999_999_999_999
_TEXTOS = {
    "origem": re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}"),
    "simbolo": re.compile(r"\^?[A-Z0-9]+(?:[./=_$-][A-Z0-9]+)*"),
    "id_evento": re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}"),
    "moeda": re.compile(r"[A-Z]{3}"),
}
_NUMERO = re.compile(r"(?:0|[1-9][0-9]{0,10})(?:\.[0-9]{1,8})?")
_COMUNS = ("origem", "simbolo", "id_evento", "moeda", "fonte_us", "recebido_us")
_TABELAS = {
    "negocio": ("negocios", ("preco", "quantidade")),
    "oferta": ("ofertas_l1", ("bid", "ask", "qtd_bid", "qtd_ask")),
}
_CAMPOS = {tipo: frozenset(("tipo", *_COMUNS, *campos)) for tipo, (_, campos) in _TABELAS.items()}


def _esquema(tabela, campos):
    numeros = ",\n".join(f"    {c}_e8 INTEGER NOT NULL CHECK({c}_e8 > 0)" for c in campos)
    regra = "CHECK(bid_e8 < ask_e8)," if tabela == "ofertas_l1" else ""
    return f"""
CREATE TABLE IF NOT EXISTS {tabela} (
    ordem INTEGER PRIMARY KEY,
    origem TEXT NOT NULL CHECK(length(origem) BETWEEN 1 AND 64),
    simbolo TEXT NOT NULL CHECK(length(simbolo) BETWEEN 1 AND 32),
    id_evento TEXT NOT NULL CHECK(length(id_evento) BETWEEN 1 AND 128),
    moeda TEXT NOT NULL CHECK(moeda GLOB '[A-Z][A-Z][A-Z]'),
    fonte_us INTEGER NOT NULL CHECK(fonte_us BETWEEN {_MIN_US} AND {_MAX_US}),
    recebido_us INTEGER NOT NULL CHECK(recebido_us BETWEEN fonte_us AND {_MAX_US}),
{numeros},
    {regra}
    UNIQUE(origem, simbolo, id_evento)
) STRICT;
CREATE INDEX IF NOT EXISTS ix_{tabela}_tempo
ON {tabela}(origem, simbolo, fonte_us DESC, recebido_us DESC, ordem DESC);
CREATE INDEX IF NOT EXISTS ix_{tabela}_ativo ON {tabela}(simbolo, fonte_us);
"""


DDL = "".join(_esquema(*t) for t in _TABELAS.values())


def _texto(k, v):
    if (
        type(v) is not str
        or len(v) > (32 if k == "simbolo" else 128)
        or not _TEXTOS[k].fullmatch(v)
    ):
        raise ValueError(f"{k} inválido.")
    return v


def _tempo(v):
    if type(v) is not int or not _MIN_US <= v <= _MAX_US:
        raise ValueError("Horário inválido. Use microssegundos Unix de 16 dígitos.")
    return v


def _e8(v):
    if type(v) is int:
        if 0 < v <= _MAX // ESCALA:
            return v * ESCALA
    elif type(v) in (str, float, Decimal):
        if type(v) is str:
            if not _NUMERO.fullmatch(v):
                raise ValueError("Texto decimal inválido.")
            v = Decimal(v)
        elif type(v) is float:
            v = Decimal(str(v))
        if v.is_finite() and v > 0 and -8 <= v.adjusted() <= 10 and v.as_tuple().exponent >= -8:
            n, d = v.as_integer_ratio()
            inteiro, sobra = divmod(n * ESCALA, d)
            if not sobra and 0 < inteiro <= _MAX:
                return inteiro
    raise ValueError("Preço ou quantidade fora da escala ou do intervalo permitido.")


def _validar(evento):
    if type(evento) is not dict or type(evento.get("tipo")) is not str:
        raise ValueError("Evento ou tipo inválido.")
    tipo = evento["tipo"]
    if tipo not in _CAMPOS or evento.keys() != _CAMPOS[tipo]:
        raise ValueError("Tipo desconhecido ou campos divergentes.")
    chave = tuple(_texto(k, evento[k]) for k in _COMUNS[:3])
    moeda = _texto("moeda", evento["moeda"])
    ts, recebido = _tempo(evento["fonte_us"]), _tempo(evento["recebido_us"])
    if ts > recebido:
        raise ValueError("Fonte posterior à recepção.")
    valores = tuple(_e8(evento[k]) for k in _TABELAS[tipo][1])
    if tipo == "oferta" and valores[0] >= valores[1]:
        raise ValueError("Oferta cruzada ou travada.")
    return tipo, chave, (moeda, ts, recebido, *valores)


def _checar_colisoes(con, tabela, campos, linhas):
    # Lotes menores mantêm a consulta abaixo de 999 parâmetros por instrução.
    # A hora de recepção é local e não modifica o conteúdo vindo da fonte.
    nomes = (*_COMUNS, *(c + "_e8" for c in campos))
    colunas = ",".join(nomes)
    parametros = "(" + ",".join("?" for _ in nomes) + ")"
    divergencia = " OR ".join(f"t.{k} <> e.{k}" for k in nomes[3:] if k != "recebido_us")
    for i in range(0, len(linhas), 96):
        grupo = linhas[i : i + 96]
        valores = ",".join([parametros] * len(grupo))
        sql = f"""WITH e({colunas}) AS (VALUES {valores})
                  SELECT 1 FROM e CROSS JOIN {tabela} t
                  WHERE t.origem=e.origem AND t.simbolo=e.simbolo
                    AND t.id_evento=e.id_evento AND ({divergencia}) LIMIT 1"""
        if con.execute(sql, [v for linha in grupo for v in linha]).fetchone() is not None:
            raise ValueError("Colisão com identidade já gravada.")
    return f"""INSERT INTO {tabela} ({colunas}) VALUES {parametros}
               ON CONFLICT(origem,simbolo,id_evento) DO NOTHING"""


def gravar_lote(con: sqlite3.Connection, eventos) -> dict[str, int]:
    """Valida o lote e devolve contagens de inserções e duplicados, sem confirmar."""
    if not con.in_transaction:
        raise RuntimeError("Abra uma transação antes de gravar o lote.")
    unicos = {tipo: {} for tipo in _TABELAS}
    total = 0
    for n, evento in enumerate(eventos, 1):
        try:
            tipo, chave, conteudo = _validar(evento)
        except ValueError as erro:
            raise ValueError(f"Evento {n}. {erro}") from erro
        anterior = unicos[tipo].setdefault(chave, conteudo)
        if anterior[:2] != conteudo[:2] or anterior[3:] != conteudo[3:]:
            raise ValueError(f"Evento {n}. Colisão de identidade no lote.")
        total += 1
    preparados = {}
    for tipo, (tabela, campos) in _TABELAS.items():
        linhas = [chave + dados for chave, dados in unicos[tipo].items()]
        preparados[tabela] = _checar_colisoes(con, tabela, campos, linhas), linhas
    contagem = {
        tabela: con.executemany(sql, linhas).rowcount if linhas else 0
        for tabela, (sql, linhas) in preparados.items()
    }
    contagem["duplicados"] = total - sum(contagem.values())
    return contagem


def ultimo_ate(con, tipo, origem, simbolo, corte_us):
    """Último registro já recebido no corte. Retorna inteiros _e8 ou None.

    Desempata por recepção e ordem local de gravação, sem inferir a sequência
    da bolsa. O chamador ainda precisa testar a idade e a sessão do registro.
    """
    if type(tipo) is not str or tipo not in _TABELAS:
        raise ValueError("Tipo desconhecido.")
    tabela = _TABELAS[tipo][0]
    args = (_texto("origem", origem), _texto("simbolo", simbolo), _tempo(corte_us), corte_us)
    cur = con.execute(
        f"""SELECT * FROM {tabela}
            WHERE origem=? AND simbolo=? AND fonte_us<=? AND recebido_us<=?
            ORDER BY fonte_us DESC, recebido_us DESC, ordem DESC LIMIT 1""",
        args,
    )
    linha = cur.fetchone()
    return (
        dict(zip((d[0] for d in cur.description), linha, strict=True))
        if linha is not None
        else None
    )
