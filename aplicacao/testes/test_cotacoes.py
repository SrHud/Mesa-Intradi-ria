"""Contratos das duas fontes. Fixtures inteiramente sintéticas e sem rede."""

import json
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cotacoes as c

FIM = 1_800_000_000  # múltiplo de 300
AGORA = FIM + 10


def _velas():
    # Vinte e uma velas fechadas + uma aberta com preço e volume extremos.
    return [
        [FIM - (21 - i) * 300, 100 + i, 102 + i, 99 + i, 101 + i, 10 if i < 20 else 30] for i in range(21)
    ] + [[FIM, 121, 999, 119, 122, 999]]


def _yahoo(simbolo="AAPL", tipo="EQUITY"):
    colunas = dict(
        zip(
            ("t", "open", "high", "low", "close", "volume"),
            [list(col) for col in zip(*_velas(), strict=False)],
            strict=False,
        )
    )
    regular = dict(start=FIM - 7200, end=FIM + 3600)
    meta = dict(
        symbol=simbolo,
        currency="USD",
        instrumentType=tipo,
        dataGranularity="5m",
        regularMarketTime=FIM + 2,
        regularMarketPrice=121.3,
        currentTradingPeriod=dict(regular=regular),
    )
    serie = dict(meta=meta, timestamp=colunas.pop("t"), indicators=dict(quote=[colunas]))
    return {"chart": {"result": [serie], "error": None}}


def _coinbase(hora=FIM + 2):
    ticker = {
        "time": datetime.fromtimestamp(hora, UTC).isoformat(),
        "price": "121.30",
        "bid": "121.29",
        "ask": "121.31",
    }
    candles = [[t, minima, h, o, close, v] for t, o, h, minima, close, v in reversed(_velas())]
    return [ticker, candles]


