"""Testes sintéticos de janelas pareadas, custos e cobertura do laboratório V6."""

from copy import deepcopy
from datetime import datetime, timedelta, UTC
import json
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import decisao5
import laboratorio6 as lab
import motor as m

# 10h em Brasília, na grade de horas pares.
T = datetime(2026, 1, 8, 13, tzinfo=UTC)
S = "BTC-USD"


def tela(s=S, teto=103):
    return dict(
        simbolo=s,
        classe="cripto",
        moeda="USD",
        fonte="Coinbase Exchange",
        preco=100,
        bid=99.98,
        ask=100,
        selecionado=False,
        valido=True,
        instante=m.iso(T),
        fim_5m=m.iso(T),
        atr_14=1,
        serie_5m=[[100, teto, 99, 100, 200] for _ in range(21)],
    )


def arquivo(n=6):
    linhas = []
    for i in range(n):
        t = int((T + timedelta(days=i)).timestamp())
        for j in range(-21, 24):
            if j < 0:
                dados = [100, 103, 99, 100, 100]
            elif j == 3:
                dados = [100, 103, 99.9, 100, 100]
            else:
                dados = [100, 100.3, 99.9, 100, 100]
            linhas.append([t + j * 300, *dados])
    fim = T + timedelta(days=n - 1, hours=2)
    return {S: dict(historico_5m=linhas)}, {S: dict(tela(), instante=m.iso(fim))}, fim


class Base(TestCase):
    def setUp(self):
        self.cfg = m.parametros()
        self.cfg["piso_custo_bps"]["cripto"] = 10
        self.cfg["custos6"] = {}
        self.cfg["ruido_atr6"] = 0.25

    def estudar(self, series, mercado, corte):
        return lab.estudar(series, mercado, self.cfg, corte)


class Fotografia(Base):
    def test_compara_recusados_e_mantem_rodada_inteira(self):
        dados = {
            "BTC-USD": tela(),
            "ETH-USD": tela("ETH-USD", 102.6),
            "SOL-USD": tela("SOL-USD", 102.2),
        }
        dados[S]["selecionado"] = True
        inicial = deepcopy((dados, self.cfg))
        foto = lab.fotografia(dados, self.cfg, T)
        self.assertEqual((dados, self.cfg), inicial)
        self.assertEqual(foto["elegiveis"], 3)
        self.assertEqual(foto["uniao"], sorted(dados))
        referencia, intermediaria, leve = foto["criterios"]
        self.assertEqual(referencia["simbolos"], [S])
        self.assertEqual(intermediaria["novos"], ["ETH-USD"])
        self.assertEqual(leve["novos"], ["ETH-USD", "SOL-USD"])
        self.assertEqual(sum(foto["motivos"].values()), 2)
        json.dumps(foto, allow_nan=False)

    def test_exclusoes_antes_do_ranking(self):
        dados = {
            "BTC-USD": dict(tela(), bid=None, ask=None),
            "ETH-USD": dict(tela("ETH-USD"), instante=m.iso(T + timedelta(seconds=1))),
            "SOL-USD": dict(tela("SOL-USD"), instante=m.iso(T - timedelta(seconds=91))),
            "ADA-USD": dict(tela("ADA-USD"), divergencia=True),
            "BASE": dict(tela("BASE"), somente_referencia=True),
            "LTC-USD": dict(tela("LTC-USD"), moeda="BRL"),
            "AAPL": tela("AAPL"),
        }
        foto = lab.fotografia(dados, self.cfg, T)
        self.assertFalse(foto["uniao"])
        self.assertEqual(sum(foto["motivos"].values()), len(dados))
        self.assertTrue(any("ofertas" in m for m in foto["motivos"]))

    def test_custo_personalizado_e_stop_dentro_do_spread(self):
        book = {S: tela()}
        self.cfg["custos6"] = {
            "simbolos": {S: dict(entrada_bps=23, saida_bps=24, deslizamento_bps=1)}
        }
        novo = lab.fotografia(book, self.cfg, T)
        self.assertFalse(novo["uniao"])
        self.assertAlmostEqual(novo["itens"][0]["custo_bps"], 50.0004, places=4)
        self.cfg["custos6"] = {}
        book[S]["bid"] = 98.99
        novo = lab.fotografia(book, self.cfg, T)
        self.assertFalse(novo["uniao"])
        self.assertIn(lab.STOP_CURTO, novo["itens"][0]["motivo"])

    def test_stop_ruidoso_e_filtro_de_alcance(self):
        dados = {S: dict(tela(), atr_14=5)}
        foto = lab.fotografia(dados, self.cfg, T)
        self.assertFalse(foto["uniao"])
        dados[S]["atr_14"] = 0.1
        foto = lab.fotografia(dados, self.cfg, T)
        self.assertIn(lab.ALVO_DISTANTE, foto["itens"][0]["motivo"])
        self.assertFalse(foto["uniao"])

    def test_niveis_otimizados_coincidem_com_pivos_da_referencia(self):
        dados = tela()
        for i in range(21):
            dados["serie_5m"][i] = [100, 100 + (i % 3) * 0.6, 100 - (i % 5) * 0.5, 100, 100]
        for preco in (98, 99, 99.95, 100, 101.2, 102):
            dados["serie_5m"][-1] = [100, max(100, preco), min(100, preco), preco, 100]
            niveis = lab._pivos(dados["serie_5m"], 5)
            for sentido in (1, -1):
                self.assertEqual(niveis[sentido], decisao5._niveis(dados, preco, sentido))


