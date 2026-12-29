"""Cenários históricos fabricados e isolados. Nenhuma consulta de rede."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quantitativo as q

T = 1_784_717_400


def plano(**campos):
    p = dict(
        simbolo="TESTE",
        tipo_entrada="imediata",
        lado="compra",
        entrada=100,
        stop=99,
        alvo=103,
        custo_bps=20,
        validade=q.horario(T + 1800),
    )
    return {**p, **campos}


def dados(n=18):
    return dict(
        simbolo="TESTE",
        preco=100,
        valido=True,
        historico_5m=[[T - k * 300, 100, 100.2, 99.8, 100, 55] for k in range(n, 0, -1)],
    )


class CasosQuantitativos(unittest.TestCase):
    def test_retorno_liquido_e_amostra_pequena(self):
        d = dados()
        d["historico_5m"][6][2] = 104
        x = q.analisar(plano(), d, T, {})
        self.assertFalse(x["suficiente"])
        self.assertEqual(x["n"], 1)
        self.assertEqual(x["tempo_alvo_min"], 5)
        self.assertEqual(x["acerto_pct"], 100)
        self.assertAlmostEqual(x["expectativa_r"], 2.3333, 4)
        self.assertAlmostEqual(x["liquido_pct"], 2.8)
        self.assertIsNone(x["monte_carlo"])
        self.assertIsNone(x["payoff"])
        json.dumps(x, allow_nan=False)

    def test_mesmo_resultado_com_barras_futuras(self):
        d = dados(100)
        antes = q.analisar(plano(), d, T, {})
        d["historico_5m"].extend([[T + 300 * k, 100, 1000, 20, 20, 10] for k in range(100)])
        self.assertEqual(q.analisar(plano(), d, T, {}), antes)
        self.assertEqual(antes["n"], 7)

    def test_sem_cruzar_lacunas_ou_duplicatas(self):
        for i in (0, 7, 12, 17):
            d = dados()
            d["historico_5m"].append(d["historico_5m"][i])
            self.assertEqual(q.analisar(plano(), d, T, {})["n"], 0)
            d = dados()
            del d["historico_5m"][i]
            self.assertEqual(q.analisar(plano(), d, T, {})["n"], 0)

    def test_semelhanca_exclui_movimento_incompativel(self):
        d = dados()
        d["historico_5m"][5][2] = 115
        self.assertEqual(q.analisar(plano(), d, T, {})["n"], 0)

    def test_falhas_de_identidade_relogio_e_plano(self):
        for p in [
            plano(stop=None),
            plano(entrada=True),
            plano(alvo=98),
            plano(custo_bps=0),
            plano(tipo_entrada="outra"),
            plano(validade=q.horario(T + 10)),
            plano(simbolo="OUTRO"),
        ]:
            self.assertEqual(q.analisar(p, dados(), T, {})["n"], 0)
        self.assertEqual(q.analisar(plano(), dados(), "2026-02-03T11:16", {})["n"], 0)
        self.assertEqual(q.analisar(plano(), dict(dados(), valido=False), T, {})["n"], 0)

    def test_nao_entrou_ou_dois_niveis(self):
        d = dados()
        x = q.analisar(plano(tipo_entrada="condicional", entrada=99.5), d, T, {})
        self.assertEqual((x["n"], x["sem_entrada"]), (0, 1))
        d["historico_5m"][6][2:4] = [104, 98]
        x = q.analisar(plano(), d, T, {})
        self.assertEqual((x["n"], x["ambiguos"]), (0, 1))

    def test_monte_carlo_deterministico(self):
        self.assertIsNone(q.monte_carlo([1, -1] * 29))
        a = q.analisar(plano(), dados(726), T, {})
        self.assertTrue(a["suficiente"])
        self.assertEqual(a["n"], 60)
        self.assertEqual(a["monte_carlo"], q.analisar(plano(), dados(726), T, {})["monte_carlo"])
        self.assertEqual(a["monte_carlo"]["simulacoes"], 1000)
        self.assertEqual(a["monte_carlo"]["drawdown_p95_r"], 5.0)

    def test_simetria_compra_venda_sem_atingir_niveis(self):
        for lado, stop, alvo in (("compra", 99, 103), ("venda", 101, 97)):
            a = q.analisar(plano(lado=lado, stop=stop, alvo=alvo), dados(), T, {})
            self.assertAlmostEqual(a["expectativa_r"], -0.1667, 4)

    def test_abertura_fora_do_plano_ou_gap_adverso(self):
        for tipo in ("condicional", "imediata"):
            x = q.desfecho(plano(tipo_entrada=tipo), [[98, 101, 98, 100]], 60, 1)
            self.assertEqual(x["estado"], "gap")
        barras = [[100, 101, 99.9, 100], [98, 104, 97, 101]]
        y = q.desfecho(plano(), barras, 60, 2)
        self.assertEqual(y["estado"], "stop")
        self.assertEqual(y["preco_saida"], 98)
        self.assertLess(y["r"], -1)
        self.assertGreater(y["mae_r"], 1)
