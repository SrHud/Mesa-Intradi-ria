"""Verifica telemetria e descoberta locais sem usar carteira, corretora, rede externa ou IA."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch

import registro_iniciador as log
import servidor
from demonstracao import servico_demo


class Registros(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory())) / "iniciador"

    def test_sessoes_modos_e_retencao(self):
        leitor = log.Registro("publico", self.pasta)
        self.assertEqual(leitor.ler(), [])
        self.assertFalse(self.pasta.exists())
        a = log.Registro("publico", self.pasta)
        b = log.Registro("publico", self.pasta)
        with patch.object(log, "LIMITE", 3):
            a.anotar("Servidor", "um")
            a.anotar("Rodada", "dois")
            b.anotar("Servidor", "três", "aviso")
            b.anotar("Agentes", "quatro")
            self.assertEqual([r["mensagem"] for r in a.ler()], ["dois"])
            self.assertEqual([r["mensagem"] for r in leitor.ler()], ["três", "quatro"])
            self.assertEqual([r["mensagem"] for r in b.ler(True)], ["dois", "três", "quatro"])
            self.assertEqual(b.ler()[0]["nivel"], "aviso")
            self.assertIsNotNone(datetime.fromisoformat(b.ler()[0]["hora"]).tzinfo)
            self.assertEqual(log.Registro("xp", self.pasta).ler(True), [])
        arquivo = b.publicar_instancia(31415, self.pasta)
        ident = json.loads(arquivo.read_bytes())
        self.assertEqual(ident, dict(pid=os.getpid(), porta=31415, modo="publico",
                                     sessao=b.sessao, raiz=str(self.pasta.resolve())))

    def abrir(self, registro, executor=None, demo=False):
        gravador = log.Gravador(registro)
        self.addCleanup(gravador.encerrar)
        self.enterContext(patch.object(servidor, "renderizar", side_effect=lambda h, p, token: token))
        self.srv = self.enterContext(servidor.criar(executor, somente_demo=demo, gravador=gravador))
        threading.Thread(target=self.srv.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.srv.shutdown)
        self.token = self.req("/")[1].decode()
        return gravador

    def req(self, rota, dados=None, **headers):
        with closing(http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=3)) as c:
            if dados is None:
                c.request("GET", rota, headers=headers)
            else:
                c.request("POST", rota, json.dumps(dados),
                          {"X-Mesa": self.token, "Content-Type": "application/json", **headers})
            r = c.getresponse()
            return r.status, r.read()

    def esperar(self, condicao):
        fim = monotonic() + 3
        while not condicao():
            if monotonic() >= fim:
                self.fail("O processamento local não terminou.")
            sleep(0.01)

    def test_rodada_estado_falha_e_privacidade(self):
        registro = log.Registro("publico", self.pasta)
        iniciou, liberar = threading.Event(), threading.Event()

        def executar(modo, *args, progresso=None):
            if modo == "painel":
                return [], {}
            progresso.evento(dict(n=30, t="Macro · leitura independente", agente="macro", estado="ativo"), "Teses")
            iniciou.set()
            liberar.wait(3)
            raise ValueError("CONTEUDO_PRIVADO")

        self.abrir(registro, executar)
        rota = "/iniciador/status"
        antes = self.srv.ultima_consulta
        self.assertEqual(self.req(rota, Origin="https://example.org")[0], 403)
        self.assertEqual(self.req(rota, Host="example.org")[0], 403)
        self.assertFalse(json.loads(self.req(rota)[1])["ocupado"])
        self.assertEqual(self.srv.ultima_consulta, antes)
        with patch("builtins.print"):
            self.assertEqual(self.req("/rodada", {"modo":"simulacao", "amplo":True})[0], 202)
            self.assertTrue(iniciou.wait(2))
            estado = json.loads(self.req(rota)[1])
            self.assertEqual(set(estado), {"aplicacao", "pid", "porta", "modo", "sessao", "ocupado", "progresso", "fase"})
            self.assertTrue(estado["ocupado"])
            self.assertEqual((estado["progresso"], estado["fase"]), (30, "Teses"))
            liberar.set()
            self.esperar(lambda: not self.srv.ocupado())
        self.esperar(lambda: any(r["nivel"] == "erro" for r in registro.ler()))
        eventos = registro.ler()
        self.assertIn("Agentes", [r["origem"] for r in eventos])
        self.assertNotIn("CONTEUDO_PRIVADO", str(eventos))
        self.assertNotIn(self.token, str(eventos))

    def test_demo_registra_inicio_progresso_e_fim(self):
        registro = log.Registro("demo", self.pasta)
        self.abrir(registro, demo=True)

        def executar(acao, publicar, arquivo):
            publicar(29, "Conferindo níveis e custos")
            return dict(carteira=dict(saldo="DADO_PRIVADO"))

        with patch.object(servico_demo, "executar", side_effect=executar):
            self.assertEqual(self.req("/demo-carteira", {"acao":"local", "confirmar_ia":False})[0], 202)
            self.esperar(lambda: not self.srv.ocupado())
        self.esperar(lambda: any("100%" in r["mensagem"] for r in registro.ler()))
        eventos = registro.ler()
        self.assertEqual({r["origem"] for r in eventos}, {"Demo MT5"})
        self.assertIn("29% · Conferindo níveis e custos", str(eventos))
        self.assertNotIn("DADO_PRIVADO", str(eventos))
