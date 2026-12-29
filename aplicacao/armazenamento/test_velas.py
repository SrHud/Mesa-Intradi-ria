"""Testes offline do importador SQLite com cache de séries descartável."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import velas
else:
    import velas


DIA = 20_000 * 86_400
AGORA = (DIA + 3600) * 1_000_000 + 86
ORIGEM = "PETR4.SA|acao_br|BRL|Ação B3|Yahoo Finance"


def vela(t=DIA, v=16, c=33, atraso=360):
    return [t, t + atraso, [t, 32, 35, 30, c, v]]


class Importacao(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory(prefix="mesa velas ç ")
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.cache = self.raiz / "dados" / "series5.sqlite"
        self.cache.parent.mkdir()
        self.destino = sqlite3.connect(self.raiz / "novo.sqlite")
        self.addCleanup(self.destino.close)
        self.destino.executescript(velas.DDL)
        self.destino.row_factory = sqlite3.Row

    def pagina(self, registros, origem=ORIGEM, passo=60, dia=DIA, adulterar=False):
        bruto = json.dumps(registros).encode()
        digest = sha256(f"{origem}|{dia}|{passo}|".encode() + bruto).digest()
        db = sqlite3.connect(self.cache)
        try:
            with db:
                db.execute(
                    """CREATE TABLE IF NOT EXISTS paginas(
                       origem TEXT,dia INTEGER,passo INTEGER,conteudo BLOB,hash BLOB,
                       PRIMARY KEY(origem,dia,passo)) WITHOUT ROWID"""
                )
                db.execute(
                    "INSERT OR REPLACE INTO paginas VALUES(?,?,?,?,?)",
                    (origem, dia, passo, bruto + b" " if adulterar else bruto, digest),
                )
        finally:
            db.close()

    def importar(self, agora_us=AGORA):
        return velas.sincronizar(self.destino, self.raiz, agora_us)

    def linhas(self):
        return self.destino.execute(
            "SELECT * FROM velas ORDER BY simbolo,passo_s,abertura_s"
        ).fetchall()

    def test_ausente_nao_cria_base_de_origem(self):
        self.assertEqual(self.importar(), 0)
        self.assertFalse(self.cache.exists())

    def test_xp_e_outra_fonte_nao_se_sobrescrevem(self):
        self.pagina([vela()])
        self.pagina([vela(c=34)], origem=ORIGEM.replace("Yahoo Finance", "XP MT5"))
        self.assertEqual(self.importar(), 2)
        self.assertEqual(
            {r["fonte"]: r["c"] for r in self.linhas()}, {"XP MT5": 34, "Yahoo Finance": 33}
        )

    def test_prazos_diferentes_disponibilidade_e_leitura_sem_gravacao(self):
        self.pagina([vela(v=None), vela(DIA + 60, v=0)])
        self.pagina([vela()], passo=300)
        antes = self.cache.read_bytes(), self.cache.stat().st_mtime_ns
        self.assertEqual(self.importar(), 2)
        a, b, c = self.linhas()
        self.assertEqual(a["simbolo"], "PETR4.SA")
        self.assertEqual(a["origem"], ORIGEM)
        self.assertEqual(a["fonte"], "Yahoo Finance")
        self.assertEqual(a["visto_us"], (DIA + 360) * 1_000_000)
        self.assertEqual(a["importado_us"], AGORA)
        self.assertEqual((a["v"], b["v"], c["passo_s"]), (None, 0, 300))
        mudancas = self.destino.total_changes
        self.assertEqual(self.importar(AGORA + 9), 0)
        self.assertEqual(mudancas, self.destino.total_changes)
        self.assertEqual(antes, (self.cache.read_bytes(), self.cache.stat().st_mtime_ns))

    def test_alteracao_de_um_dia_nao_reescreve_iguais_nem_perde_antigas(self):
        self.pagina([vela(), vela(DIA + 60)])
        self.importar()
        self.pagina([vela(DIA + 60), vela(DIA + 120)])
        mudancas = self.destino.total_changes
        self.assertEqual(self.importar(AGORA + 200), 1)
        self.assertEqual(self.destino.total_changes - mudancas, 2)
        self.assertEqual([v["importado_us"] for v in self.linhas()], [AGORA, AGORA, AGORA + 200])
        self.cache.unlink()
        self.pagina([vela(DIA + 86_400)], dia=DIA + 86_400)
        self.assertEqual(self.importar(AGORA + 86_400_000_000), 1)
        self.assertEqual(len(self.linhas()), 4)

    def test_conflitos_da_origem_e_divergencias_persistem_sem_ohlcv(self):
        self.pagina([vela(), [DIA + 60, DIA + 421, None], vela(DIA + 120)])
        self.importar()
        self.pagina([vela(c=34), vela(DIA + 60), [DIA + 120, DIA + 500, None]])
        self.importar(AGORA + 2)
        self.pagina([vela(), vela(DIA + 60), vela(DIA + 120)])
        self.importar(AGORA + 3)
        linhas = self.linhas()
        self.assertEqual(len(linhas), 3)
        for x in linhas:
            self.assertEqual(x["conflito"], 1)
            self.assertTrue(all(x[k] is None for k in "ohlcv"))

    def test_provedores_distintos_nao_se_misturam(self):
        self.pagina([vela()])
        self.pagina([vela(c=34)], origem=ORIGEM.replace("Yahoo Finance", "Corretora"))
        self.assertEqual(self.importar(), 2)
        self.assertEqual({(x["c"], x["conflito"]) for x in self.linhas()}, {(33, 0), (34, 0)})

    def test_hash_verificado_tambem_em_pagina_ja_conhecida(self):
        self.pagina([vela()])
        self.importar()
        self.pagina([vela()], adulterar=True)
        with self.assertRaisesRegex(ValueError, "Hash"):
            self.importar()
        self.assertEqual(len(self.linhas()), 1)

    def test_dados_invalidos_com_hash_valido_nao_sao_aceitos(self):
        for registros in (
            [],
            [vela(c=36)],
            [vela(v=-1)],
            [vela(c=True)],
            [vela(v=float("inf"))],
            [vela(), vela()],
            [vela(atraso=30)],
            [vela(atraso=3601)],
            [vela(DIA - 60)],
            [vela(DIA + 1)],
            [[DIA, DIA + 400, vela(DIA + 60)[2]]],
        ):
            with self.subTest(registros=registros):
                self.pagina(registros)
                with self.assertRaises(ValueError):
                    self.importar()
                self.assertEqual(self.linhas(), [])

    def test_chamador_controla_a_transacao_mesmo_em_erro(self):
        self.pagina([vela()])
        self.destino.execute("BEGIN")
        self.importar()
        self.pagina([vela()], adulterar=True)
        with self.assertRaises(ValueError):
            self.importar()
        self.assertTrue(self.destino.in_transaction)
        self.assertEqual(len(self.linhas()), 1)
        self.destino.rollback()
        self.assertEqual(self.linhas(), [])
        self.assertEqual(
            self.destino.execute("SELECT count(*) FROM paginas_velas").fetchone()[0], 0
        )


if __name__ == "__main__":
    unittest.main()