class Historico(Base):
    def test_horizontes_pareados_e_custos(self):
        series, mercado, corte = arquivo()
        original = deepcopy((series, mercado, self.cfg))
        saida = self.estudar(series, mercado, corte)
        self.assertEqual((series, mercado, self.cfg), original)
        self.assertEqual((saida["janelas"], saida["completas"]), (1, 1))
        self.assertEqual(saida["dias"], 1)
        self.assertEqual(saida["inicio_teste"], "2026-01-13")
        for chave in ("cenarios", "cenarios15"):
            resultados = saida[chave]
            self.assertEqual(len(resultados), 12)
            for c in resultados:
                self.assertEqual(c["entradas"], 1)
                self.assertEqual(c["candidatos"], 1)
                self.assertEqual(c["alvos"], int(c["prazo_min"] > 15))
                self.assertLess(c["estresse_r"], c["media_r"])
                self.assertIsNone(c["ic95_r"])
                self.assertFalse(c["suficiente"])
                self.assertEqual(len(c["evolucao"]), 1)
        json.dumps(saida, allow_nan=False)

    def test_corte_e_dados_posteriores(self):
        series, mercado, corte = arquivo()
        antes = self.estudar(series, mercado, corte)
        series[S]["historico_5m"].extend(
            [[int(corte.timestamp()) + j * 300, 100, 999, 1, 200, 500] for j in range(600)]
        )
        self.assertEqual(self.estudar(series, mercado, corte), antes)
        mercado[S]["instante"] = m.iso(corte - timedelta(seconds=1))
        self.assertEqual(self.estudar(series, mercado, corte)["janelas"], 0)
        with self.assertRaises(ValueError):
            self.estudar(series, mercado, corte.replace(tzinfo=None))

    def test_lacuna_futura_invalida_ate_horizonte_curto_sem_apagar_plano(self):
        for duplicar in (False, True):
            series, mercado, corte = arquivo()
            velas = series[S]["historico_5m"]
            if duplicar:
                velas.append(velas[-1])
            else:
                velas.pop()
            saida = self.estudar(series, mercado, corte)
            self.assertEqual(saida["janelas"], 1)
            self.assertEqual(saida["completas"], 0)
            for c in saida["cenarios"] + saida["cenarios15"]:
                self.assertEqual(c["falhas"], {"lacuna": 1})
                self.assertEqual((c["candidatos"], c["entradas"]), (1, 0))
                self.assertIsNone(c["media_r"])

    def test_primeira_vela_ambiguidades_e_stop_precoce(self):
        series, mercado, corte = arquivo()
        primeira = series[S]["historico_5m"][-24]
        primeira[3] = 98
        saida = self.estudar(series, mercado, corte)
        for c in saida["cenarios"]:
            self.assertEqual((c["stops_precoces"], c["stops"]), (1, 1))
            self.assertAlmostEqual(c["media_r"], -1)
        primeira[2] = 104
        saida = self.estudar(series, mercado, corte)
        for c in saida["cenarios"]:
            self.assertEqual(c["falhas"], {"ambiguo": 1})
            self.assertIsNone(c["media_r"])

    def test_dias_completos_e_intervalo_reprodutivel(self):
        series, mercado, corte = arquivo(11)
        saida = self.estudar(series, mercado, corte)
        self.assertEqual(saida["dias"], 6)
        self.assertEqual(saida, self.estudar(series, mercado, corte))
        for c in saida["cenarios"]:
            self.assertEqual(c["ic95_r"], [c["media_r"], c["media_r"]])
            self.assertEqual(c["dias"], 6)
            self.assertFalse(c["suficiente"])

    def test_identidade_moeda_periodo_e_frequencia(self):
        series, mercado, corte = arquivo()
        for campo, valor in (
            ("moeda", "BRL"),
            ("classe", "forex"),
            ("simbolo", "ETH-USD"),
            ("fonte", "Outra"),
            ("periodo", "1m"),
            ("passo", 60),
        ):
            with self.subTest(campo=campo):
                d = {S: dict(series[S], **{campo: valor})}
                self.assertEqual(self.estudar(d, mercado, corte)["janelas"], 0)
        for campo, valor in (("classe", "acao_us"), ("moeda", "BRL"), ("somente_referencia", True)):
            d = {S: dict(mercado[S], **{campo: valor})}
            self.assertEqual(self.estudar(series, d, corte)["janelas"], 0)
        linhas = series[S]["historico_5m"]
        linhas.append([linhas[-1][0] + 60, 100, 101, 99, 100, 100])
        self.assertEqual(self.estudar(series, mercado, corte)["janelas"], 0)

    def test_custo_historico_nao_importa_spread_do_retrato(self):
        series, mercado, corte = arquivo()
        self.cfg["custos6"] = {
            "pracas": {"Coinbase Exchange": dict(entrada_bps=5, saida_bps=6, deslizamento_bps=1)}
        }
        saida = self.estudar(series, mercado, corte)
        self.assertEqual(saida["custos_bps"], {S: 12})
        mercado[S].update(preco=999, bid=700, ask=1700)
        self.assertEqual(saida, self.estudar(series, mercado, corte))
