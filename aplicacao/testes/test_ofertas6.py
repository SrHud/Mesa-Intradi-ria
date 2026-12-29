"""Ofertas locais e IEX com dados sintéticos. Nenhuma chamada externa."""

import json
import os
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cotacoes
import fluxo4
import ofertas6 as o

AGORA = datetime(2026, 12, 28, 15, 0, 15, tzinfo=UTC)
TS = "2026-12-28T15:00:12Z"
IEX = {"bp": 99.98, "ap": 100.01, "bs": 1, "as": 2, "t": TS}


def preco(s="AAPL", **extras):
    d = cotacoes._inicial(s)
    d.update(valido=True, preco=100, instante="2026-12-28T15:00:10Z")
    d.update(extras)
    return d


def oferta(s="AAPL"):
    return dict(
        simbolo=s,
        moeda=preco(s)["moeda"],
        fonte="Mesa BR",
        instante=TS,
        bid=99.99,
        ask=100.02,
    )


def ler(d, linhas):
    raw = linhas if isinstance(linhas, bytes) else json.dumps(linhas).encode()
    with patch.object(Path, "open", mock_open(read_data=raw)):
        return o.locais(d, list(d), AGORA)


class Ofertas(unittest.TestCase):
    def test_reutiliza_consulta_iex_e_preserva_negocio(self):
        d = preco()
        dado = {"AAPL": d}
        env = dict(MESA_ALPACA="1", APCA_API_KEY_ID="id", APCA_API_SECRET_KEY="chave")
        with (
            fluxo4.Rodada([]),
            patch.dict(os.environ, env),
            patch.object(fluxo4, "_virada", return_value=False),
            patch.object(fluxo4, "time", return_value=AGORA.timestamp()),
            patch.object(o, "locais", return_value=None),
            patch.object(fluxo4, "_leitura", return_value={"AAPL": {"latestQuote": IEX}}) as req,
        ):
            fluxo4.atualizar_finalistas(dado, ["AAPL"], AGORA)
            req.assert_called_once()
            self.assertIn("feed=iex", req.call_args.args[0])
        self.assertEqual((d["bid"], d["ask"]), (99.98, 100.01))
        self.assertEqual((d["preco"], d["instante"]), (100, preco()["instante"]))
        self.assertEqual(d["oferta6"]["fonte"], "Alpaca IEX")
        self.assertNotIn("chave", json.dumps(d))
        self.assertEqual(ler(dado, [oferta()]), 0)

    def test_pontas_incompativeis(self):
        for chave, valor in (
            ("bs", 0),
            ("as", None),
            ("bp", True),
            ("ap", float("nan")),
            ("bx", "X"),
            ("bp", 100.01),
            ("ap", 99.99),
            ("ap", 150),
            ("t", "2026-12-28T15:00:16Z"),
            ("t", "2026-12-28T14:59:59Z"),
            ("t", "2026-12-28T15:00:12"),
        ):
            with self.subTest(chave=chave, valor=valor):
                d = preco()
                self.assertFalse(o.iex(d, "AAPL", {**IEX, chave: valor}, AGORA))
                self.assertIsNone(d["bid"])

    def test_nunca_recupera_invalidos_ou_altera_nativas(self):
        for extras in (
            dict(valido=False),
            dict(bid=99.8, ask=100.2),
            dict(bid=99.9),
            dict(divergencia=True),
            dict(somente_referencia=True),
            dict(moeda="BRL"),
            dict(instante="2026-12-28T14:59:59Z"),
            dict(instante="2026-12-28T15:00:16Z"),
        ):
            d = preco(**extras)
            self.assertFalse(o.iex(d, "AAPL", IEX, AGORA))
            self.assertEqual(d, preco(**extras))
            self.assertTrue(o.valida(d, AGORA))

    def test_arquivo_multiativo(self):
        dados = {s: preco(s) for s in ("AAPL", "PETR4.SA", "EURUSD=X", "BTC-USD")}
        self.assertEqual(ler(dados, [oferta(s) for s in dados]), 3)
        self.assertIsNone(dados["BTC-USD"]["bid"])
        d = dados["PETR4.SA"]
        self.assertEqual(d["oferta6"]["via"], "arquivo")
        self.assertTrue(o.valida(d, AGORA))
        self.assertFalse(o.valida(d, AGORA + timedelta(seconds=16)))
        self.assertFalse(o.valida(dict(d, moeda="USD"), AGORA))
        self.assertFalse(o.valida(dict(d, bid=99.98), AGORA))

    def test_arquivo_corrompido_ou_ambiguo(self):
        for linhas in (
            b"malformado",
            b" " * 524289,
            [oferta(), oferta()],
            {},
            [dict(oferta(), moeda="BRL")],
            [dict(oferta(), fonte="Alpaca IEX")],
            [dict(oferta(), fonte="")],
            [dict(oferta(), fonte="https://privado")],
            [dict(oferta(), instante="2026-12-28T12:00:13-03:00")],
        ):
            d = preco()
            self.assertEqual(ler({"AAPL": d}, linhas), 0)
            self.assertEqual(d, preco())


if __name__ == "__main__":
    unittest.main()
