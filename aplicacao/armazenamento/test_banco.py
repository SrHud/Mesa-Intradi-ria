"""Testes exclusivamente locais. Todos os bancos e dados simulados são temporários."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import banco as b, fluxo
else:
    import banco as b
    import fluxo


def rodada(i):
    return dict(
        id=f"2026010{i}T140000000000Z",
        inicio=f"2026-01-0{i}T14:00:00Z",
        fim=f"2026-01-0{i}T14:01:00Z",
        modo="coleta",
        versao="6.x",
        mercado={
            "PETR4.SA": dict(
                simbolo="PETR4.SA",
                classe="acao_br",
                fonte="teste",
                moeda="BRL",
                preco=35,
                instante=f"2026-01-0{i}T13:59:59Z",
                bid=34.99,
                ask=35.01,
                valido=True,
            )
        },
        eventos=[dict(id="a", fato_id="a", titulo="Inflação e emprego", simbolo="GLOBAL")],
        propostas=[],
    )


class Banco(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.raiz = Path(self.temp.name)
        self.arq = self.raiz / "dados" / "test.sqlite"
        self.hist = self.raiz / "historico"
        self.hist.mkdir()
        self.primeiro = self.gravar(rodada(1))

    def gravar(self, r):
        p = self.hist / (r["id"] + ".json")
        p.write_text(json.dumps(r), encoding="utf8")
        return p

    def sync(self):
        return b.sincronizar(self.raiz, self.arq, auditoria=True)

    def test_idempotencia(self):
        self.assertEqual(self.sync()["rodadas_novas"], 1)
        self.assertEqual(self.sync()["rodadas_novas"], 0)
        self.gravar(rodada(2))
        self.assertEqual(self.sync()["rodadas_novas"], 1)
        with b.abrir(self.arq, leitura=True) as c:
            self.assertEqual(b.resumo(c)["rodadas"], 2)
            self.assertEqual(len(b.buscar(c, "inflacao")), 2)
            self.assertEqual(len(b.buscar(c, '" OR "')), 0)
            self.assertIsNone(c.execute("select oferta_us from retratos").fetchone()[0])
            with self.assertRaises(sqlite3.OperationalError):
                c.execute("delete from rodadas")

    def test_origem_alterada_ou_ausente(self):
        self.sync()
        self.gravar(dict(rodada(1), amplo=True))
        with self.assertRaises(ValueError):
            self.sync()
        self.primeiro.unlink()
        with self.assertRaises(ValueError):
            self.sync()
        with b.abrir(self.arq, leitura=True) as c:
            self.assertEqual(b.resumo(c)["rodadas"], 1)

    def test_rollback_de_lote_e_fts(self):
        self.gravar(dict(rodada(2), sha256_series="x", arquivo_series="outro.gz"))
        with self.assertRaises(ValueError):
            self.sync()
        with b.abrir(self.arq, leitura=True) as c:
            self.assertEqual(b.resumo(c)["rodadas"], 0)
            self.assertEqual(len(b.buscar(c, "inflacao")), 0)

    def test_versao_e_tempo(self):
        with b.abrir(self.arq) as c, b.escrita(c):
            r = rodada(1)
            r["modo"] = "simulacao"
            r["diagnosticos"] = {"risco": {"PETR4.SA": dict(fundamento="Pressão no preço")}}
            b.indexar(c, r, "abc", 1)
            corte = b.us(r["fim"])
            self.assertFalse(b.memoria(c, "6.x", "risco", "PETR4.SA", corte))
            self.assertFalse(b.memoria(c, "6.x", "macro", "PETR4.SA", corte + 1))
            self.assertFalse(b.memoria(c, "6.z", "risco", "PETR4.SA", corte + 1))
            self.assertEqual(len(b.memoria(c, "6.x", "risco", "PETR4.SA", corte + 1, "pressao")), 1)

    def test_voto_proprio_e_quatro_de_cinco(self):
        for autor in ["risco", "scout"]:
            with self.subTest(autor=autor), self.assertRaises((ValueError, sqlite3.IntegrityError)):
                with b.abrir(self.arq) as c, b.escrita(c):
                    r = rodada(1)
                    r["modo"] = "simulacao"
                    r["propostas"] = [
                        dict(
                            id="p",
                            autor=autor,
                            simbolo="PETR4.SA",
                            aprovada=True,
                            votos=[
                                dict(
                                    id="p", agente=a, decisao="aprovar" if a != "macro" else "vetar"
                                )
                                for a in b.AUTORES - {"scout"}
                            ],
                        )
                    ]
                    b.indexar(c, r, "abc", 1)

    def test_votos_contabilizados(self):
        with b.abrir(self.arq) as c, b.escrita(c):
            r = rodada(1)
            r["modo"] = "simulacao"
            r["propostas"] = [
                dict(
                    id="p",
                    autor="scout",
                    simbolo="PETR4.SA",
                    aprovada=True,
                    votos=[
                        dict(id="p", agente=a, decisao="aprovar") for a in b.AUTORES - {"scout"}
                    ],
                ),
                dict(id="q", autor="macro", simbolo="", votos=[dict(decisao="sem_proposta")]),
            ]
            b.indexar(c, r, "abc", 1)
            z = b.resumo(c)
            self.assertEqual((z["teses"], z["votos"], z["pareceres"]), (1, 5, 2))

    def test_backup_legivel(self):
        self.sync()
        bk = b.backup(self.arq, self.raiz / "destino")
        with b.abrir(bk, leitura=True) as c:
            self.assertEqual(len(b.buscar(c, "emprego")), 1)
            b.verificar(c)

    def test_banco_desconhecido(self):
        outro = self.raiz / "alheio.sqlite"
        with closing(sqlite3.connect(outro)) as c:
            c.execute("create table desconhecida(x)")
        anterior = outro.read_bytes()
        with self.assertRaises(ValueError), b.abrir(outro):
            pass
        self.assertEqual(anterior, outro.read_bytes())

    def test_fluxo_mesmo_banco(self):
        evento = dict(
            tipo="negocio",
            origem="Teste",
            simbolo="PETR4.SA",
            moeda="BRL",
            id_evento="abc",
            fonte_us=1798466400000000,
            recebido_us=1798466400000100,
            preco="35.21",
            quantidade=100,
        )
        with b.abrir(self.arq) as c:
            with b.escrita(c):
                fluxo.gravar_lote(c, [evento])
            with b.escrita(c):
                self.assertEqual(fluxo.gravar_lote(c, [evento])["duplicados"], 1)
            self.assertEqual(b.resumo(c)["negocios"], 1)
            self.assertEqual(
                fluxo.ultimo_ate(c, "negocio", "Teste", "PETR4.SA", evento["recebido_us"])[
                    "preco_e8"
                ],
                3521000000,
            )

    def test_adaptador_manual(self):
        b._modulos()
        import servidor, mesa

        with (
            patch.object(servidor, "iniciar") as iniciar,
            patch.object(mesa, "executar") as executar,
        ):
            b.iniciar(False)
            executar.assert_not_called()
            iniciar.assert_called_once_with(executar, abrir=False)


if __name__ == "__main__":
    unittest.main()
