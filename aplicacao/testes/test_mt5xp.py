"""Terminal inteiramente simulado. Nunca toca na conta ou rede do usuário."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, UTC, timedelta
from io import StringIO
import os
import sqlite3
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import cotacoes
import diagnostico7
import mt5xp as x
import motor
import radar
from armazenamento import fluxo


D = datetime(2026, 12, 28, 17, 16, 30, tzinfo=UTC)
T = D.timestamp()
S = "PETR4.SA"


def tick(segundo, flag, bid=35, ask=35.02, preco=35.01, qtd=100):
    return dict(
        time_msc=int((T + segundo) * 1000),
        flags=flag,
        bid=bid,
        ask=ask,
        last=preco,
        volume_real=qtd,
        volume=qtd,
    )


class Fake:
    ACCOUNT_TRADE_MODE_REAL = 2
    SYMBOL_CALC_MODE_EXCH_STOCKS = 32
    SYMBOL_TRADE_MODE_FULL = 4
    TICK_FLAG_BID = 2
    TICK_FLAG_ASK = 4
    TICK_FLAG_LAST = 8
    TICK_FLAG_VOLUME = 16
    TICK_FLAG_BUY = 32
    TICK_FLAG_SELL = 64
    TIMEFRAME_M1 = 1
    TIMEFRAME_M5 = 5
    COPY_TICKS_ALL = -1
    BOOK_TYPE_BUY = 2
    BOOK_TYPE_SELL = 1

    def __init__(self):
        self.conta = NS(
            server="XPInvestimentos-PRD",
            company="XP Investimentos CCTVM SA",
            trade_mode=2,
            currency="BRL",
            login=99887766,
        )
        self.terminal = NS(connected=True)
        self.papeis = dict(
            custom=False,
            currency_profit="BRL",
            trade_calc_mode=32,
            trade_mode=4,
            select=True,
            visible=True,
            exchange="B3",
            session_deals=50,
        )
        self.ticks = [tick(-5, 2), tick(-4, 4), tick(-3, 8), tick(-3, 32), tick(-1, 2)]
        self.encerrado = False
        self.livros = set()
        self.lacuna = False
        self.volume = 400
        self.troca = False

    def terminal_info(self):
        return self.terminal

    def account_info(self):
        return self.conta

    def symbol_info(self, s):
        return NS(name=s, **self.papeis)

    def copy_ticks_range(self, s, de, ate, f):
        assert de.tzinfo == ate.tzinfo == UTC and s in ("PETR4", "BOVA11")
        if self.troca:
            self.conta.login += 1
        return self.ticks

    def copy_rates_range(self, s, tf, de, ate):
        assert de.tzinfo == ate.tzinfo == UTC
        passo = tf * 60
        fim = int(ate.timestamp() // passo) * passo
        return [
            dict(time=t, open=35.01, high=35.06, low=34.96, close=35, real_volume=self.volume * tf)
            for t in range(fim - 30 * passo, fim + 1, passo)
            if not (self.lacuna and t == fim - passo)
        ]

    def market_book_add(self, s):
        self.livros.add(s)
        return True

    def market_book_get(self, s):
        return (NS(type=2, price=35, volume=100), NS(type=1, price=35.02, volume=200))

    def market_book_release(self, s):
        self.livros.remove(s)

    def shutdown(self):
        self.encerrado = True


class Integracao(TestCase):
    def setUp(self):
        self.mt = Fake()
        self.enterContext(patch.dict(os.environ, {"MESA_MT5": "0", "MESA_MT5_BOOK": "0"}))
        self.enterContext(patch.object(cotacoes, "time", return_value=T))

    def rodada(self, ts=T):
        return x.sessao(api=self.mt, relogio=lambda: ts)

    def obter(self, ts=T):
        with self.rodada(ts):
            return x.retrato(S)

    def bloqueio(self, trecho, ts=T):
        d = self.obter(ts)
        self.assertIn(trecho, d["erro"])
        self.assertIsNone(d["preco"])
        self.assertFalse(x.valida(d, D))
        self.assertEqual(x.drenar(), [])

    def test_desligado(self):
        with patch.object(x, "_biblioteca") as lib, x.sessao():
            self.assertFalse(x.ativo())
            self.assertIsNone(x.retrato(S))
            self.assertFalse(x.estado()["habilitado"])
            self.assertEqual(x.drenar(), [])
            lib.assert_not_called()

    def test_diagnostico(self):
        for agora, alvo in ((T, 0), (T - 86400, 2)):
            saida = StringIO()
            with redirect_stdout(saida):
                resultado = diagnostico7.diagnosticar(api=self.mt, relogio=lambda: agora)
            self.assertEqual(resultado, alvo)
            self.assertNotIn("99887766", saida.getvalue())
            self.assertNotIn("35.01", saida.getvalue())
            self.assertEqual(x.drenar(), [])
        self.mt.conta.trade_mode = 0
        with redirect_stdout(StringIO()):
            self.assertEqual(diagnostico7.diagnosticar(api=self.mt, relogio=lambda: T), 1)

    def test_terminal_indisponivel(self):
        with (
            patch.dict(os.environ, {"MESA_MT5": "1"}),
            patch.object(x, "_biblioteca", return_value=self.mt),
            patch.object(x, "_terminal", side_effect=x.Bloqueio("Abra o MT5")),
        ):
            with x.sessao():
                self.assertTrue(x.ativo())
                self.assertIn("Abra o MT5", x.retrato(S)["erro"])
                self.assertIsNone(x.retrato("AAPL"))
                self.assertFalse(x.estado()["conectado"])

    def test_valido(self):
        with self.rodada():
            with ThreadPoolExecutor(3) as p:
                d, etf, outra = p.map(x.retrato, [S, "BOVA11.SA", S])
            self.assertEqual(d["erro"], "")
            self.assertEqual(d["barras"], 21)
            self.assertTrue(d["atr_14"])
            self.assertEqual(d["volume_relativo"], 1)
            self.assertEqual(d["instante"], cotacoes._iso(T - 3))
            self.assertEqual(d["oferta_em"], cotacoes._iso(T - 1))
            self.assertEqual(d["oferta7"]["ask_em"], cotacoes._iso(T - 4))
            self.assertTrue(x.valida(d, D))
            self.assertFalse(x.valida(d, D + timedelta(seconds=12)))
            self.assertTrue(motor.checar({S: d}, D, motor.parametros())[S]["valido"])
            self.assertTrue(etf["somente_referencia"])
            self.assertEqual(etf["erro_referencia"], "")
            self.assertTrue(etf["erro"])
            d["bid"] = 1
            self.assertFalse(x.valida(d, D))
            self.assertEqual(outra["bid"], 35)
            self.assertEqual(x.retrato(S)["bid"], 35)
            self.assertEqual(x.estado()["validos"], 1)
            self.assertTrue(x.estado()["conectado"])
            self.assertNotIn("99887766", repr(x.estado()) + repr(d))
        self.assertTrue(self.mt.encerrado)
        self.assertFalse(x.ativo())
        self.assertFalse(x.estado()["conectado"])

    def test_series_sem_vela_em_formacao(self):
        with self.rodada():
            x.retrato(S)
            dados, sessoes = x.series(S, T - 3)
            for passo in (60, 300):
                self.assertTrue(dados[passo])
                self.assertEqual(dados[passo][-1][0] + passo, int(T // passo) * passo)
                self.assertEqual(dados[passo][-1][-1], 400 * (passo // 60))
            self.assertEqual(len(sessoes), 1)
            a = x.historico(S, 60, T - 190, T)
            self.assertEqual(len(a), 2)
            a[-1][3] = -2
            self.assertGreater(x.historico(S, 60, T - 190, T)[-1][3], 0)

    def test_duplicata_e_ordinal(self):
        with self.rodada() as p:
            x.retrato(S)
            eventos = x.drenar()
            self.assertEqual(len(eventos), 2)
            self.assertNotEqual(eventos[0]["id_evento"], eventos[1]["id_evento"])
            p._arquivar(S, eventos)
            self.assertEqual(x.drenar(), [])
            with self.assertRaises(x.Bloqueio):
                p._arquivar(S, [dict(eventos[0], preco=35.02)])
            self.assertEqual(x.drenar(), [])

    def test_cotacoes_e_radar_sem_rede(self):
        with (
            self.rodada(),
            patch.object(cotacoes, "_yahoo") as yahoo,
            patch.object(radar, "_consulta") as consulta,
            patch.object(radar, "time", return_value=T),
        ):
            d = cotacoes._coletar_um(S)
            self.assertEqual(d["fonte"], x.FONTE)
            self.assertEqual(d["erro"], "")
            r = radar.enriquecer({S: d}, [S])[S]
            self.assertEqual(len(r["historico_5m"]), 30)
            self.assertEqual(len(r["historico_1m"]), 30)
            self.assertEqual(r["fontes_radar"], [x.URL])
            self.assertFalse(r["divergencia"])
            self.assertEqual(cotacoes._coletar_um("BOVA11.SA")["erro_referencia"], "")
            yahoo.assert_not_called()
            consulta.assert_not_called()

    def test_volume_divergente(self):
        original = self.mt.copy_rates_range

        def divergente(s, tf, de, ate):
            dados = original(s, tf, de, ate)
            if tf == 5:
                dados[-2]["real_volume"] += 1
            return dados

        with patch.object(self.mt, "copy_rates_range", side_effect=divergente):
            self.bloqueio("Divergência de preços ou volume")

    def test_livro_sem_permissao(self):
        with (
            patch.dict(os.environ, {"MESA_MT5_BOOK": "1"}),
            patch.object(self.mt, "market_book_get", side_effect=RuntimeError("SEGREDO")),
        ):
            d = self.obter()
            self.assertEqual(d["erro"], "")
            self.assertIsNone(d["oferta7"]["qtd_bid"])
            self.assertIn("Quantidades", d["aviso"])
            self.assertNotIn("SEGREDO", str(d))

    def test_livro_opcional(self):
        with patch.dict(os.environ, {"MESA_MT5_BOOK": "1"}), self.rodada():
            d = x.retrato(S)
            self.assertEqual(d["oferta7"]["qtd_bid"], 100)
            self.assertEqual(d["oferta7"]["qtd_ask"], 200)
            self.assertTrue(self.mt.livros)
        self.assertFalse(self.mt.livros)
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.executescript(fluxo.DDL)
        con.execute("begin immediate")
        self.assertEqual(
            fluxo.gravar_lote(con, x.drenar()), dict(negocios=2, ofertas_l1=1, duplicados=0)
        )
        self.assertEqual(x.drenar(), [])

    def test_conta(self):
        for k, v in (
            ("company", "Outra"),
            ("server", "XP-Demo"),
            ("trade_mode", 0),
            ("currency", "USD"),
        ):
            with self.subTest(k=k), patch.object(self.mt.conta, k, v):
                self.bloqueio("conta real XP")

    def test_conta_alterada(self):
        self.mt.troca = True
        self.bloqueio("Conta alterada")

    def test_desconectado(self):
        self.mt.terminal.connected = False
        self.bloqueio("desconectado")

    def test_simbolo_invalido(self):
        for k, v, erro in (
            ("visible", False, "oculto"),
            ("currency_profit", "USD", "incompatível"),
            ("custom", True, "incompatível"),
            ("trade_calc_mode", 2, "incompatível"),
            ("exchange", "NYSE", "incompatível"),
            ("subscription_delay", True, "atraso"),
            ("trade_mode", 0, "restrita"),
        ):
            with self.subTest(k=k), patch.dict(self.mt.papeis, {k: v}):
                self.bloqueio(erro)

    def test_velas_invalidas(self):
        self.mt.lacuna = True
        self.bloqueio("Última vela")
        self.mt.lacuna = False
        self.mt.volume = 0
        self.bloqueio("Última vela")

    def test_sessao(self):
        self.bloqueio("Fora da janela", T + 4 * 3600)
        self.bloqueio("Fora da janela", T - 86400)

    def test_tick_invalido(self):
        for ticks, erro in (
            ([], "indisponível"),
            ([tick(-16, 8), tick(-1, 6)], "negócio"),
            ([tick(-3, 6), tick(-1, 8, preco=39)], "incompatíveis"),
            ([tick(-18, 4), tick(-1, 2), tick(-1, 8)], "renovada"),
            ([tick(-1, 6), tick(1, 8)], "futuro"),
            ([tick(-1, 6), tick(-2, 8)], "fora de ordem"),
        ):
            with self.subTest(erro=erro):
                self.mt.ticks = ticks
                self.bloqueio(erro)

    def test_contexto_unico(self):
        with self.rodada():
            with self.assertRaises(RuntimeError), self.rodada():
                pass

    def test_excecao_redigida(self):
        with patch.object(self.mt, "account_info", side_effect=RuntimeError("SEGREDO")):
            d = self.obter()
            self.assertTrue(d["erro"])
            self.assertNotIn("SEGREDO", str(d) + str(x.estado()))