class TestCotacoes(unittest.TestCase):
    def setUp(self):
        self.agora = self.enterContext(patch.object(c, "time", return_value=AGORA))
        self.ler = self.enterContext(patch.object(c, "_ler"))

    def test_universo_e_selecao(self):
        self.assertEqual(
            set(c._inicial(s)["classe"] for s in c.UNIVERSO),
            {"acao_br", "acao_us", "forex", "cripto", "commodity"},
        )
        self.assertEqual(c.coletar([]), {})
        with self.assertRaises(ValueError):
            c.coletar(["https://desconhecido"])
        self.ler.assert_not_called()
        self.ler.return_value = _yahoo()
        self.assertEqual(list(c.coletar(["AAPL", "AAPL"])), ["AAPL"])
        self.ler.assert_called_once()

    def test_fechamento_de_referencia_diario_respeita_a_janela_da_fonte(self):
        for s, anterior, inicio_janela, esperado in (
            ("BOVA11.SA", 110, 93, 110),
            ("BOVA11.SA", None, 93, None),
            ("BOVA11.SA", True, 93, None),
            ("PETR4.SA", None, 36, 36),
        ):
            with self.subTest(simbolo=s, anterior=anterior):
                amostra = _yahoo(s)
                meta = amostra["chart"]["result"][0]["meta"]
                meta.update(currency="BRL", previousClose=anterior, chartPreviousClose=inicio_janela)
                self.ler.return_value = amostra
                d = c.coletar(s)[s]
                self.assertEqual(d.get("fechamento_anterior"), esperado)
                self.assertEqual(d["somente_referencia"], s == "BOVA11.SA")

    def test_janela_e_volume_anteriores_sem_vazamento_da_vela_aberta(self):
        self.ler.return_value = _yahoo()
        d = c.coletar("AAPL")["AAPL"]
        self.assertEqual(d["erro"], "")
        self.assertEqual(d["preco"], 121.3)
        self.assertEqual(d["instante"], c._iso(FIM + 2))
        self.assertEqual(d["fim_5m"], c._iso(FIM))
        self.assertEqual(d["parcial_5m"], [121, 999, 119, 122])
        self.assertEqual(d["serie_5m"], [b[1:] for b in _velas()[:-1]])
        self.assertEqual(d["ohlcv_5m"], d["serie_5m"][-4:])
        self.assertEqual((d["min_20"], d["max_20"], d["volume_relativo"]), (99, 121, 3))
        self.assertEqual(d["atr_14"], 3)
        self.assertAlmostEqual(d["variacao_15m_pct"], 100 * (121 / 118 - 1), places=5)
        self.assertAlmostEqual(d["variacao_60m_pct"], 100 * (121 / 109 - 1), places=5)

    def test_mapeamento_coinbase_ordem_tempo_ohlcv(self):
        self.ler.side_effect = _coinbase()
        d = c.coletar(["ETH-USD"])["ETH-USD"]
        self.assertEqual((d["erro"], d["sessao"], d["fim_sessao"]), ("", "continua", None))
        self.assertEqual((d["bid"], d["ask"]), (121.29, 121.31))
        self.assertEqual(d["parcial_5m"], [121, 999, 119, 122])
        self.assertTrue(d["url_candles"].endswith(f"&start={c._iso(FIM + 2 - 7200)}&end={d['instante']}"))
        self.assertEqual(d["serie_5m"], [b[1:] for b in _velas()[:-1]])

    def test_parcial_ausente_conflitante_ou_invalida_nao_contamina_fechadas(self):
        for caso in ("ausente", "duplicada", "sem máxima", "OHLC invertido", "cotação externa", "tick"):
            with self.subTest(caso=caso):
                ticker, candles = _coinbase()
                if caso == "ausente":
                    del candles[0]
                elif caso == "duplicada":
                    candles.append(candles[0])
                elif caso == "sem máxima":
                    candles[0][2] = None
                elif caso == "OHLC invertido":
                    candles[0][2] = 118
                elif caso == "cotação externa":
                    ticker["price"] = "118"
                else:
                    candles[0][0] = FIM + 2
                self.ler.side_effect = [ticker, candles]
                d = c.coletar("BTC-USD")["BTC-USD"]
                self.assertFalse(d["erro"])
                self.assertIsNone(d["parcial_5m"])
                self.assertEqual(d["serie_5m"], [b[1:] for b in _velas()[:-1]])
                self.assertEqual(d["volume_relativo"], 3)

    def test_parcial_vence_ao_mudar_intervalo(self):
        self.agora.return_value = FIM + 300
        self.ler.side_effect = _coinbase()
        self.assertIsNone(c.coletar("ETH-USD")["ETH-USD"]["parcial_5m"])

    def test_lacuna_nao_pode_ser_preenchida(self):
        ticker, candles = _coinbase()
        del candles[3]
        self.ler.side_effect = [ticker, candles]
        d = c.coletar("BTC-USD")["BTC-USD"]
        self.assertTrue(d["erro"])
        self.assertEqual(d["barras"], 2)
        self.assertIsNone(d["variacao_15m_pct"])

    def test_nao_avanca_horario_de_preco_atrasado_com_velas_posteriores(self):
        self.ler.side_effect = _coinbase(FIM - 590)
        d = c.coletar("BTC-USD")["BTC-USD"]
        self.assertEqual(d["instante"], c._iso(FIM - 590))
        self.assertEqual(d["fim_5m"], c._iso(FIM - 600))
        self.assertEqual(d["barras"], 19)
        self.assertIsNone(d["volume_relativo"])

    def test_mercado_fechado_e_proxies(self):
        self.agora.return_value = FIM + 3600
        self.ler.return_value = _yahoo("GLD", "ETF")
        d = c.coletar("GLD")["GLD"]
        self.assertEqual((d["classe"], d["proxy"], d["sessao"]), ("acao_us", "ouro", "fora"))
        self.assertTrue(d["erro"])
        self.assertEqual(d["fim_sessao"], c._iso(FIM + 3600))
        self.assertIsNone(c._inicial("GC=F")["proxy"])

    def test_sem_volume_negociado_no_forex(self):
        self.ler.return_value = _yahoo("EURUSD=X", "CURRENCY")
        d = c.coletar("EURUSD=X")["EURUSD=X"]
        self.assertEqual(d["erro"], "")
        self.assertIsNone(d["volume_relativo"])
        self.assertTrue(all(b[4] is None for b in d["serie_5m"]))
        self.assertTrue(d["aviso"])

    def test_rejeita_preco_invalido_e_ausencia_de_timestamp(self):
        for campo, valor in [
            ("time", None),
            ("time", "2026-01-01T00:00:00"),
            ("ask", 10),
            ("price", "NaN"),
            ("price", -1),
            ("price", True),
        ]:
            with self.subTest(campo=campo, valor=valor):
                ticker, candles = _coinbase()
                ticker[campo] = valor
                self.ler.side_effect = [ticker, candles]
                d = c.coletar("BTC-USD")["BTC-USD"]
                self.assertTrue(d["erro"])
                self.assertIsNone(d["preco"])
                json.dumps(d, allow_nan=False)

    def test_rejeita_preco_futuro(self):
        self.ler.side_effect = _coinbase(AGORA + 90)
        d = c.coletar("SOL-USD")["SOL-USD"]
        self.assertIn("futuro", d["erro"])

    def test_falha_de_um_ativo_nao_invalida_outra_consulta(self):
        def consultar(url):
            if "MSFT" in url:
                raise URLError("detalhes privados da rede")
            return _yahoo()

        self.ler.side_effect = consultar
        a = c.coletar(["MSFT", "AAPL", "NVDA"])
        self.assertTrue(a["MSFT"]["erro"])
        self.assertNotIn("privados", a["MSFT"]["erro"])
        self.assertEqual(a["AAPL"]["erro"], "")
        self.assertTrue(a["NVDA"]["erro"])  # símbolo errado na resposta


if __name__ == "__main__":
    unittest.main()
