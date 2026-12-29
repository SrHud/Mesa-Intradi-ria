"""POST /rodada em loopback descartável, sem chamar IA, terminal ou histórico do usuário."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from time import monotonic
from unittest.mock import Mock, patch

import atualidade7
import continuacao8
import servidor

COLETA = "20251111T120000000001Z"
SIMULACAO = "20251111T120000000002Z"
PEDIDO = {"modo": "simulacao", "amplo": True, "coleta_id": COLETA}


class AnaliseManual(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"MESA_MT5": "0", "MESA_MT5_IA": "0"}))
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.raiz / "historico").mkdir()
        self.salvar(COLETA, "coleta")
        self.salvar(SIMULACAO, "simulacao")
        validar = continuacao8.validar_coleta
        self.validar = self.enterContext(
            patch.object(
                continuacao8, "validar_coleta", side_effect=lambda i: validar(i, raiz=self.raiz)
            )
        )
        self.publica = self.enterContext(
            patch.object(continuacao8, "executar_publica", return_value=([{"id": SIMULACAO}], {}))
        )

        def pagina(historico, professor, token):
            return json.dumps(
                {"token": token, "registro": historico[-1]["id"] if historico else ""}
            )

        self.enterContext(patch.object(servidor, "renderizar", side_effect=pagina))
        self.executar = Mock(return_value=([], {}))

    def salvar(self, identificador, modo):
        dados = {
            "id": identificador,
            "modo": modo,
            "amplo": True,
            "fila6": {"finalistas": ["AAPL"]},
            "mercado": {
                "AAPL": {
                    "simbolo": "AAPL",
                    "classe": "acao_us",
                    "selecionado": True,
                    "valido": True,
                    "fonte": "Yahoo Finance",
                    "via": "REST",
                }
            },
        }
        arquivo = self.raiz / "historico" / (identificador + ".json")
        arquivo.write_text(json.dumps(dados), encoding="utf8")

    def abrir(self, demo=False):
        self.srv = servidor.criar(self.executar, somente_demo=demo)
        self.addCleanup(self.srv.server_close)
        worker = threading.Thread(target=self.srv.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.srv.shutdown)
        self.token = self.get("/")["token"]
        self.executar.reset_mock()

    def pedir(self, rota, pedido=None, **extras):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=3)
        try:
            h = {"X-Mesa": getattr(self, "token", ""), "Content-Type": "application/json", **extras}
            if pedido is None:
                c.request("GET", rota, headers=h)
            else:
                c.request("POST", rota, body=json.dumps(pedido), headers=h)
            r = c.getresponse()
            self.assertEqual(r.getheader("Cache-Control"), "no-store")
            return r.status, r.read()
        finally:
            c.close()

    def get(self, rota="/estado"):
        status, bruto = self.pedir(rota)
        self.assertEqual(status, 200)
        return json.loads(bruto)

    def aguardar(self):
        limite = monotonic() + 3
        while monotonic() < limite:
            r = self.get()
            if not r["ocupado"]:
                return r
        self.fail("A tarefa simulada não devolveu o controle ao monitor.")

    def test_monitor_exclusao_e_publicacao(self):
        self.abrir()
        iniciou, liberar = threading.Event(), threading.Event()

        def executar(coleta_id, amplo, progresso, laboratorio=False):
            progresso(29, "Conferindo a coleta")
            iniciou.set()
            if not liberar.wait(3):
                raise TimeoutError
            return [{"id": SIMULACAO}], {}

        self.publica.side_effect = executar
        try:
            self.assertEqual(self.pedir("/rodada", {**PEDIDO, "laboratorio": True}), (202, b"{}"))
            self.assertTrue(iniciou.wait(2))
            estado = self.get()
            self.assertTrue(estado["ocupado"])
            self.assertEqual(estado["modo"], "simulacao")
            self.assertTrue(estado["laboratorio"])
            self.assertEqual(estado["progresso"], 29)
            self.assertEqual(estado["eventos"][-1]["t"], "Conferindo a coleta")
            self.assertEqual(self.pedir("/rodada", PEDIDO)[0], 409)
            self.assertEqual(self.pedir("/rodada", {"modo": "coleta", "amplo": False})[0], 409)
        finally:
            liberar.set()
        fim = self.aguardar()
        self.assertEqual((fim["geracao"], fim["progresso"], fim["erro"]), (1, 100, ""))
        self.assertEqual(self.get("/")["registro"], SIMULACAO)
        self.publica.assert_called_once()
        self.validar.assert_called_once_with(COLETA)
        args, kwargs = self.publica.call_args
        self.assertEqual(args[:2], (COLETA, True))
        self.assertTrue(kwargs["laboratorio"])
        self.executar.assert_not_called()

    def test_autorizacao_antes_de_ler_historico(self):
        self.abrir()
        for h in (
            {"X-Mesa": ""},
            {"X-Mesa": "errado"},
            {"Origin": "https://example.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
            {"Host": "localhost"},
        ):
            with self.subTest(h=h):
                self.assertEqual(self.pedir("/rodada", PEDIDO, **h)[0], 403)
        self.validar.assert_not_called()
        self.publica.assert_not_called()

    def test_demo_isolada(self):
        self.abrir(True)
        self.assertEqual(self.pedir("/rodada", PEDIDO)[0], 403)
        self.validar.assert_not_called()
        self.publica.assert_not_called()

    def test_formato_e_restricao_de_modo(self):
        self.abrir()
        for valor in (None, True, 42, {}, [], "", "../fora", COLETA + ".json", COLETA + "\n"):
            with self.subTest(valor=valor):
                status, corpo = self.pedir("/rodada", {**PEDIDO, "coleta_id": valor})
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(corpo)["erro"])
        for extra in (
            {"modo": "coleta"},
            {"modo": "treinamento", "amplo": False},
            {"amplo": 1},
            {"laboratorio": 1},
            {"ia_xp": True},
            {"modo": "x"},
        ):
            with self.subTest(extra=extra):
                status, corpo = self.pedir("/rodada", {**PEDIDO, **extra})
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(corpo)["erro"])
        self.validar.assert_not_called()
        self.publica.assert_not_called()

    def test_origem_precisa_existir_ser_coleta_e_ter_mesmo_universo(self):
        self.abrir()
        for alteracao in (
            {"coleta_id": SIMULACAO},
            {"coleta_id": "20251111T120000000099Z"},
            {"amplo": False},
        ):
            with self.subTest(alteracao=alteracao):
                status, corpo = self.pedir("/rodada", {**PEDIDO, **alteracao})
                self.assertEqual(status, 400)
                self.assertTrue(json.loads(corpo)["erro"])
                self.assertNotIn(str(self.raiz), str(json.loads(corpo)))
        self.assertFalse(self.get()["ocupado"])
        self.publica.assert_not_called()
        self.executar.assert_not_called()

    def test_origem_sem_finalista_publico_nao_dispara_tarefa(self):
        self.abrir()
        arquivo = self.raiz / "historico" / (COLETA + ".json")
        registro = json.loads(arquivo.read_text(encoding="utf8"))
        registro["fila6"]["finalistas"] = ["PETR4.SA"]
        registro["mercado"] = {
            "PETR4.SA": {
                "simbolo": "PETR4.SA",
                "classe": "acao_br",
                "fonte": "XP MT5",
                "via": "MT5",
                "valido": True,
                "selecionado": True,
            }
        }
        arquivo.write_text(json.dumps(registro), encoding="utf8")
        status, corpo = self.pedir("/rodada", PEDIDO)
        self.assertEqual(status, 400)
        self.assertIn("públicos", json.loads(corpo)["erro"])
        self.publica.assert_not_called()
        self.executar.assert_not_called()

    def test_origem_de_universo_reduzido(self):
        self.abrir()
        arquivo = self.raiz / "historico" / (COLETA + ".json")
        registro = json.loads(arquivo.read_text(encoding="utf8"))
        registro["amplo"] = False
        arquivo.write_text(json.dumps(registro), encoding="utf8")
        self.assertEqual(self.pedir("/rodada", {**PEDIDO, "amplo": False})[0], 202)
        self.assertFalse(self.aguardar()["erro"])
        self.assertEqual(self.publica.call_args.args[:2], (COLETA, False))
        self.executar.assert_not_called()

    def test_sem_ativos_e_falha_de_leitura_redigida(self):
        self.abrir()
        self.validar.side_effect = [
            {"amplo": True, "simbolos": []},
            OSError("C:/privado"),
            ValueError("privado"),
        ]
        for _ in range(3):
            status, corpo = self.pedir("/rodada", PEDIDO)
            self.assertEqual(status, 400)
            self.assertNotIn("privado", json.loads(corpo)["erro"])
        self.publica.assert_not_called()

    def test_continuacao_nao_libera_xp_na_simulacao_normal(self):
        os.environ["MESA_MT5"] = "1"
        self.abrir()
        self.assertEqual(self.pedir("/rodada", PEDIDO)[0], 202)
        self.assertFalse(self.aguardar()["erro"])
        self.assertFalse(self.publica.call_args.kwargs["laboratorio"])
        self.assertEqual(os.environ["MESA_MT5"], "1")
        self.assertEqual(os.environ["MESA_MT5_IA"], "0")

        def tradicional(modo, *args, **kwargs):
            atualidade7.autorizar(modo)
            self.fail("A simulação tradicional com XP deveria permanecer protegida.")

        self.executar.side_effect = tradicional
        with patch("builtins.print"):
            self.assertEqual(self.pedir("/rodada", {"modo": "simulacao", "amplo": True})[0], 202)
            self.assertIn("Modo XP local", self.aguardar()["erro"])
        self.executar.assert_called_once()
        self.publica.assert_called_once()

    def test_falha_tardia_libera_monitor_sem_publicar(self):
        self.abrir()
        self.publica.side_effect = OSError("C:/privado")
        with patch("builtins.print"):
            self.assertEqual(self.pedir("/rodada", PEDIDO)[0], 202)
            fim = self.aguardar()
        self.assertTrue(fim["erro"])
        self.assertNotIn("privado", fim["erro"])
        self.assertEqual(fim["geracao"], 0)
        self.assertFalse(self.get("/")["registro"])
