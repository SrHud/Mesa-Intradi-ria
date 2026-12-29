"""Contratos de proveniência, corte temporal e interpretação da amostra spot."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sentimento as s


class TestSentimento(unittest.TestCase):
    def setUp(self):
        self.t = datetime.now(UTC)
        self.rede = self.enterContext(
            patch.object(s.c, "_ler", side_effect=AssertionError("Não acessar a internet."))
        )
        self.fin = self.enterContext(
            patch.object(s, "_consultar_finra", side_effect=AssertionError("Não acessar FINRA."))
        )
        pasta = Path(self.enterContext(TemporaryDirectory()))
        self.csv = pasta / "sentimento.csv"
        self.enterContext(patch.object(s, "CSV", self.csv))

    def definir(self, d):
        self.rede.side_effect = None
        self.rede.return_value = d

    def test_finra_recusa_outro_ativo_data_antiga_e_ambigua(self):
        def row(simb, dias):
            return dict(
                symbolCode=simb,
                settlementDate=(self.t.date() - timedelta(days=dias)).isoformat(),
                currentShortPositionQuantity=12000,
                previousShortPositionQuantity=10000,
            )

        self.fin.side_effect = None
        self.fin.return_value = [row("MSFT", 3), row("AAPL", 39), row("AAPL", -1)]
        self.assertEqual(s._finra("AAPL", self.t), [])
        self.fin.return_value += [row("AAPL", 12)]
        item = s._finra("AAPL", self.t)[0]
        self.assertEqual(item["valor"], 12000)
        self.assertEqual(item["saldo_anterior"], 10000)
        self.assertIsNone(item["instante"])
        self.fin.return_value += [row("AAPL", 12)]
        self.assertEqual(s._finra("AAPL", self.t), [])

    def test_agressao_inverte_lado_maker_e_descarta_futuro(self):
        trades = [
            dict(
                trade_id=i,
                time=(self.t - timedelta(seconds=i)).isoformat(),
                price=10,
                size=1,
                side="sell" if i < 8 else "buy",
            )
            for i in range(-1, 10)
        ]
        self.definir(trades + [trades[2]])
        x = s._coinbase("BTC-USD", self.t)
        self.assertEqual(x[0]["n"], 10)
        self.assertEqual(x[0]["valor"], 80)
        self.assertEqual(x[1]["tipo"], "spot_usd")

    def test_par_kraken_e_limite_de_idade(self):
        dados = {"error": [], "result": {"XXBTZUSD": [["100", "1", self.t.timestamp() - 100]]}}
        self.definir(dados)
        self.assertEqual(s._kraken("BTC-USD", self.t), [])
        dados["result"]["XXBTZUSD"][0][2] = self.t.timestamp() - 7
        self.assertEqual(s._kraken("ETH-USD", self.t), [])
        self.assertEqual(s._kraken("BTC-USD", self.t)[0]["valor"], 100)

    def test_comparacao_spot_exige_janela_comum(self):
        def amostra(url):
            if "kraken.com" in url:
                return {"error": [], "result": {"SOLUSD": [["101", "1", self.t.timestamp() - delta]]}}
            return [dict(trade_id=1, time=self.t.isoformat(), price=100, size=1, side="buy")]

        self.rede.side_effect = amostra
        delta = 7
        self.assertEqual(s.extras(["SOL-USD"], self.t)["SOL-USD"]["diferenca_spot_pct"], 1)
        delta = 16
        self.assertIsNone(s.extras(["SOL-USD"], self.t)["SOL-USD"]["diferenca_spot_pct"])

    def test_volatilidade_indice_identidade_e_corte(self):
        meta = dict(
            symbol="^VXAPL",
            instrumentType="INDEX",
            regularMarketTime=self.t.timestamp() - 1800,
            regularMarketPrice=23,
        )
        self.definir({"chart": {"result": [dict(meta=meta)]}})
        self.assertEqual(s._vol("AAPL", self.t)[0]["valor"], 23)
        self.assertFalse(s._vol("IBM", self.t))
        meta["regularMarketTime"] = self.t.timestamp() + 10
        self.assertFalse(s._vol("AAPL", self.t))

    def test_dvol_ignora_candle_ainda_em_curso(self):
        fim = int(self.t.timestamp() // 60) * 60000
        self.definir({"result": {"data": [[fim - 60000, 58, 60, 57, 59], [fim, 57, 100, 56, 87]]}})
        self.assertEqual(s._dvol("ETH-USD", self.t)[0]["valor"], 59)

    def test_arquivo_autorizado_e_qualificado_como_local(self):
        def ler(url, instante):
            self.csv.write_text(
                "simbolo,tipo,valor,instante,url\nPETR4.SA,emprestimo,2300,"
                + instante.isoformat()
                + ","
                + url
                + "\n",
                encoding="utf-8",
            )
            return s.extras(["PETR4.SA"], self.t)["PETR4.SA"]["medidas"]

        url = "https://www.b3.com.br/arquivo.csv"
        self.assertTrue(ler(url, self.t)[0]["local"])
        self.assertFalse(ler(url, self.t - timedelta(days=8)))
        self.assertFalse(ler(url, self.t + timedelta(seconds=1)))
        for item in (
            "https://b3.com.br.example.org/a",
            "http://b3.com.br/a",
            "https://b3.com.br/a?token=1",
        ):
            self.assertFalse(ler(item, self.t))
        self.rede.assert_not_called()

    def test_sem_consulta_em_replay(self):
        self.assertEqual(s.extras(["BTC-USD", "AAPL"], self.t - timedelta(days=30)), {})
        self.assertEqual(s.extras(["http://estranho", "EURUSD=X"], self.t), {})
        with self.assertRaises(ValueError):
            s.extras(["BTC-USD"], self.t.replace(tzinfo=None))
        self.rede.assert_not_called()
        self.fin.assert_not_called()


if __name__ == "__main__":
    unittest.main()
