"""Regressões de ponta a ponta com o relógio e as respostas simulados."""

from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

import cenarios as c
import motor as m


class Integridade(TestCase):
    def test_mudanca_de_origem_trava_ate_tese_unanime(self):
        origem = c.mercado
        for campo, valor in [("fonte", "Outro provedor"), ("moeda", "ZZZ")]:
            with self.subTest(campo=campo):

                def alterado(t):
                    linhas = origem(t)
                    if t == c.T + timedelta(seconds=100):
                        linhas["BRISA"][campo] = valor
                    return linhas

                with patch.object(c, "mercado", side_effect=alterado):
                    r = c.simular()
                p = next(p for p in r["propostas"] if p["simbolo"] == "BRISA")
                self.assertEqual(sum(v["decisao"] == "aprovar" for v in p["votos"]), 5)
                self.assertTrue(any("Fonte de preço" in v for v in p["vetos"]))
                self.assertEqual(r["relatorio"], [])

    def test_oferta_local_expira_antes_do_negocio(self):
        d = c.mercado(c.T)["BRISA"]
        self.assertTrue(d["valido"])
        d["oferta6"] = {k: d[k] for k in ("simbolo", "moeda", "bid", "ask", "classe", "instante")}
        d["oferta6"].update(via="arquivo", fonte="Corretora local")

        def verificar(t):
            return m.checar({"BRISA": d}, t, m.parametros())["BRISA"]

        self.assertTrue(verificar(c.T)["valido"])
        resultado = verificar(c.T + timedelta(seconds=16))
        self.assertFalse(resultado["valido"])
        self.assertIn("Oferta complementar", resultado["motivo"])

    def test_criterio_fica_fixado_antes_de_medir(self):
        r = c.simular()
        for p in r["propostas"]:
            obj = p["contestacao"]
            self.assertEqual([x["etapa"] for x in obj["medicoes"]], ["revisão", "decisão"])
            self.assertTrue(
                all(m.hora(x["instante"]) > m.hora(obj["fixado_em"]) for x in obj["medicoes"])
            )
