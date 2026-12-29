"""Contratos V2 sem rede, com relógios, sessões e candles sintéticos."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cotacoes as c
import radar as r

T = int(datetime(2026, 6, 30, 12, tzinfo=UTC).timestamp())


def barra(t, p=100, v=20):
    return [t, p, p + 1, p - 1, p + 0.2, v]


def ativo(s="BTC-USD"):
    d = c._inicial(s)
    serie = [barra(T - 6300 + i * 300)[1:] for i in range(21)]
    d.update(
        preco=100,
        instante=c._iso(T + 1),
        fim_5m=c._iso(T),
        serie_5m=serie,
        ohlcv_5m=serie[-4:],
        variacao_15m_pct=0.5,
        max_20=101,
        min_20=99,
        volume_relativo=2,
        barras=len(serie),
        sessao="continua",
    )
    return d


class TestRadar(unittest.TestCase):
    def setUp(self):
        self.hora = self.enterContext(patch.object(r, "time", return_value=T + 2))
        self.ler = self.enterContext(
            patch.object(c, "_ler", side_effect=AssertionError("Rede não permitida"))
        )
        r._dia_anterior.cache_clear()

    def test_varredura_duas_listas_e_paridade(self):
        def mercado(lista):
            return {s: ativo(s) for s in lista}

        with patch.object(c, "coletar", side_effect=mercado):
            curto, grande = r.escanear(), r.escanear(amplo=True)
        self.assertEqual(len(curto), 26)
        self.assertGreater(len(grande), 200)
        self.assertEqual(set(curto) - set(c.UNIVERSO), set(c.REFERENCIAS))
        self.assertTrue(all(curto[k]["somente_referencia"] for k in c.REFERENCIAS))
        self.assertTrue(all(0 <= v["score"] <= 100 for v in grande.values()))
        self.assertEqual(curto["AAPL"]["forca_relativa"], 0)
        self.assertEqual(curto["EURUSD=X"]["forca_relativa"], 1)

    def test_no_meio_do_intervalo_ignora_candle_aberto(self):
        bruto = [barra(T - 600), barra(T - 300), barra(T, 50000), barra(T + 300, 90000)]
        vetadas = bruto + [barra(T - 300, 200), barra(T - 450, 400), [T - 900, 1, 1, -2, 1, 10]]
        self.assertEqual(r._barras(bruto, 300, T + 150), bruto[:2])
        self.assertEqual(r._barras(vetadas, 300, T + 150), bruto[:1])
        self.assertIsNone(r._barras(bruto, 300, T + 150, forex=True)[0][-1])

    def test_agregacao_ancorada_na_sessao_sem_saltar_lacunas(self):
        inicio = T - 1800
        serie = [barra(inicio + i * 300, 100 + i) for i in range(48)]
        dados = r._agrupar(serie, {inicio: inicio + 14400}, 3600)
        self.assertEqual(len(dados), 4)
        self.assertEqual(dados[0], [inicio, 100, 112, 99, 111.2, 240])
        self.assertEqual(len(r._agrupar(serie, {inicio: inicio + 14400}, 14400)), 1)
        del serie[5]
        self.assertEqual(r._agrupar(serie, {inicio: inicio + 14400}, 3600)[0][0], inicio + 3600)
        self.assertEqual(r._agrupar(serie, {inicio: inicio + 14400}, 14400), [])
        self.assertEqual(
            r._agrupar(serie, {inicio: inicio + 3600, inicio + 4000: inicio + 14400}, 14400), []
        )

    def test_volume_horario_e_vwap_com_abertura_local(self):
        sessoes = {}
        serie = []
        for i in range(22):
            a = T - 1800 - (21 - i) * 86400 - (3600 if i < 10 else 0)
            sessoes[a] = a + 3600
            serie.extend([barra(a + j * 300, 100, 20 if i < 21 else 60) for j in range(6)])
        x = r._volume(serie, sessoes, T)
        self.assertEqual(x["amostra_horario"], 20)
        self.assertEqual(x["volume_horario"], 3)
        self.assertAlmostEqual(x["vwap"], 100 + 0.2 / 3)
        self.assertAlmostEqual(sum(x["perfil_volume"]["faixas_pct"]), 100)
        del serie[-3]
        self.assertIsNone(r._volume(serie, sessoes, T)["vwap"])
        self.assertIsNone(r._volume(serie, sessoes, T + 300)["volume_horario"])

    def test_posicionamento_corta_limite_e_exige_sequencia(self):
        resposta = {"result": {"timestamp": list(range(T - 1800, T + 1, 300)), "data": [1] * 6 + [9999]}}
        obj = r._posicionamento(resposta, "liquidation-volume", T + 2, "https://kraken.com")
        self.assertEqual(obj["valor"], 6)
        resposta["result"]["timestamp"].pop()
        self.assertIsNone(r._posicionamento(resposta, "liquidation-volume", T + 2, ""))

    def test_contratos_e_previsao_somente_com_identidade_e_hora(self):
        row = dict(
            symbol="PF_XBTUSD",
            tag="perpetual",
            suspended=False,
            markPrice=100,
            indexPrice=100,
            openInterest=20,
            relativeFundingRate=0.0001,
            relativeFundingRatePrediction=-0.0002,
        )
        dados = dict(serverTime=c._iso(T), tickers=[row], result="success")
        self.assertIsNone(r._ticker(dados, "ETH-USD"))
        ativo1 = r._ticker(dados, "BTC-USD")
        self.assertAlmostEqual(ativo1["funding_relativo_pct"], 0.01)
        self.assertAlmostEqual(ativo1["funding_previsto_pct"], -0.02)
        dados["serverTime"] = c._iso(T - 60)
        self.assertIsNone(r._ticker(dados, "BTC-USD"))
        dados["serverTime"] = c._iso(T + 2.5)
        self.assertIsNone(r._ticker(dados, "BTC-USD"))

    def test_livro_desatualizado_ou_cruzado_nao_serve(self):
        obj = dict(
            time=c._iso(T), auction_mode=False, bids=[[100, 1], [99, 1]], asks=[[101, 2], [102, 1]]
        )
        self.assertEqual(r._livro(obj, "")["demanda_usd"], 199)
        obj["asks"] = [[99, 1]]
        self.assertIsNone(r._livro(obj, ""))
        obj["asks"] = [[101, 2]]
        obj["time"] = c._iso(T - 40)
        self.assertIsNone(r._livro(obj, ""))

    def test_contexto_exige_referencias_alinhadas(self):
        d = {s: ativo(s) for s in c.REFERENCIAS}
        d["^VIX"]["variacao_15m_pct"] = -1
        self.assertEqual(r.contexto(d)["regime"], "Apetite por risco")
        d["^VIX"]["fim_5m"] = c._iso(T - 300)
        self.assertEqual(r.contexto(d)["regime"], "Indeterminado")
        d["^VIX"]["fim_5m"] = c._iso(T)
        d["^VIX"]["instante"] = c._iso(T - 100)
        self.assertEqual(r.contexto(d)["regime"], "Indeterminado")

    def test_sem_rede_para_entrada_invalida(self):
        invalido = ativo()
        invalido["valido"] = False
        self.assertEqual(r.enriquecer({"BTC-USD": invalido}, ["BTC-USD", "AAPL", "^VIX"]), {})
        agora = datetime.fromtimestamp(T, UTC)
        self.assertEqual(r.recuperar("http://outro", agora - timedelta(hours=1), agora), [])
        self.assertEqual(r.recuperar("BTC-USD", agora.replace(tzinfo=None), agora), [])
        self.assertEqual(r.recuperar("BTC-USD", agora, agora + timedelta(hours=1)), [])
        self.ler.assert_not_called()

    def test_recuperacao_nao_antecipa_barras(self):
        agora = datetime.fromtimestamp(T, UTC)
        self.ler.side_effect = None
        self.ler.return_value = [[T - i * 60, 99, 101, 100, 100, 20] for i in range(50)]
        x = r.recuperar("BTC-USD", agora - timedelta(minutes=20, seconds=2), agora + timedelta(minutes=2))
        self.assertEqual(len(x), 20)
        self.assertEqual(x[0][0], T - 1200)
        self.assertEqual(x[-1][0], T - 60)

    def test_disponibilidade_parcial_degrada_sem_inventar(self):
        self.ler.side_effect = OSError("API indisponível")
        x = r.enriquecer({"BTC-USD": ativo()}, ["BTC-USD"])["BTC-USD"]
        self.assertEqual(len(x["historico_5m"]), 21)
        self.assertFalse(x["historico_1m"])
        self.assertTrue(x["avisos_radar"])
        self.assertIsNone(x["derivativos"])
        self.assertFalse(x["fontes_radar"])

    def test_inconsistencia_entre_series_bloqueia_historia(self):
        pedidos = [(300, T - 7200, T, "fonte")]
        obj = {"fonte": [[T - 300, 100, 103, 102, 102, 30], [T - 6900, 99, 102, 101, 102, 10]]}
        x = r._processar("BTC-USD", ativo(), pedidos, obj)
        self.assertTrue(x["divergencia"])
        self.assertEqual(len(x["historico_5m"]), 21)

    def test_fases_nao_usam_parcial(self):
        d = ativo()
        a = r._medir(d)
        d["parcial_5m"] = [100, 40000, 10, 10]
        self.assertEqual(r._medir(d), a)
        d["serie_5m"][-1][1] = 150
        self.assertTrue(r._medir(d)["rompimento_falso"])


if __name__ == "__main__":
    unittest.main()
