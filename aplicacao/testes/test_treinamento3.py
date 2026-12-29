"""Isolamento temporal e calibração do treinamento sem IA."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quantitativo as q
import treinamento as tr

T = 1_784_717_400
CFG = dict(janela_min=30, rr_min=2, piso_custo_bps={"acao_us": 10})


def bloco(t):
    # Variação de 1% completada só na sexta vela do contexto.
    a = [[t + k * 300, 99, 99.1, 98.9, 99, 20] for k in range(5)]
    a.append([t + 5 * 300, 99, 100.1, 98.9, 100, 25])
    return a + [[t + k * 300, 100, 100.1, 99.9, 100, 20] for k in range(6, 12)]


def dados(n):
    return dict(
        TESTE=dict(
            simbolo="TESTE",
            classe="acao_us",
            historico_5m=[b for i in range(n) for b in bloco(T + i * 3600)],
        )
    )


class Treinamento(unittest.TestCase):
    def test_controle_futuro_nao_altera_previsoes_anteriores(self):
        d = dados(40)
        fim = T + 40 * 3600
        original = tr.executar(d, fim, CFG)
        self.assertEqual(original["janelas"], 40)
        self.assertEqual(original["estrategias"][0]["previsoes"], 10)
        # Spoiler no último bloco. Só o resultado final pode mudar, a previsão já estava feita.
        d["TESTE"]["historico_5m"][-1][2] = 107
        alterado = tr.executar(d, fim, CFG)
        self.assertEqual(alterado["rastros"][:-1], original["rastros"][:-1])
        antes = original["rastros"][-1]["par"][0]
        agora = alterado["rastros"][-1]["par"][0]
        self.assertEqual(antes["prevista"], agora["prevista"])
        self.assertNotEqual(antes["estado"], agora["estado"])
        self.assertEqual(agora["anteriores"], 39)
        self.assertEqual(alterado["estrategias"][0]["brier"], 0.1)
        self.assertEqual(alterado["estrategias"][0]["calibracao"][0]["observada_pct"], 10)
        self.assertLess(agora["estresse_r"], agora["r"])

    def test_rejeita_periodo_futuro_reuso_de_resultados_e_mutacao(self):
        d = dados(41)
        original = deepcopy(d)
        fim = T + 40 * 3600
        contagem = []
        antes = tr.executar(d, fim, CFG, lambda *x: contagem.append(x))
        self.assertEqual(antes, tr.executar(dados(40), fim, CFG))
        self.assertEqual(contagem, [(1, 1, "TESTE")])
        self.assertEqual(d, original)
        self.assertTrue(
            all(
                x["fim"] <= y["decisao"]
                for x, y in zip(antes["rastros"], antes["rastros"][1:], strict=False)
            )
        )
        json.dumps(antes, allow_nan=False)

    def test_amostra_pequena_nao_vira_probabilidade(self):
        r = tr.executar(dados(30), T + 30 * 3600, CFG)
        for e in r["estrategias"]:
            self.assertEqual(e["n"], 30)
            self.assertIsNone(e["brier"])
            self.assertEqual(e["calibracao"], [])

    def test_guardas_e_sem_cobertura(self):
        mercado = dados(2)
        fim = T + 2 * 3600
        for entrada in [
            dict(instante=q.horario(fim + 50)),
            dict(simbolo="OUTRO"),
            dict(classe="invalida"),
        ]:
            r = tr.executar(dict(TESTE=dict(mercado["TESTE"], **entrada)), fim, CFG)
            self.assertEqual(r["ativos"], 0)
            self.assertTrue(r["avisos"])
        self.assertRaises(ValueError, tr.executar, mercado, "2026-01-01", CFG)
        self.assertRaises(ValueError, tr.executar, mercado, fim, dict(CFG, janela_min=0))
        mercado["TESTE"]["historico_5m"][7][2:4] = [110, 90]
        r = tr.executar(mercado, fim, CFG)
        self.assertEqual(r["cobertura_pct"], 50)
        self.assertEqual(r["estrategias"][0]["n"], r["estrategias"][1]["n"])

    def test_taxas_com_incerteza_e_contexto(self):
        serie = dados(90)["TESTE"]
        serie["preco"] = 100
        fim = T + 90 * 3600
        # O último contexto compara primeiro apenas a forma do preço e depois a sessão.
        p = dict(
            simbolo="TESTE",
            entrada=100,
            stop=98,
            alvo=103,
            custo_bps=10,
            tipo_entrada="imediata",
            lado="compra",
        )
        r = q.analisar(p, serie, fim, CFG)
        self.assertGreater(r["n"], r["contextual"]["n"])
        self.assertGreater(r["contextual"]["n"], 0)
        self.assertEqual(r["taxa_alvo_pct"] + r["taxa_stop_pct"] + r["taxa_prazo_pct"], 100)
        self.assertEqual(r["ic_alvo_pct"][0], 0)
        self.assertGreater(r["ic_alvo_pct"][1], r["ic_alvo_pct"][0])
        self.assertEqual(r["cobertura_pct"], 100)

    def test_cobertura_baixa_bloqueia_amostra_grande(self):
        serie = dados(100)["TESTE"]
        for b in serie["historico_5m"]:
            b[1:5] = [100, 100.1, 99.9, 100]
        for i in range(40):
            serie["historico_5m"][12 * i + 6][2:4] = [110, 90]
        serie["preco"] = 100
        p = dict(
            simbolo="TESTE",
            entrada=100,
            stop=99,
            alvo=103,
            custo_bps=10,
            tipo_entrada="imediata",
            lado="compra",
        )
        r = q.analisar(p, serie, T + 100 * 3600, CFG)
        self.assertGreater(r["n"], 30)
        self.assertLess(r["cobertura_pct"], 70)
        self.assertFalse(r["suficiente"])
