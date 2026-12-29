"""Valida o diagnóstico demo sem carregar a biblioteca ou abrir o terminal."""

import io
import json
import os
import sys
from datetime import UTC, datetime
from itertools import pairwise
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import demo7 as demo

PC = datetime(2026, 12, 28, 17, 45, 30, tzinfo=UTC).timestamp()


class Simulador:
    COPY_TICKS_ALL = -1
    COPY_TICKS_INFO = 1
    SYMBOL_CHART_MODE_BID = 0
    SYMBOL_CHART_MODE_LAST = 1
    TICK_FLAG_BID = 2
    TICK_FLAG_ASK = 4
    TICK_FLAG_LAST = 8
    TICK_FLAG_VOLUME = 16
    TICK_FLAG_BUY = 32
    TICK_FLAG_SELL = 64
    grafico = 0
    ACCOUNT_TRADE_MODE_DEMO = 0
    SYMBOL_CALC_MODE_EXCH_STOCKS = 32
    TIMEFRAME_M1 = 1
    TIMEFRAME_M5 = 5

    def __init__(self):
        self.conta = NS(trade_mode=0, login=123456789, server="SERVIDOR-PRIVADO")
        self.terminal = NS(connected=True)
        self.visiveis = {"EURUSD", "PETR4"}
        self.atraso = 7200
        self.leituras = []
        self.historico = []
        self.alterar = False
        self.encerrado = False
        self.muda_tick = True
        self.brl = "BRL"
        self.invalida = None
        self.marcas = []
        self.chamadas = []
        self.desvios = {}
        self.parados = set()

    def terminal_info(self):
        return self.terminal

    def account_info(self):
        return self.conta

    def symbol_info(self, s):
        return NS(
            name=s,
            chart_mode=self.grafico,
            visible=s in self.visiveis,
            select=True,
            custom=False,
            currency_base=s[:3],
            currency_profit=self.brl if s in demo._BR else s[3:],
            trade_calc_mode=32 if s in demo._BR else 0,
            digits=5,
            point=0.00001,
        )

    def symbol_info_tick(self, s):
        t = (
            PC
            + self.desvios.get(s, self.atraso)
            - (1 if self.muda_tick and s not in self.leituras and s not in self.parados else 0)
        )
        self.leituras.append(s)
        return NS(bid=1.001, ask=1.00112, time=int(t), time_msc=int(1000 * t))

    def copy_rates_from_pos(self, s, tf, pos, n):
        self.historico.append((s, tf, pos, n))
        passo = tf * 60
        atual = int((PC + self.atraso) // passo) * passo
        if self.alterar:
            self.conta.login += 1
        taxas = [
            {
                "time": atual - passo * k,
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.02,
                "tick_volume": 40,
            }
            for k in range(n, 0, -1)
        ]
        if self.invalida:
            taxas[-1].update(self.invalida)
        return taxas

    def initialize(self, caminho, timeout):
        return True

    def copy_ticks_range(self, s, a, b, flags):
        self.chamadas.append((s, a, b, flags))
        dados = []
        for t in self.marcas:
            bid, ask, marcas = 1.001, 1.00112, 6
            if PC - 90 <= t < PC - 50:
                bid = {PC - 90: 1.0, PC - 89: 1.1, PC - 88: 0.9, PC - 51: 1.02}.get(t, 1.01)
                ask = bid + 0.001
            if t == PC - 88.5:
                bid, ask, marcas = 1.1, 1.12, 4
            dados.append(
                {
                    "time": int(t + self.atraso),
                    "time_msc": round(1000 * (t + self.atraso)),
                    "bid": bid,
                    "ask": ask,
                    "flags": marcas,
                }
            )
        return dados

    def shutdown(self):
        self.encerrado = True


class Demo(TestCase):
    def setUp(self):
        self.api = Simulador()
        self.enterContext(patch.dict(os.environ, {"MESA_DEMO_CHAVE": "aa" * 32}))
        self.pausa = self.enterContext(patch.object(demo, "sleep"))
        self.pc = self.enterContext(patch.object(demo, "time", return_value=PC))
        self.mono = self.enterContext(patch.object(demo, "monotonic", return_value=500.0))
        self.enterContext(patch.object(demo.mt5xp, "_biblioteca", return_value=self.api))
        self.enterContext(patch.object(demo.mt5xp, "_terminal", return_value="terminal64.exe"))

    def ler(self):
        dados = demo.consultar(self.api)
        texto = json.dumps(dados, allow_nan=False)
        self.assertNotIn("123456789", texto)
        self.assertNotIn("PRIVADO", texto)
        self.assertSetEqual(
            set(dados),
            {
                "ok",
                "mensagem",
                "consulta_utc",
                "b3",
                "instrumentos",
                "ausentes",
                "relogio",
                "conta_id",
                "motivos_ausentes",
            },
        )
        return dados

    def test_consulta(self):
        dados = self.ler()
        self.assertTrue(dados["ok"])
        self.assertTrue(dados["b3"])
        self.assertIn("BOVA11", dados["ausentes"])
        self.assertSetEqual(set(self.api.leituras), self.api.visiveis)
        self.assertEqual(len(self.api.leituras), 4)
        self.assertEqual(len(self.api.historico), 4)
        self.assertTrue(all(x[2:] == (1, 24) for x in self.api.historico))
        self.pausa.assert_called_once_with(1.2)
        for x in dados["instrumentos"]:
            self.assertEqual(x["spread_pontos"], 12)
            self.assertEqual(x["tick_s"], PC + 7200)
            self.assertEqual(x["desvio_s"], 7200)
            self.assertFalse(x["relogio_ok"])
            self.assertTrue(x["mudanca"])
            for k in (1, 5):
                velas = x[f"velas{k}"]
                self.assertEqual(len(velas), 24)
                self.assertEqual(len(velas[0]), 6)
                self.assertLessEqual(velas[-1][0] + k * 60, x["tick_s"])

    def test_recusa_real_e_concurso(self):
        for modo in (1, 2):
            self.api.conta.trade_mode = modo
            self.assertFalse(self.ler()["ok"])
        self.assertFalse(self.api.leituras)
        self.assertFalse(self.api.historico)

    def test_sem_conexao(self):
        self.api.terminal.connected = False
        self.assertFalse(self.ler()["ok"])
        self.assertFalse(self.api.leituras)

    def test_troca_no_final_descarta_tudo(self):
        self.api.alterar = True
        self.assertFalse(self.ler()["instrumentos"])
        self.assertTrue(self.api.historico)

    def test_fica_real_durante_pausa(self):
        self.pausa.side_effect = lambda _: setattr(self.api.conta, "trade_mode", 2)
        self.assertFalse(self.ler()["instrumentos"])
        self.assertFalse(self.api.historico)

    def test_apenas_forex(self):
        self.api.brl = "USD"
        self.api.atraso = -2
        self.api.muda_tick = False
        d = self.ler()
        self.assertFalse(d["b3"])
        self.assertEqual(len(d["instrumentos"]), 1)
        f = d["instrumentos"][0]
        self.assertEqual(f["classe"], "forex")
        self.assertFalse(f["mudanca"])
        self.assertTrue(f["relogio_ok"])

    def test_sem_ativos(self):
        self.api.visiveis.clear()
        self.assertFalse(self.ler()["ok"])
        self.assertFalse(self.api.leituras)
        self.pausa.assert_not_called()

    def test_ohlcv_invalido(self):
        for campo, valor in (
            ("high", 0.2),
            ("low", float("nan")),
            ("tick_volume", 0),
            ("time", PC + 7200 - 30),
        ):
            self.api.invalida = {campo: valor}
            self.assertFalse(self.ler()["ok"])

    def test_encerramento(self):
        self.assertTrue(demo.consultar()["ok"])
        self.assertTrue(self.api.encerrado)

    def test_excecao_sem_dados_da_conta(self):
        with patch.object(self.api, "account_info", side_effect=ValueError("PRIVADO")):
            self.assertFalse(self.ler()["ok"])

    def test_normaliza_sem_mudar_brutos(self):
        for delta in (0, 1800, 7200, -12600):
            self.api.atraso = delta
            self.api.leituras.clear()
            d = self.ler()
            self.assertEqual(d["relogio"]["estado"], "confirmado")
            self.assertEqual(d["relogio"]["confirmacoes"], 2)
            self.assertEqual(d["relogio"]["offset_s"], delta)
            for x in d["instrumentos"]:
                self.assertTrue(x["apto"])
                self.assertEqual(x["tick_utc_s"], PC)
                self.assertEqual(x["tick_s"], PC + delta)
                self.assertEqual(x["velas1"][-1][0] - delta, x["m1_utc"][-1][0])
                self.assertEqual(x["velas5"][0][0] - delta, x["m5_utc"][0][0])
                self.assertFalse(x["completo"])

    def test_sem_avanco_nao_inventa_relogio(self):
        self.api.muda_tick = False
        dados = self.ler()
        self.assertEqual(dados["relogio"]["estado"], "inconclusivo")
        self.assertTrue(dados["ok"])
        self.assertTrue(
            all(not i["apto"] and i["tick_utc_s"] is None for i in dados["instrumentos"])
        )
        self.assertLessEqual(sum(c.args[0] for c in self.pausa.call_args_list), 5)

    def test_um_so_tambem_bloqueia(self):
        self.api.parados = {"EURUSD"}
        dados = self.ler()
        self.assertEqual(dados["relogio"]["confirmacoes"], 1)
        self.assertIsNone(dados["relogio"]["offset_s"])
        self.assertFalse(any(i["apto"] for i in dados["instrumentos"]))

    def test_unico_sem_movimento(self):
        self.api.visiveis.add("GBPUSD")
        self.api.parados = {"GBPUSD"}
        dados = self.ler()
        self.assertEqual([i["apto"] for i in dados["instrumentos"]], [True, True, False])

    def test_misto_futuro_atraso(self):
        for delta in (3600, 7201, 7205, 7170, 7200 * 8):
            with self.subTest(delta=delta):
                self.api.desvios["EURUSD"] = delta
                self.api.leituras.clear()
                dados = self.ler()
                self.assertEqual(dados["relogio"]["estado"], "divergente")
                self.assertIsNone(dados["relogio"]["offset_s"])
                self.assertFalse(any(i["apto"] for i in dados["instrumentos"]))

    def test_futuro_espera_janela(self):
        self.api.atraso = 7200.5
        self.api.visiveis = {"EURUSD", "GBPUSD"}

        def avancar(s):
            if s < 1:
                self.pc.return_value += s
                self.mono.return_value += s

        self.pausa.side_effect = avancar
        dados = self.ler()
        self.assertEqual(dados["relogio"]["estado"], "confirmado")
        self.assertTrue(all(i["tick_utc_s"] == PC + 0.5 for i in dados["instrumentos"]))
        self.assertTrue(all(i["tick_utc_s"] <= self.pc.return_value for i in dados["instrumentos"]))

    def test_tempo_pc_inconsistente(self):
        self.pausa.side_effect = lambda _: setattr(self.pc, "return_value", PC + 2)
        self.assertEqual(self.ler()["relogio"]["estado"], "divergente")

    def test_pseudonimo(self):
        a = self.ler()["conta_id"]
        self.assertRegex(a, "^[a-f0-9]{32}$")
        self.assertEqual(self.ler()["conta_id"], a)
        self.api.conta.login += 1
        self.assertNotEqual(self.ler()["conta_id"], a)
        with patch.dict(os.environ, {"MESA_DEMO_CHAVE": "bb" * 32}):
            self.assertNotEqual(self.ler()["conta_id"], a)
        with patch.dict(os.environ, {"MESA_DEMO_CHAVE": ""}):
            self.api.leituras.clear()
            dados = demo.consultar(self.api, desde={"EURUSD": PC - 5})
            self.assertIsNone(dados["conta_id"])
            self.assertTrue(dados["ok"])
            self.assertFalse(self.api.chamadas)

    def serie(self, marcas, desde):
        self.api.marcas = marcas
        self.api.leituras.clear()
        dados = demo.consultar(self.api, desde={"EURUSD": desde})
        return next(x for x in dados["instrumentos"] if x["simbolo"] == "EURUSD")

    def test_ticks_completos(self):
        marca = PC - 2.123
        x = self.serie([marca, PC - 1, PC], marca)
        self.assertTrue(x["completo"])
        self.assertEqual(x["desde_s"], marca)
        self.assertEqual(x["ancora"], [marca, 1.001, 1.00112])
        self.assertEqual(x["ticks"], [[PC - 1, 1.001, 1.00112], [PC, 1.001, 1.00112]])
        s, a, b, flags = self.api.chamadas[0]
        self.assertEqual((s, flags), ("EURUSD", -1))
        self.assertEqual(a.tzinfo, UTC)
        self.assertLessEqual(a.timestamp(), marca + 7200)
        self.assertGreater(b.timestamp(), PC + 7200)

    def test_faltas_no_historico(self):
        for marcas in (
            [PC - 1, PC],
            [PC - 5, PC - 1],
            [PC - 5, PC - 5, PC],
            [PC - 5, PC - 2, PC - 4, PC],
        ):
            with self.subTest(marcas=marcas):
                d = self.serie(marcas, PC - 5)
                self.assertFalse(d["completo"])
                self.assertFalse(d["ticks"])
                self.assertTrue(d["motivo_ticks"])

    def test_checagem_minuto_interno(self):
        inicio = PC - 100
        marcas = [inicio, PC - 95] + [PC - 90 + i for i in range(40)] + [PC - 25, PC]
        self.assertTrue(self.serie(marcas, inicio)["completo"])
        marcas.pop(10)
        self.assertFalse(self.serie(marcas, inicio)["completo"])
        self.assertFalse(self.serie([inicio, PC], inicio)["completo"])

    def test_janela_inválida(self):
        for marca in (None, False, PC - 2101, PC, PC + 1, PC - 1.1234, float("nan"), "invalido"):
            self.assertFalse(self.serie([], marca)["completo"])
        self.assertFalse(self.api.chamadas)

    def test_ticks_bloqueados_sem_confirmacao(self):
        self.api.muda_tick = False
        self.assertFalse(self.serie([PC - 2, PC], PC - 2)["completo"])
        self.assertFalse(self.api.chamadas)

    def test_cli(self):
        with patch.object(sys, "argv", ["demo7.py"]), patch.object(sys, "stdin", None):
            self.assertEqual(demo._entrada(), {})
        with patch.object(sys, "argv", ["demo7.py", "--carteira"]):
            with patch.object(sys, "stdin", io.StringIO('{"EURUSD":12}')):
                self.assertEqual(demo._entrada(), {"EURUSD": 12})
            with patch.object(sys, "stdin", io.StringIO("X" * 4200)):
                self.assertFalse(demo._entrada())

    def test_somente_ask_fica_no_percurso(self):
        marcas = [PC - 100, PC - 95] + [PC - 90 + i for i in range(40)] + [PC - 25, PC]
        marcas.insert(4, PC - 88.5)
        d = self.serie(marcas, PC - 100)
        self.assertTrue(d["completo"], d["motivo_ticks"])
        self.assertIn([PC - 88.5, 1.1, 1.12], d["ticks"])
        self.assertEqual(d["diagnostico_ticks"]["ticks_grafico"], 40)
        self.assertEqual(d["diagnostico_ticks"]["ticks_percurso"], 44)
        self.assertEqual(d["diagnostico_ticks"]["preco_grafico"], "bid")
        # Igualar o número bruto da vela removendo um Bid não é aceitável.
        marcas.pop(7)
        self.assertFalse(self.serie(marcas, PC - 100)["completo"])

    def test_detecta_divergencia_de_ohlc_com_volume_correto(self):
        marcas = [PC - 100, PC - 95] + [PC - 90 + i for i in range(40)] + [PC - 25, PC]
        self.api.invalida = {"high": 1.4}
        d = self.serie(marcas, PC - 100)
        self.assertFalse(d["completo"])
        self.assertIn("OHLC", d["motivo_ticks"])
        self.assertFalse(d["ticks"])

    def test_mesma_sequencia_no_canal_de_ofertas(self):
        original = self.api.copy_ticks_range

        def incompleto(s, a, b, flags):
            ticks = original(s, a, b, flags)
            return ticks[:1] + ticks[2:] if flags == self.api.COPY_TICKS_INFO else ticks

        with patch.object(self.api, "copy_ticks_range", side_effect=incompleto):
            x = self.serie([PC - 20, PC - 8, PC], PC - 20)
        self.assertFalse(x["completo"])
        self.assertIn("INFO", x["motivo_ticks"])

    def test_grafico_de_ultimo_negocio(self):
        self.api.grafico = 1
        original = self.api.copy_ticks_range

        def negocios(s, a, b, flags):
            ticks = original(s, a, b, flags)
            for r in ticks:
                r.update(flags=14, last=r["bid"])
            return ticks

        with patch.object(self.api, "copy_ticks_range", side_effect=negocios):
            marcas = [PC - 100, PC - 95] + [PC - 90 + i for i in range(40)] + [PC - 25, PC]
            d = self.serie(marcas, PC - 100)
        self.assertTrue(d["completo"], d["motivo_ticks"])
        self.assertEqual(d["diagnostico_ticks"]["preco_grafico"], "last")
        self.api.grafico = 99
        self.assertFalse(self.serie(marcas, PC - 100)["completo"])

    def test_terceiro_avanco_depois_do_quorum(self):
        self.api.visiveis.add("GBPUSD")
        original = self.api.symbol_info_tick

        def tardio(s):
            r = original(s)
            if s == "GBPUSD" and self.api.leituras.count(s) == 2:
                r.time -= 1
                r.time_msc -= 1000
            return r

        with patch.object(self.api, "symbol_info_tick", side_effect=tardio):
            dados = self.ler()
        self.assertEqual(dados["relogio"]["confirmacoes"], 3)
        self.assertTrue(all(x["apto"] for x in dados["instrumentos"]))
        self.assertEqual(self.pausa.call_count, 2)
        self.assertIn("oculto", dados["motivos_ausentes"]["VALE3"])

    def test_contexto_fechado_sem_antecipacao(self):
        def historico(s, tf, inicio, fim):
            self.assertLess(fim.timestamp(), PC + self.api.atraso)
            t0 = int((PC + self.api.atraso) // 60) * 60 - 300
            return [
                {"time": t0 - j * 86400 + i * 60, "tick_volume": 20}
                for j in range(1, 15)
                for i in range(5)
            ]

        with (
            patch.object(self.api, "TIMEFRAME_M15", 15, create=True),
            patch.object(self.api, "TIMEFRAME_H1", 60, create=True),
            patch.object(self.api, "copy_rates_range", side_effect=historico, create=True),
        ):
            dados = self.ler()
        for x in dados["instrumentos"]:
            for chave, passo in [("m15_utc", 900), ("h1_utc", 3600)]:
                self.assertEqual(len(x[chave]), 24)
                self.assertLessEqual(x[chave][-1][0] + passo, x["tick_utc_s"])
            self.assertEqual(x["atividade_horaria"]["amostras"], 10)
            self.assertEqual(x["atividade_horaria"]["relativo"], 2)

    def test_ask_alterado_em_apenas_um_canal(self):
        original = self.api.copy_ticks_range

        def corrompido(s, a, b, flags):
            ticks = original(s, a, b, flags)
            if flags == self.api.COPY_TICKS_INFO:
                ticks[1]["ask"] += 0.00001
            return ticks

        with patch.object(self.api, "copy_ticks_range", side_effect=corrompido):
            x = self.serie([PC - 20, PC - 8, PC], PC - 20)
        self.assertFalse(x["completo"])
        self.assertIn("INFO", x["motivo_ticks"])
        self.assertFalse(x["ticks"])

    def test_alteracao_de_ask_sem_flag(self):
        original = self.api.copy_ticks_range

        def corrompido(s, a, b, flags):
            ticks = original(s, a, b, flags)
            ticks[1].update(ask=1.002, flags=self.api.TICK_FLAG_BID)
            return ticks

        with patch.object(self.api, "copy_ticks_range", side_effect=corrompido):
            x = self.serie([PC - 20, PC - 8, PC], PC - 20)
        self.assertFalse(x["completo"])
        self.assertIn("marcação", x["motivo_ticks"])

    def test_ausencia_de_contexto_nao_fabrica_confirmacao(self):
        with patch.object(self.api, "copy_rates_range", return_value=None, create=True):
            d = self.ler()
        self.assertTrue(d["ok"])
        for x in d["instrumentos"]:
            self.assertTrue(x["apto"])
            self.assertIsNone(x["atividade_horaria"])
            self.assertEqual(x["m15_utc"], [])
            self.assertEqual(x["h1_utc"], [])

    def test_ordem_da_carteira_tem_prioridade_no_limite(self):
        self.api.marcas = [PC - 8, PC - 2, PC]
        with patch.object(demo.relogio, "MAX_TOTAL", 3):
            r = demo.consultar(self.api, desde={"EURUSD": PC - 8, "PETR4": PC - 8})
        d = {x["simbolo"]: x for x in r["instrumentos"]}
        self.assertTrue(d["EURUSD"]["completo"])
        self.assertFalse(d["PETR4"]["completo"])
        self.assertEqual(self.api.chamadas[0][0], "EURUSD")

    def test_ultimo_pendente_no_limite_nao_confirma_futuro(self):
        self.api.visiveis.add("USDJPY")

        def avancar(segundos):
            self.pc.return_value += segundos
            self.mono.return_value += segundos

        self.pausa.side_effect = avancar
        original = self.api.symbol_info_tick

        def limitado(s):
            t = original(s)
            if s == "USDJPY":
                ts = PC + 7200 + (5.2 if self.pc.return_value > PC + 4.0 else 0)
                t.time = int(ts)
                t.time_msc = round(ts * 1000)
            return t

        with patch.object(self.api, "symbol_info_tick", side_effect=limitado):
            d = self.ler()
        self.assertEqual(d["relogio"]["confirmacoes"], 2)
        self.assertEqual([x["apto"] for x in d["instrumentos"]], [True, True, False])
        self.assertTrue(d["instrumentos"][-1]["tick_utc_s"] > self.pc.return_value)

    def test_base_m5_apenas_carteira(self):
        simples = self.ler()
        self.assertFalse(any("base_m5_utc" in x for x in simples["instrumentos"]))
        self.assertFalse(any(h[-1] == 1800 for h in self.api.historico))
        self.api.leituras.clear()
        extensa = demo.consultar(self.api, carteira=True)
        for d in extensa["instrumentos"]:
            serie = d["base_m5_utc"]
            self.assertEqual(len(serie), 1800)
            self.assertEqual(d["referencia_m5"], "bid")
            self.assertEqual(serie[-24:], d["m5_utc"])
            self.assertTrue(all(t % 300 == 0 and t + 300 <= d["tick_utc_s"] for t, *_ in serie))
            self.assertTrue(all(b[0] - a[0] == 300 for a, b in pairwise(serie)))

    def test_base_m5_conflitos_e_futuro_nao_alteram_curta(self):
        original = self.api.copy_rates_from_pos
        for alteracao in ("preco", "futuro", "lacuna", "menor"):

            def longo(s, tf, p, n, alteracao=alteracao):
                dados = original(s, tf, p, n)
                if n == 1800:
                    if alteracao == "preco":
                        dados[-3]["high"] += 1
                    elif alteracao == "futuro":
                        dados[-1]["time"] += 300
                    elif alteracao == "lacuna":
                        dados.pop(30)
                    elif alteracao == "menor":
                        dados = dados[-100:]
                return dados

            self.api.leituras.clear()
            with (
                self.subTest(modo=alteracao),
                patch.object(self.api, "copy_rates_from_pos", side_effect=longo),
            ):
                x = demo.consultar(self.api, carteira=True)["instrumentos"][0]
                self.assertTrue(x["apto"])
                self.assertEqual(len(x["m5_utc"]), 24)
                self.assertEqual(
                    len(x["base_m5_utc"]), {"menor": 100, "lacuna": 1799}.get(alteracao, 0)
                )

    def test_avancos_de_1301_ms_aguardam_o_pc_sem_inventar_frescor(self):
        # No primeiro lote só houve avanços acima de 1,25 s. A versão
        # anterior abortava com zero confirmações mesmo sobrando tempo.
        self.api.visiveis = {"EURUSD", "USDJPY", "USDCHF", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD"}
        self.api.desvios = {s: 7202.501 for s in self.api.visiveis}

        def avancar(segundos):
            self.pc.return_value += segundos
            self.mono.return_value += segundos

        self.pausa.side_effect = avancar
        r = self.ler()
        self.assertEqual(r["relogio"]["estado"], "confirmado")
        self.assertEqual(r["relogio"]["offset_s"], 7200)
        self.assertEqual(r["relogio"]["confirmacoes"], 7)
        self.assertLessEqual(sum(c.args[0] for c in self.pausa.call_args_list), 5)
        for x in r["instrumentos"]:
            self.assertTrue(x["apto"])
            self.assertEqual(x["tick_utc_s"], PC + 2.501)
            self.assertLessEqual(x["tick_utc_s"], self.pc.return_value)
            info = r["relogio"]["diagnostico"][x["simbolo"]]
            self.assertEqual(info["residuo_ms"], 1301)
            self.assertLessEqual(info["residuo_final_ms"], 0)
            self.assertEqual(info["resultado"], "confirmado")

    def test_fusos_em_conflito_apos_esperar_seguem_bloqueados(self):
        self.api.desvios = {"PETR4": 7202.501, "EURUSD": 3602.501}

        def avancar(segundos):
            self.pc.return_value += segundos
            self.mono.return_value += segundos

        self.pausa.side_effect = avancar
        r = self.ler()
        self.assertEqual(r["relogio"]["estado"], "divergente")
        self.assertIsNone(r["relogio"]["offset_s"])
        self.assertFalse(any(x["apto"] for x in r["instrumentos"]))
