"""Pareamento, cronologia e rodízio de consultas sociais. Sem rede nem cache em disco."""

import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mesa
import motor as m
import social5 as social

ABRE = m.hora("2026-12-28T14:30:00Z")
OBS = ABRE - timedelta(minutes=8)
FIM_X = OBS - timedelta(minutes=1)
CORTE = ABRE + timedelta(minutes=30)


def ranking(base=10, atual=25):
    return {"alerta": atual >= 2 * base, "anterior": base, "mencoes": atual}


def rede(base=30, atual=75, fim=FIM_X):
    alerta = atual >= 2 * base
    return {
        "alerta": alerta,
        "x": {"alerta": alerta, "anterior": base, "atual": atual, "fim": m.iso(fim)},
    }


def rodada(ativos, obs=OBS):
    return {
        "id": "coleta",
        "fim": m.iso(obs + timedelta(seconds=5)),
        "social": {"consultado_em": m.iso(obs), "ativos": ativos},
        "mercado": {
            s: {
                "classe": "acao_us",
                "moeda": "USD",
                "sessao": "fora",
                "inicio_sessao": m.iso(ABRE),
                "valido": False,
            }
            for s in ativos
        },
    }


def velas(variacao=1):
    return [[int(ABRE.timestamp()) + 60 * i, 100, 110, 95, 100 + variacao, 5] for i in range(30)]


class Pareamento(unittest.TestCase):
    def test_ranking_nao_substitui_x_ausente(self):
        r = rodada({"A": rede(), "B": ranking(30, 29)})
        (a,) = social._candidatos([r], CORTE)
        self.assertIsNone(a["controle"])
        self.assertEqual((a["canal"], a["janela_min"], a["mencoes"]), ("X", 5, 75))

    def test_x_mesma_janela_com_base_e_par_antes_da_abertura(self):
        r = rodada(
            {
                "A": rede(),
                "B": rede(30, 28, FIM_X - timedelta(minutes=1)),
                "C": rede(30, 28, OBS + timedelta(minutes=1)),
                "D": rede(4, 5),
                "E": rede(30, 28),
                "F": rede(29, 27),
                "G": rede(32, 30),
            }
        )
        r["mercado"]["E"]["moeda"] = "BRL"
        (a,) = social._candidatos([r], CORTE)
        self.assertEqual(a["controle"], "F")
        self.assertEqual(a["anterior"], 30)

    def test_cruzamento_fixa_ranking_sem_escolher_por_retorno(self):
        r = rodada(
            {
                "A": {**ranking(100, 205), **rede()},
                "B": rede(30, 20),
                "C": ranking(110, 50),
                "D": ranking(101, 99),
            }
        )
        depois = rodada({"A": rede(), "B": rede(30, 20)}, OBS + timedelta(minutes=1))
        (a,) = social._candidatos([r, depois], CORTE)
        self.assertEqual((a["canal"], a["controle"], a["mencoes"]), ("Ranking", "D", 205))
        self.assertEqual(a["janela_min"], 1440)
        del r["social"]["ativos"]["C"], r["social"]["ativos"]["D"]
        (a,) = social._candidatos([r, depois], CORTE)
        self.assertIsNone(a["controle"])

    def test_rede_sem_horario_ou_base_nao_gera_controle(self):
        for campo, valor in (("fim", ""), ("anterior", None), ("anterior", True)):
            with self.subTest(campo=campo, valor=valor):
                r = rodada({"A": rede(), "B": rede(29, 25)})
                r["social"]["ativos"]["A"]["x"][campo] = valor
                (a,) = social._candidatos([r], CORTE)
                self.assertIsNone(a["controle"])
                self.assertIsNone(a["mencoes"])


