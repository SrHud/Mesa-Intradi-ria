"""Preferências persistentes sem misturar dados de mercado e carteiras."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import servidor


class PreferenciasB3(unittest.TestCase):
    def iniciar(self, demo=False):
        with patch.object(servidor, "renderizar", side_effect=lambda h, p, token: json.dumps({"token": token})):
            srv = servidor.criar(lambda *_a, **_k: ([], {}), somente_demo=demo)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.porta = srv.server_port
        _, corpo = self.consultar("GET", "/", token="")
        self.token = corpo["token"]

    def consultar(self, metodo, rota="/b3/acompanhadas", dados=None, token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=3)
        try:
            c.request(metodo, rota, None if dados is None else json.dumps(dados),
                      {"X-Mesa": self.token if token is None else token, "Content-Type": "application/json"})
            resp = c.getresponse()
            corpo = resp.read()
            return resp.status, json.loads(corpo) if corpo else {}
        finally:
            c.close()

    def test_atalhos_compartilham_lista_sem_duplicar(self):
        with tempfile.TemporaryDirectory() as pasta, patch.object(servidor, "BASE", Path(pasta)):
            self.iniciar()
            self.assertEqual(self.consultar("GET", token="")[0], 403)
            status, lista = self.consultar("GET")
            self.assertEqual(status, 200)
            self.assertEqual(lista["simbolos"], [])
            self.assertIn("PETR4.SA", lista["disponiveis"])
            item = {"simbolo": "PETR4.SA", "acompanhar": True}
            for _ in range(2):
                status, lista = self.consultar("POST", dados=item)
                self.assertEqual(status, 200)
                self.assertEqual(lista["simbolos"], ["PETR4.SA"])
            self.iniciar()
            self.assertEqual(self.consultar("GET")[1]["simbolos"], ["PETR4.SA"])
            for s in ("BTC-USD", "BOVA11.SA", "../PETR4.SA"):
                self.assertEqual(self.consultar("POST", dados={**item, "simbolo":s})[0], 400)
            self.assertEqual(self.consultar("POST", dados={**item,"acompanhar":False})[1]["simbolos"], [])

    def test_demo_isolada(self):
        self.iniciar(demo=True)
        self.assertEqual(self.consultar("GET")[0], 403)
        self.assertEqual(self.consultar("POST", dados={"simbolo":"PETR4.SA","acompanhar":True})[0], 403)
