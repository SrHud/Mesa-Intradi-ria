"""Regressões da V2 observadas em memória, sem escrever no histórico."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_aprendizado import T, rodada, tese, velas

import aprendizado as a
import gatilhos
import quantitativo as q


def condicao(modo="acima", periodo="1m", volume=None, prazo=5):
    r = dict(modo=modo, periodo=periodo, volume_min=volume, prazo_min=prazo)
    return tese(tipo_entrada="condicional", regra=r, versao="3.teste", gatilho="Fechar acima da entrada.")


def cenario(sim_a, sim_b):
    p = tese(sim=sim_a)
    r = rodada(
        propostas=[p],
        lab=dict(
            versao="B1",
            aprovadas=[p["id"]] if sim_b == 5 else [],
            segunda_votacao=True,
            placares={p["id"]: sim_b},
        ),
    )
    r["etapas"] = {"experimento": [tese(sim=sim_b)]}
    return r


def calcular(r, barras=None):
    return a.revisar([r], lambda *_: velas() if barras is None else barras, T + 500)


class CorrecaoV2(unittest.TestCase):
    def test_comparacao_com_placares_distintos(self):
        for sa, sb in [(4, 5), (5, 4), (4, 4), (5, 5)]:
            with self.subTest(placar=(sa, sb)):
                r = cenario(sa, sb)
                antes = deepcopy(r["propostas"])
                lab = calcular(r)["laboratorio"][0]
                self.assertEqual(lab["divergencias"], int(sa != sb))
                self.assertEqual(lab["so_b"], int(sb > sa))
                self.assertEqual(lab["so_a"], int(sa > sb))
                self.assertEqual(lab["ambas_rejeitadas"], int(sa == sb == 4))
                self.assertEqual(lab["ambas_aprovadas"], int(sa == sb == 5))
                self.assertEqual(r["estudos"][0]["experimental"], sb == 5)
                self.assertEqual(r["estudos"][0]["principal"], sa == 5)
                self.assertEqual(r["propostas"], antes)

    def test_recusa_cedula_invalida_veto_e_troca_de_tese(self):
        for troca in (dict(votos=[]), dict(stop=95), dict(vetos=["Sem dados"]), dict(aprovada=False)):
            r = cenario(4, 5)
            r["etapas"]["experimento"][0].update(troca)
            self.assertEqual(calcular(r)["laboratorio"], [])
            self.assertIsNone(r["estudos"][0]["experimental"])

    def test_toque_sem_fecho_nao_antecipa_entrada(self):
        r = rodada(propostas=[condicao()])
        v = [[T + 60 * i, 99.8, 100.1 if i != 1 else 103.2, 99.5, 99.9, 5] for i in range(5)]
        calcular(r, v)
        self.assertEqual(r["estudos"][0]["estado"], "sem_entrada")
        self.assertIsNone(r["estudos"][0]["r"])

    def test_reconstrucao_em_cache_respeita_mudanca_na_regra(self):
        p = condicao()
        r = rodada(propostas=[p])
        calcular(r)
        self.assertEqual(r["estudos"][0]["estado"], "alvo")
        p["regra"]["volume_min"] = 15
        calcular(r)
        self.assertEqual(r["estudos"][0]["estado"], "sem_entrada")
        p["regra"]["volume_min"] = 5
        calcular(r, [x[:5] for x in velas()])
        self.assertEqual(r["estudos"][0]["estado"], "sem_volume")

    def test_dados_e_merito_veto_decisivo(self):
        r = cenario(4, 5)
        e = r["propostas"][0]
        v = e["votos"][-1]
        v["categoria"] = "dados"
        self.assertEqual(calcular(r)["memorias"][v["agente"]]["desempenho"]["vetos_decisivos"], 0)
        v["categoria"] = "merito"
        e["vetos"] = [v["agente"] + " · vetar"]
        self.assertEqual(calcular(r)["memorias"][v["agente"]]["desempenho"]["vetos_decisivos"], 1)
        e["vetos"] = ["Preço expirado."]
        self.assertEqual(calcular(r)["memorias"][v["agente"]]["desempenho"]["vetos_decisivos"], 0)

    def test_stop_previo_cancela_entrada_futura_e_permanece_no_cache(self):
        barras = velas()
        barras[0][3] = 98
        r = rodada(propostas=[condicao()])
        calcular(r, barras)
        self.assertEqual(r["estudos"][0]["estado"], "sem_entrada")
        self.assertIn("cancelamento", r["estudos"][0])
        calcular(r, [])
        self.assertIn("cancelamento", r["estudos"][0])

    def test_prazo_e_precisao(self):
        p = condicao(periodo="5m", prazo=6)
        barras = [[99.8, 101, 99.1, 100.2], [100.5, 103.2, 100, 103]]
        self.assertEqual(q.desfecho(p, barras, 300, 2, T)["estado"], "alvo")
        p = condicao(prazo=2)
        obs = q.desfecho(p, barras, 60, 2, T, T - 45)
        self.assertEqual(obs["estado"], "sem_entrada")

    def test_mudanca_de_opiniao_exige_flag_explicita(self):
        r = cenario(5, 5)
        voto = r["propostas"][0]["votos"][0]
        voto.update(mudou=False, mudanca="Mantenho a leitura.")
        self.assertEqual(calcular(r)["memorias"][voto["agente"]]["desempenho"]["mudancas"], 0)
        voto.update(mudou=True, mudanca="Mudei a leitura.")
        self.assertEqual(calcular(r)["memorias"][voto["agente"]]["desempenho"]["mudancas"], 1)

    def test_sem_volume_com_periodo_de_cinco_minutos(self):
        p = condicao(periodo="5m", volume=10, prazo=10)
        barras = [[100, 100.3, 99.8, 100.1, 2] for _ in range(9)]
        obs = q.desfecho(p, barras, 60, 9, T + 60)
        self.assertEqual(obs["estado"], "sem_entrada")
        obs = q.desfecho(p, barras, 60, 9, T)
        self.assertEqual(obs["entrada_na_vela"], 6)
        barras[2][-1] = None
        self.assertEqual(q.desfecho(p, barras, 60, 9, T)["estado"], "sem_volume")
        barras[2] = None
        self.assertEqual(q.desfecho(p, barras, 60, 9, T)["estado"], "lacuna")

    def test_reteste_posterior_e_prazo_de_entrada(self):
        p = condicao(modo="reteste_abaixo", prazo=3)
        p.update(lado="venda", stop=101, alvo=97)
        barras = [
            [100, 100.3, 99.8, 99.9],
            [99.8, 99.95, 99.7, 99.8],
            [99.8, 100.1, 99.7, 99.8],
            [99, 100, 96, 98],
        ]
        obs = q.desfecho(p, barras, 60, 4, T)
        self.assertEqual((obs["estado"], obs["entrada_na_vela"]), ("alvo", 3))
        p["regra"]["prazo_min"] = 2
        self.assertEqual(q.desfecho(p, barras, 60, 4, T)["estado"], "sem_entrada")

    def test_regra_invalida_nao_assume_toque(self):
        for p in (
            condicao(modo="outra"),
            condicao(prazo=0),
            condicao(volume=True),
            condicao(periodo="2m"),
            condicao(prazo=20.5),
        ):
            self.assertFalse(gatilhos.valida(p))
            self.assertEqual(q.desfecho(p, [[100, 104, 100, 104]], 60, 1)["estado"], "invalido")
        self.assertIn("acima", gatilhos.descrever(condicao()))

    def test_erros_em_comum_e_calibracao(self):
        r = cenario(5, 5)
        p = r["propostas"][0]
        p["quantitativo"] = {"suficiente": True, "taxa_alvo_pct": 70}
        barras = velas()
        barras[0][3] = 98
        prof = calcular(r, barras)
        self.assertEqual(prof["calibracao"][0]["observada_pct"], 0)
        self.assertEqual(len(prof["pares"]), 10)
        for d in prof["pares"]:
            self.assertEqual((d["erros_comuns"], d["n"]), (1, 1))
        json.dumps(prof, allow_nan=False)
