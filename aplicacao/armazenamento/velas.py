"""Arquivo histórico de velas fechadas. Nunca fornece cotação ao vivo.

O chamador instala DDL uma vez e controla a transação de destino. O cache
rotativo da mesa é aberto só para leitura, sem importar o painel.
"""

from contextlib import closing
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sqlite3


DDL = """
CREATE TABLE IF NOT EXISTS paginas_velas (
    origem TEXT NOT NULL,
    passo_s INTEGER NOT NULL CHECK (passo_s IN (60,300)),
    dia_s INTEGER NOT NULL CHECK (dia_s % 86400 = 0),
    hash BLOB NOT NULL CHECK (length(hash) = 32),
    importado_us INTEGER NOT NULL,
    PRIMARY KEY (origem,passo_s,dia_s)
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS velas (
    simbolo TEXT NOT NULL,
    origem TEXT NOT NULL,
    fonte TEXT NOT NULL,
    passo_s INTEGER NOT NULL CHECK (passo_s IN (60,300)),
    abertura_s INTEGER NOT NULL CHECK (abertura_s > 0 AND abertura_s % passo_s = 0),
    conflito INTEGER NOT NULL CHECK (conflito IN (0,1)),
    visto_us INTEGER NOT NULL CHECK (visto_us >= (abertura_s + passo_s) * 1000000),
    importado_us INTEGER NOT NULL CHECK (importado_us >= visto_us),
    o REAL, h REAL, l REAL, c REAL, v REAL,
    PRIMARY KEY (origem,passo_s,abertura_s),
    CHECK (
        (conflito = 1 AND o IS NULL AND h IS NULL AND l IS NULL AND c IS NULL AND v IS NULL)
        OR
        (conflito = 0 AND o IS NOT NULL AND h IS NOT NULL AND l IS NOT NULL AND c IS NOT NULL
         AND l > 0 AND l <= min(o,c) AND max(o,c) <= h AND (v IS NULL OR v >= 0))
    )
) STRICT, WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS velas_simbolo_passo_tempo
    ON velas (simbolo, passo_s, abertura_s);
"""

# Uma revisão divergente não deve sobrescrever silenciosamente a observação
# anterior. Um conflito conhecido permanece inválido mesmo após expirar no cache.
_GRAVAR = """
INSERT INTO velas
    (simbolo,origem,fonte,passo_s,abertura_s,conflito,visto_us,importado_us,o,h,l,c,v)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT (origem,passo_s,abertura_s) DO UPDATE SET
    conflito = 1,
    visto_us = max(velas.visto_us, excluded.visto_us),
    importado_us = max(velas.importado_us, excluded.importado_us),
    o = NULL, h = NULL, l = NULL, c = NULL, v = NULL
WHERE velas.conflito = 0 AND (
    excluded.conflito = 1 OR
    (velas.o, velas.h, velas.l, velas.c, velas.v) IS NOT
    (excluded.o, excluded.h, excluded.l, excluded.c, excluded.v)
)
"""

_DIA = 86_400
_US = 1_000_000


def _validar(origem, dia, passo, bruto, digest, agora_s):
    if not (
        isinstance(origem, str)
        and 0 < len(origem) <= 400
        and origem.isprintable()
        and type(dia) is int
        and 0 <= dia <= agora_s
        and dia % _DIA == 0
        and type(passo) is int
        and passo in (60, 300)
        and isinstance(bruto, bytes)
        and 0 < len(bruto) <= 500_000
        and isinstance(digest, bytes)
        and len(digest) == 32
    ):
        raise ValueError("Metadados de página de velas inválidos.")
    partes = origem.split("|")
    if (
        len(partes) != 5
        or not all(p.strip() for p in partes)
        or not re.fullmatch(r"[A-Z0-9^][A-Z0-9.=^-]{0,31}", partes[0])
        or not re.fullmatch("[A-Z]{3}", partes[2])
    ):
        raise ValueError("Origem da página de velas inválida.")
    chave = sha256(f"{origem}|{dia}|{passo}|".encode() + bruto).digest()
    if chave != digest:
        raise ValueError(f"Hash de velas divergente em {partes[0]} no dia UTC {dia}.")
    return partes[0], partes[4]


