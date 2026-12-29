"""Fixtures locais. Nenhuma rede, credencial real ou processo filho."""

import json
import os
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cotacoes as c
import fluxo4 as f
import motor
import radar

FIM = 1_800_000_000
T = FIM + 8
H = datetime.fromtimestamp(T, UTC)
S = "BTC-USD"


def tick(nome="Coinbase", s=S, t=T - 1, p=100, **extras):
    return dict(
        {"name": nome, "s": s, "t": c._iso(t), "p": p, "at": T * 1000, "b": 99, "a": 101, "n": 1},
        **extras,
    )


def linha(s=S, ts=T - 4):
    row = c._inicial(s)
    fim = ts // 300 * 300
    row.update(
        instante=c._iso(ts),
        fim_5m=c._iso(fim),
        preco=95,
        inicio_sessao=c._iso(fim - 7200),
        sessao="continua" if s.endswith("-USD") else "regular",
        serie_5m=[[90, 100, 89, 95, 80]] * 10,
        parcial_5m=[95, 96, 94, 95],
    )
    return row


class Fluxo(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {"MESA_TWELVE": "0", "MESA_ALPACA": "0", "MESA_FLUXO": "1"})
        )
        self.enterContext(patch.object(f, "time", return_value=T))
        self.enterContext(patch.object(c, "time", return_value=T))
        self.enterContext(patch.object(f.shutil, "which", return_value=None))
        self.ler = self.enterContext(
            patch.object(c, "_ler", side_effect=AssertionError("Rede inesperada"))
        )
        self.fluxo = self.enterContext(f.Rodada([S]))

    def test_alteracoes_cadastrais(self):
        self.assertTrue({"EMBJ3.SA", "MRSH"} <= set(c.AMPLIADO))
        self.assertTrue({"EMBR3.SA", "MMC"}.isdisjoint(c.AMPLIADO))
        self.assertEqual(len(c.AMPLIADO), len(set(c.AMPLIADO)))

    def test_controle_de_tempo_e_aplicacao_atomica(self):
        d = linha()
        self.fluxo._registrar(tick())
        self.fluxo._registrar(tick(t=T + 1, p=102))
        self.assertTrue(f.aplicar_fluxo(d, T))
        self.assertEqual((d["preco"], d["bid"], d["ask"], d["via"]), (100, 99, 101, "WebSocket"))
        self.assertEqual(d["instante"], c._iso(T - 1))
        self.assertEqual(d["recebido_em"], c._iso(T))
        self.assertEqual(d["parcial_5m_em"], c._iso(T - 4))
        self.assertTrue(motor.cruzamento({"stop": 94.5, "alvo": 110}, d, H))
        self.assertFalse(f.aplicar_fluxo(d, T))
        self.assertTrue(f.aplicar_fluxo(d, T + 2))
        self.assertEqual(d["preco"], 102)
        self.assertFalse(f.aplicar_fluxo(linha(), T + 19))

    def test_rejeita_relogio_extremo_regressao_e_par_errado(self):
        for dado in (
            tick(s="SOL-USD"),
            tick(t=T + 4),
            tick(t=T - 16),
            tick(n=-3),
            tick(b=105),
            tick(t=T, at=(T + 8) * 1000),
        ):
            self.fluxo._registrar(dado)
        self.assertEqual(self.fluxo.resumo()["mensagens"]["Coinbase"], 0)
        self.fluxo._registrar(tick(t=T - 1))
        self.fluxo._registrar(tick(t=T - 2, p=3))
        self.assertEqual(self.fluxo.ultimo("Coinbase", S, T)["preco"], 100)

    def test_par_e_fonte_isolados(self):
        self.fluxo._registrar(tick(nome="Kraken", p=112))
        self.assertFalse(f.aplicar_fluxo(linha(), T))
        self.fluxo._registrar(tick())
        with f.Rodada([S]) as outra:
            self.assertFalse(f.aplicar_fluxo(linha(), T))
        self.assertIsNone(outra.ultimo("Coinbase", S, T))
        self.assertTrue(f.aplicar_fluxo(linha(), T))
        with self.assertRaises(RuntimeError), outra:
            pass

    def test_virada_nao_transplanta_preco_para_vela_antiga(self):
        d = linha(ts=FIM - 1)
        self.fluxo._registrar(tick())
        self.assertFalse(f.aplicar_fluxo(d, T))
        self.assertEqual(d["preco"], 95)

    def test_kraken_e_comparador_e_preserva_parecer_bloqueado(self):
        d = {S: linha()}
        self.fluxo._registrar(tick())
        self.fluxo._registrar(tick(nome="Kraken", p=101))
        f.atualizar_finalistas(d, [S], H)
        self.assertEqual((d[S]["preco"], d[S]["comparacao"]["diferenca_pct"]), (100, 1))
        self.assertEqual(self.fluxo.resumo()["comparacoes"], 1)
        d[S] = dict(linha(), valido=False)
        f.atualizar_finalistas(d, [S], H)
        self.assertEqual(d[S]["preco"], 95)
        self.assertNotIn("comparacao", d[S])

    def test_thread_da_coleta_usa_canal_e_velas_rest(self):
        self.fluxo._registrar(tick())
        candles = [[FIM - i * 300, 90, 102, 95, 99, 500] for i in range(1, 9)]
        self.ler.side_effect = [candles]
        d = c.coletar([S])[S]
        self.assertFalse(d["erro"])
        self.assertEqual(d["via"], "WebSocket")
        self.assertEqual(d["barras"], 8)
        self.assertEqual(d["preco"], 100)
        self.ler.assert_called_once_with(d["url_candles"])
        self.assertIn("ticker-channel", d["url"])

    def test_sem_node_usa_rest_sem_tentar_chaves(self):
        self.ler.side_effect = [{"price": "101", "time": c._iso(T - 2), "bid": "99", "ask": "102"}, []]
        d = c.coletar([S])[S]
        self.assertEqual((d["via"], d["preco"], d["instante"]), ("REST", 101, c._iso(T - 2)))
        self.assertIn("Node indisponível", self.fluxo.resumo()["estado"])

    def test_releitura_unica_na_virada(self):
        dados = {
            S: linha(ts=FIM - 1),
            "SOL-USD": linha("SOL-USD"),
            "AAPL": dict(linha("AAPL", FIM - 2), sessao="fora"),
        }
        with patch.object(c, "coletar", return_value={S: linha()}) as rec:
            novo = f.reler(dados, H)
            rec.assert_called_once_with([S])
            self.assertEqual(novo[S]["releitura"]["fim_5m"], c._iso(FIM - 300))
            self.assertEqual(novo[S]["fim_5m"], c._iso(FIM))
            self.assertIs(f.reler(dados, H), dados)
            self.assertEqual(rec.call_count, 1)

    def test_nao_regride_e_nao_rele_cotacao_delayed(self):
        dados = {S: linha(ts=FIM - 1), "GC=F": linha("GC=F", T - 620)}
        with patch.object(c, "coletar", return_value={S: linha(ts=FIM - 5)}) as rec:
            novo = f.reler(dados, H)
            rec.assert_called_once_with([S])
        self.assertIn("retrocedeu", novo[S]["erro"])

    def test_virada_apos_estudos_reconstroi_indicadores(self):
        dados = {S: dict(linha(ts=FIM - 1), historico_5m=[1], sentimento_extra={"ok": True}, valido=True)}
        with (
            patch.object(c, "coletar", return_value={S: linha()}),
            patch.object(radar, "enriquecer", return_value={S: {"historico_5m": [2]}}),
        ):
            f.atualizar_finalistas(dados, [S], H)
        self.assertEqual(dados[S]["historico_5m"], [2])
        self.assertEqual(dados[S]["sentimento_extra"], {"ok": True})
        self.assertNotIn("valido", dados[S])

    def test_alpaca_opcional_iex_nao_substitui_preco(self):
        dados = {"AAPL": linha("AAPL")}
        env = {"MESA_ALPACA": "1", "APCA_API_KEY_ID": "foo", "APCA_API_SECRET_KEY": "privado"}
        with (
            patch.dict(os.environ, env),
            patch.object(
                f,
                "_leitura",
                return_value={"AAPL": {"latestTrade": {"p": 100, "t": c._iso(T - 2), "x": "V"}}},
            ) as get,
        ):
            f.atualizar_finalistas(dados, ["AAPL"], H)
            url = get.call_args.args[0]
        self.assertIn("feed=iex", url)
        self.assertNotIn("privado", url)
        self.assertNotIn("privado", json.dumps(dados))
        self.assertEqual(dados["AAPL"]["preco"], 95)
        self.assertEqual(dados["AAPL"]["comparacao"]["preco"], 100)

    def test_twelve_fecha_apenas_barra_passada_e_limita_consultas(self):
        s = "EURUSD=X"
        dados = {s: linha(s)}
        result = {
            "meta": {"symbol": "EUR/USD", "interval": "1min"},
            "values": [
                {"datetime": datetime.fromtimestamp(x, UTC).strftime("%Y-%m-%d %H:%M:%S"), "close": y}
                for x, y in ((FIM, 450), (FIM - 60, 150))
            ],
        }
        with (
            patch.dict(os.environ, {"MESA_TWELVE": "1", "TWELVE_DATA_API_KEY": "segredo"}),
            patch.object(f, "_leitura", return_value=result) as get,
        ):
            f.atualizar_finalistas(dados, [s], H)
            f.atualizar_finalistas({s: linha(s)}, [s], H)
            self.assertEqual(get.call_count, 1)
            self.assertNotIn("segredo", get.call_args.args[0])
        self.assertEqual(dados[s]["comparacao"]["preco"], 150)
        self.assertEqual(dados[s]["comparacao"]["instante"], c._iso(FIM))
        self.assertIsNone(dados[s]["comparacao"]["diferenca_pct"])

    def test_erros_da_secundaria_nao_expoem_dados(self):
        s = "EURUSD=X"
        with (
            patch.dict(os.environ, {"MESA_TWELVE": "1", "TWELVE_DATA_API_KEY": "segredo"}),
            patch.object(f, "_leitura", side_effect=OSError("segredo")),
        ):
            f.atualizar_finalistas({s: linha(s)}, [s], H)
        self.assertNotIn("segredo", json.dumps(self.fluxo.resumo()))


if __name__ == "__main__":
    unittest.main()
