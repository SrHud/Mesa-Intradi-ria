"""Preferências locais do painel B3, compartilhadas entre as portas desta instalação."""

import re
import sqlite3
from contextlib import closing

import cotacoes


UNIVERSO = frozenset(s for s in cotacoes.AMPLIADO if s.endswith(".SA") and s not in cotacoes.REFERENCIAS)


def consultar(arquivo, pedido=None):
    if pedido is not None:
        if not isinstance(pedido, dict) or set(pedido) != {"simbolo", "acompanhar"}:
            raise ValueError("Preferência inválida.")
        simbolo = pedido["simbolo"]
        if (not isinstance(simbolo, str) or not re.fullmatch(r"[A-Z0-9]{4}\d{1,2}\.SA", simbolo)
                or type(pedido["acompanhar"]) is not bool):
            raise ValueError("Ticker ou preferência inválidos.")
        if pedido["acompanhar"] and simbolo not in UNIVERSO:
            raise ValueError("Escolha um papel do universo brasileiro da Mesa.")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
    elif not arquivo.is_file():
        return []
    with closing(sqlite3.connect(arquivo, timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS acompanhadas (simbolo TEXT PRIMARY KEY)")
        if pedido is not None:
            if pedido["acompanhar"]:
                db.execute("INSERT OR IGNORE INTO acompanhadas VALUES (?)", (simbolo,))
            else:
                db.execute("DELETE FROM acompanhadas WHERE simbolo=?", (simbolo,))
        return [s for (s,) in db.execute("SELECT simbolo FROM acompanhadas ORDER BY simbolo")]
