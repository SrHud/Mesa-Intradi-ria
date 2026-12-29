"""Verifica a descoberta e a partida em uma cópia descartável da aplicação."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import servicos_iniciador as servicos


class ServicosIniciador(unittest.TestCase):
    def setUp(self):
        diretorio = tempfile.TemporaryDirectory()
        self.addCleanup(diretorio.cleanup)
        self.raiz = Path(diretorio.name) / "aplicacao"
        self.raiz.mkdir()
        self.logs = self.raiz.parent / "registros"
        self.instalacao = servicos.BASE
        self.enterContext(patch.object(servicos, "BASE", self.raiz))
        self.enterContext(patch.dict(os.environ, {"MESA_LOG_DIR": str(self.logs)}))

    def test_outro_projeto_e_registro_invalido_nao_geram_consulta(self):
        pasta = self.logs / "instancias"
        pasta.mkdir(parents=True)
        (pasta / "demo-1.json").write_text("[", encoding="utf-8")
        outro = dict(modo="demo", pid=2, sessao="outra", porta=25, raiz=str(self.instalacao))
        (pasta / "demo-2.json").write_text(json.dumps(outro), encoding="utf-8")
        with patch.object(servicos.http.client, "HTTPConnection") as http:
            self.assertFalse(servicos.verificar("demo")["online"])
            http.assert_not_called()

    def test_configuracao_do_filho_separa_xp_demo_publico(self):
        for modo, xp in (("publico", "0"), ("demo", "0"), ("xp", "1")):
            with self.subTest(modo=modo), patch.dict(os.environ, {"MESA_MT5_IA": "1"}):
                filho = Mock()
                filho.poll.return_value = 2
                with patch.object(servicos.subprocess, "Popen", return_value=filho) as criar:
                    resultado = servicos.abrir_servico(modo)
                self.assertFalse(resultado["online"])
                self.assertIn("módulo", resultado["detalhe"])
                self.assertEqual(criar.call_args.args[0][-1], modo)
                self.assertEqual(criar.call_args.kwargs["env"]["MESA_MT5"], xp)
                self.assertEqual(criar.call_args.kwargs["env"]["MESA_MT5_IA"], "0")

    def test_demo_real_reutilizada_em_duas_aberturas_concorrentes(self):
        # Leva só o programa e os assets. Carteiras, histórico e segredos ficam fora.
        for origem in self.instalacao.glob("*.py"):
            shutil.copy2(origem, self.raiz)
        for nome in ("universo.json", "parametros.json"):
            shutil.copy2(self.instalacao / nome, self.raiz)
        for nome in ("assets", "armazenamento", "demonstracao"):
            shutil.copytree(self.instalacao / nome, self.raiz / nome,
                            ignore=shutil.ignore_patterns("__pycache__", "*.sqlite*", "*.local"))
        abrir_original = subprocess.Popen
        filhos = []

        def abrir_teste(*args, **kwargs):
            filho = abrir_original(*args, **kwargs)
            filhos.append(filho)
            return filho

        def encerrar_teste():
            for filho in filhos:
                if filho.poll() is None:
                    filho.terminate()
                filho.wait(timeout=10)

        self.addCleanup(encerrar_teste)
        with patch.object(servicos.subprocess, "Popen", side_effect=abrir_teste):
            with ThreadPoolExecutor(2) as tarefas:
                a, b = tarefas.map(servicos.abrir_servico, ["demo", "demo"])
            self.assertTrue(a["online"], a["detalhe"])
            self.assertEqual(a["url"], b["url"])
            self.assertEqual(a["pid"], b["pid"])
            quantidade = len(filhos)
            self.assertEqual(servicos.abrir_servico("demo")["sessao"], a["sessao"])
            self.assertEqual(len(filhos), quantidade)
        self.assertFalse(a["ocupado"])
        self.assertFalse(servicos.verificar("publico")["online"])
        self.assertFalse((self.raiz / "dados" / "demo.sqlite").exists())
        self.assertFalse((self.raiz / "historico").exists())
        # Um servidor ativo não pode validar o registro vencido de outra sessão.
        arquivo = self.logs / "instancias" / f"demo-{a['pid']}.json"
        registro = json.loads(arquivo.read_bytes())
        registro["sessao"] = "sessao-encerrada"
        arquivo.write_text(json.dumps(registro), encoding="utf-8")
        self.assertFalse(servicos.verificar("demo")["online"])
