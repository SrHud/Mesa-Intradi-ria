"""Rotas loopback da V7. Testes nunca consultam o terminal do usuário."""

import http.client
import json
import re
import subprocess
import threading
import unittest
from unittest.mock import patch, Mock

import servidor


class ServidorDemo(unittest.TestCase):
    def abrir(self, demo):
        executar = Mock(return_value=([], {}))
        observar = Mock(return_value=())
        srv = servidor.criar(executar, observar=observar, somente_demo=demo)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.porta = srv.server_port
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        c.request("GET", "/")
        html = c.getresponse().read().decode()
        c.close()
        self.token = re.search(r'"token":"([^"]+)"', html).group(1)
        if demo:
            self.assertIn('"somenteDemo7":true', html)
            executar.assert_not_called()
            observar.assert_not_called()
        return srv

    def post(self, path, corpo="{}", **extras):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        self.addCleanup(c.close)
        h = {"X-Mesa": self.token, "Content-Type": "application/json"}
        c.request("POST", path, body=corpo, headers={**h, **extras})
        r = c.getresponse()
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        return r.status, r.read()

    def test_restrito(self):
        self.abrir(True)
        with patch.object(servidor, "amostra_demo", return_value={"ok": True}) as amostra:
            for caminho in ("/rodada", "/apify", "/diagnostico-xp"):
                self.assertEqual(self.post(caminho)[0], 403)
            self.assertEqual(self.post("/demo-mt5", '{"executavel":"x"}')[0], 400)
            self.assertEqual(self.post("/demo-mt5", Origin="https://example.org")[0], 403)
            self.assertEqual(self.post("/demo-mt5", **{"X-Mesa": "outro"})[0], 403)
            amostra.assert_not_called()
            status, body = self.post("/demo-mt5")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])
            amostra.assert_called_once_with()

    def test_diagnostico_exclusivo(self):
        s = self.abrir(False)
        comecou, encerrar = threading.Event(), threading.Event()

        def esperar():
            comecou.set()
            encerrar.wait(3)
            return {"ok": False}

        with patch.object(servidor, "diagnosticar_xp", side_effect=esperar):
            t = threading.Thread(target=self.post, args=("/diagnostico-xp",))
            t.start()
            try:
                self.assertTrue(comecou.wait(2))
                self.assertTrue(s.ocupado())
                self.assertEqual(self.post("/demo-mt5")[0], 409)
                self.assertEqual(self.post("/rodada", '{"modo":"coleta","amplo":false}')[0], 409)
            finally:
                encerrar.set()
                t.join(3)
            self.assertFalse(s.ocupado())

    def test_sem_saida_privada(self):
        for falha in (subprocess.TimeoutExpired("privado", 25), OSError("privado")):
            with patch("servidor.subprocess.run", side_effect=falha):
                for fn in (servidor.amostra_demo, servidor.diagnosticar_xp):
                    x = fn()
                    self.assertFalse(x["ok"])
                    self.assertNotIn("privado", str(x))