class Fila(unittest.TestCase):
    def setUp(self):
        self.cache = "{}"

        def gravar(_, dados):
            self.cache = json.dumps(dados, allow_nan=False)

        self.consulta = self.enterContext(patch.object(social.radar, "recuperar", return_value=[]))
        self.enterContext(patch.object(Path, "read_text", side_effect=lambda **kw: self.cache))
        self.gravar = self.enterContext(patch.object(mesa, "gravar_json", side_effect=gravar))

    def abrir(self, ativos, corte=CORTE, consultar=True):
        dados = social.abertura([rodada(ativos)], Path("."), corte, consultar)
        return {x["simbolo"]: x for x in dados["linhas"]}

    def test_lacunas_nao_bloqueiam_proximas_series_nem_controles(self):
        ativos = {f"A{i}": ranking(10 * i, 30 * i) for i in range(1, 5)}
        ativos.update({f"B{i}": ranking(10 * i, 10 * i) for i in range(1, 5)})
        self.abrir(ativos)
        self.assertEqual(self.consulta.call_count, 6)
        self.assertEqual(
            {c.args[0] for c in self.consulta.call_args_list},
            {"A1", "B1", "A2", "B2", "A3", "B3"},
        )
        self.consulta.reset_mock()
        self.consulta.side_effect = lambda s, *_: {"A4": velas(2), "B4": velas(-1)}.get(s, [])
        b = self.abrir(ativos, CORTE + timedelta(minutes=1))
        self.assertEqual(self.consulta.call_count, 6)
        self.assertEqual(b["A4"]["controle"], "B4")
        self.assertEqual(b["A4"]["estado"], "Comparável")
        self.assertEqual(b["A4"]["excesso_pp"], 3)
        self.assertIsNone(b["A1"]["resultado"])

    def test_controle_compartilhado_consulta_unica_e_cache_sem_futuro(self):
        ativos = {"A": ranking(), "B": ranking(), "C": ranking(9, 7)}
        self.consulta.return_value = velas()
        b = self.abrir(ativos, CORTE + timedelta(minutes=1))
        self.assertEqual(self.consulta.call_count, 3)
        self.assertEqual([i["controle"] for i in b.values()], ["C", "C"])
        self.assertEqual(self.abrir(ativos, CORTE + timedelta(minutes=2), False), b)
        self.assertIsNone(self.abrir(ativos, CORTE, False)["A"]["resultado"])
        self.assertEqual(self.consulta.call_count, 3)
        self.gravar.assert_called_once()

    def test_janela_incompleta_e_lacuna_do_par_nao_geram_excesso(self):
        ativos = {"A": ranking(), "B": ranking(9, 7)}
        self.abrir(ativos, CORTE - timedelta(seconds=1))
        self.consulta.assert_not_called()
        self.consulta.side_effect = lambda s, *_: velas() if s == "A" else velas()[1:]
        a = self.abrir(ativos)["A"]
        self.assertEqual(a["estado"], "Sem par coberto")
        self.assertIsNone(a["referencia"])
        self.assertNotIn("excesso_pp", a)
        self.consulta.reset_mock()
        self.consulta.side_effect = None
        self.consulta.return_value = velas()
        self.assertEqual(self.abrir(ativos)["A"]["excesso_pp"], 0)
        self.consulta.assert_called_once()
        self.assertEqual(self.consulta.call_args.args[0], "B")

    def test_cache_nao_expoe_campos_livres_nem_valida_retorno_impossivel(self):
        ativos = {"A": ranking()}
        self.consulta.return_value = velas()
        self.abrir(ativos)
        bruto = json.loads(self.cache)
        item = next(iter(bruto.values()))
        item["livre"] = "privado"
        self.cache = json.dumps(bruto)
        self.assertNotIn("livre", self.abrir(ativos, consultar=False)["A"]["resultado"])
        item["corte"] = m.iso(ABRE)
        self.cache = json.dumps(bruto)
        self.assertIsNone(self.abrir(ativos, consultar=False)["A"]["resultado"])
        item.update({"corte": m.iso(CORTE), "30": float("nan")})
        self.cache = json.dumps(bruto)
        self.assertIsNone(self.abrir(ativos, consultar=False)["A"]["resultado"])


if __name__ == "__main__":
    unittest.main()