def _numero(x, minimo, maximo):
    return type(x) in (int, float) and minimo <= x < maximo and isfinite(x)


def _registros(bruto, simbolo, origem, fonte, passo, dia, agora_us):
    try:
        seq = json.loads(bruto)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Página JSON de velas inválida em {simbolo}.") from exc
    if not isinstance(seq, list) or not 1 <= len(seq) <= _DIA // passo:
        raise ValueError(f"Quantidade de velas inválida em {simbolo}.")
    anterior = dia - 1
    for linha in seq:
        if not isinstance(linha, list) or len(linha) != 3:
            raise ValueError(f"Registro de vela inválido em {simbolo}.")
        abertura, visto, vela = linha
        if not (
            type(abertura) is int
            and type(visto) is int
            and 0 < abertura < dia + _DIA
            and anterior < abertura
            and abertura % passo == 0
            and abertura + passo <= visto <= agora_us // _US
        ):
            raise ValueError(f"Vela duplicada, fora de ordem ou com horário inválido em {simbolo}.")
        anterior = abertura
        valores = (None,) * 5
        if vela is not None:
            if not (
                isinstance(vela, list)
                and len(vela) == 6
                and type(vela[0]) is int
                and vela[0] == abertura
                and all(_numero(x, 0, 1e14) and x > 1e-12 for x in vela[1:5])
                and vela[3] <= min(vela[1], vela[4]) <= max(vela[1], vela[4]) <= vela[2]
                and (vela[5] is None or _numero(vela[5], 0, 1e24))
            ):
                raise ValueError(f"OHLCV inconsistente em {simbolo} na abertura UTC {abertura}.")
            valores = (*vela[1:5], None if vela[5] is None else float(vela[5]))
        yield (
            simbolo,
            origem,
            fonte,
            passo,
            abertura,
            int(vela is None),
            visto * _US,
            agora_us,
            *valores,
        )


def sincronizar(con: sqlite3.Connection, raiz: Path, agora_us: int) -> int:
    """Importa blocos novos ou alterados, sem apagar dados nem finalizar a transação.

    visto_us indica quando a mesa conheceu o dado. importado_us marca quando o
    banco de destino o recebeu. Para reproduzir o estado local em um corte,
    use importado_us <= corte_us e conflito = 0. Em erro, o chamador deve
    desfazer a transação de destino.
    """
    if type(agora_us) is not int or not 0 < agora_us < 2**63:
        raise ValueError("Instante de importação inválido.")
    arquivo = raiz / "dados" / "series5.sqlite"
    if not arquivo.is_file():
        return 0
    alteradas = 0
    with closing(sqlite3.connect(arquivo.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 550_000)
        for pagina in db.execute("SELECT origem,dia,passo,conteudo,hash FROM paginas"):
            simbolo, fonte = _validar(*pagina, agora_us // _US)
            origem, dia, passo, bruto, digest = pagina
            chave = (origem, passo, dia)
            anterior = con.execute(
                "SELECT hash FROM paginas_velas WHERE origem=? AND passo_s=? AND dia_s=?",
                chave,
            ).fetchone()
            if anterior is not None and anterior[0] == digest:
                continue
            dados = list(_registros(bruto, simbolo, origem, fonte, passo, dia, agora_us))
            con.executemany(_GRAVAR, dados)
            con.execute(
                """INSERT INTO paginas_velas(origem,passo_s,dia_s,hash,importado_us)
                   VALUES(?,?,?,?,?)
                   ON CONFLICT(origem,passo_s,dia_s) DO UPDATE SET
                   hash=excluded.hash, importado_us=excluded.importado_us""",
                (*chave, digest, agora_us),
            )
            alteradas += 1
    return alteradas
