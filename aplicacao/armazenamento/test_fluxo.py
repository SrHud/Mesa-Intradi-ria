"""Execute python -B -m unittest armazenamento.test_fluxo a partir da Mesa V7."""

import sqlite3
import unittest
from decimal import Decimal, localcontext

if __package__:
    from . import fluxo
else:
    import fluxo


T = 1_798_466_400_000_000
COMUM = dict(
    origem="Fonte.B3",
    simbolo="PETR4.SA",
    moeda="BRL",
    id_evento="20261228:123",
    fonte_us=T,
    recebido_us=T + 200,
)
N = dict(COMUM, tipo="negocio", preco="35.21", quantidade=100)
O = dict(COMUM, tipo="oferta", bid=35.20, ask=35.22, qtd_bid=100, qtd_ask=200)


class Fluxo(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.executescript(fluxo.DDL)
        self.con.execute("BEGIN IMMEDIATE")

    def gravar(self, *eventos):
        return fluxo.gravar_lote(self.con, iter(eventos))

    def ultimo(self, tipo="negocio", corte=T + 1_000_000):
        return fluxo.ultimo_ate(self.con, tipo, COMUM["origem"], COMUM["simbolo"], corte)

    def test_transacao_externa_obrigatoria_e_preservada(self):
        self.gravar(N, O)
        self.assertTrue(self.con.in_transaction)
        self.con.rollback()
        self.assertIsNone(self.ultimo())
        self.assertIsNone(self.ultimo("oferta"))
        with self.assertRaises(RuntimeError):
            self.gravar(N)

    def test_negocios_e_ofertas_independentes(self):
        self.assertEqual(self.gravar(), dict(negocios=0, ofertas_l1=0, duplicados=0))
        self.assertEqual(self.gravar(N, O), dict(negocios=1, ofertas_l1=1, duplicados=0))
        self.assertEqual(self.ultimo()["preco_e8"], 3_521_000_000)
        self.assertEqual(self.ultimo("oferta")["bid_e8"], 3_520_000_000)
        self.assertEqual(self.ultimo("oferta")["qtd_ask_e8"], 200 * fluxo.ESCALA)
        self.assertNotIn("preco_e8", self.ultimo("oferta"))

    def test_identidade_nao_deriva_de_preco_hora_ou_quantidade(self):
        self.assertEqual(
            self.gravar(
                N, dict(N, id_evento="outro"), dict(N, simbolo="VALE3"), dict(N, origem="Fonte2")
            )["negocios"],
            4,
        )
        self.assertEqual(self.ultimo()["id_evento"], "outro")

    def test_repeticao_nao_renova_horarios(self):
        self.assertEqual(self.gravar(N, O, dict(O, recebido_us=T + 300))["duplicados"], 1)
        self.con.commit()
        self.con.execute("BEGIN IMMEDIATE")
        self.assertEqual(
            self.gravar(dict(N, preco=35.21, recebido_us=T + 800), O),
            dict(negocios=0, ofertas_l1=0, duplicados=2),
        )
        self.assertEqual(self.ultimo()["recebido_us"], T + 200)
        self.assertEqual(self.ultimo("oferta")["recebido_us"], T + 200)

    def test_colisao_no_lote(self):
        for mudanca in [
            dict(preco=100),
            dict(moeda="USD"),
            dict(quantidade=3),
            dict(fonte_us=T - 1),
        ]:
            with self.subTest(mudanca=mudanca), self.assertRaises(ValueError):
                self.gravar(N, O, dict(N, **mudanca))
        self.assertIsNone(self.ultimo())
        self.assertIsNone(self.ultimo("oferta"))

    def test_colisao_com_banco_nao_grava_parte_do_lote(self):
        self.gravar(O)
        for mudanca in [dict(qtd_bid=500), dict(qtd_ask=5), dict(ask=40), dict(bid=30)]:
            with self.subTest(mudanca=mudanca), self.assertRaises(ValueError):
                self.gravar(N, dict(O, **mudanca))
        self.assertTrue(self.con.in_transaction)
        self.assertIsNone(self.ultimo())
        self.assertEqual(self.ultimo("oferta")["qtd_bid_e8"], 100 * fluxo.ESCALA)

    def test_recusa_identidades_e_timestamps_invalidos(self):
        for k, valores in {
            "simbolo": ["", "petR4", "A B", "1.2.3.", "A" * 33, "PETR4\0"],
            "moeda": ["brl", "BR", " BRL", 1],
            "origem": ["", "a\n", None],
            "id_evento": [None, True, " ", "a" * 129, 54],
            "fonte_us": [False, T // 1_000, T // 1_000_000, T + 201, 1.1],
            "recebido_us": [True, T - 1, 10**16],
            "tipo": ["outro", [], 1],
        }.items():
            for valor in valores:
                with self.subTest(k=k, valor=valor), self.assertRaises(ValueError):
                    self.gravar(dict(N, **{k: valor}))
        self.assertIsNone(self.ultimo())

    def test_recusa_campos_a_mais_e_ausentes(self):
        for evento in [
            None,
            {},
            {k: v for k, v in N.items() if k != "quantidade"},
            dict(O, preco=35),
        ]:
            with self.subTest(evento=evento), self.assertRaises(ValueError):
                self.gravar(N, evento)
        self.assertIsNone(self.ultimo())

    def test_recusa_preco_volume_ou_livro_invalidos(self):
        for k in ["quantidade", "preco"]:
            for v in [
                0,
                -1,
                False,
                True,
                None,
                "1,2",
                "NaN",
                "1e-8",
                1e-9,
                1e12,
                10**12,
                Decimal("Infinity"),
                Decimal("sNaN"),
                float("nan"),
                float("inf"),
                Decimal("92233720368.54775808"),
            ]:
                with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                    self.gravar(dict(N, **{k: v}))
        for chave, valor in [("bid", 35.22), ("bid", 35.25), ("qtd_bid", -1), ("qtd_ask", 0)]:
            with self.subTest(chave=chave, valor=valor), self.assertRaises(ValueError):
                self.gravar(dict(O, **{chave: valor}))

    def test_fracoes_exatas_e_limite_int64(self):
        with localcontext() as ctx:
            ctx.prec = 4
            self.gravar(dict(N, preco=Decimal("92233720368.54775807"), quantidade=1e-8))
        self.assertEqual(self.ultimo()["preco_e8"], 2**63 - 1)
        self.assertEqual(self.ultimo()["quantidade_e8"], 1)

    def test_sem_antecipacao_e_fora_de_ordem(self):
        tardio = dict(N, id_evento="tardio", fonte_us=T + 1, recebido_us=T + 900)
        antigo = dict(N, id_evento="antigo", fonte_us=T - 1, recebido_us=T + 800)
        self.gravar(tardio, N, antigo)
        self.assertIsNone(self.ultimo(corte=T + 100))
        self.assertEqual(self.ultimo(corte=T + 200)["id_evento"], N["id_evento"])
        self.assertEqual(self.ultimo(corte=T + 800)["id_evento"], N["id_evento"])
        self.assertEqual(self.ultimo(corte=T + 900)["id_evento"], "tardio")

    def test_lote_de_quinhentos_e_indice(self):
        lote = [dict(N, id_evento=str(i)) for i in range(500)]
        self.assertEqual(self.gravar(*lote)["negocios"], 500)
        self.assertEqual(self.gravar(*lote)["duplicados"], 500)
        with self.assertRaises(ValueError):
            self.gravar(*lote[:-1], dict(lote[-1], preco=36))
        plano = self.con.execute(
            """EXPLAIN QUERY PLAN SELECT * FROM negocios
            WHERE origem=? AND simbolo=? AND fonte_us<=? AND recebido_us<=?
            ORDER BY fonte_us DESC, recebido_us DESC, ordem DESC LIMIT 1""",
            (N["origem"], N["simbolo"], T, T + 200),
        )
        self.assertIn("ix_negocios_tempo", str(plano.fetchall()))


if __name__ == "__main__":
    unittest.main()
