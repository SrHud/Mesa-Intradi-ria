"""Interações da janela nativa com serviços isolados e sem navegador externo."""

import gc
import sys
import time
import tkinter as tk
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import iniciador as ui


def linha(origem, nivel, texto):
    return dict(hora="2026-12-28T14:00:00-03:00", origem=origem, nivel=nivel, mensagem=texto)


class JanelaIniciador(unittest.TestCase):
    def setUp(self):
        # Os objetos Tcl de uma janela encerrada precisam ser liberados pela thread principal.
        gc.collect()
        try:
            self.raiz = tk.Tk()
        except tk.TclError as erro:
            self.skipTest(f"Tk indisponível neste ambiente: {erro}")
        self.raiz.withdraw()
        self.abertura = self.enterContext(patch.object(ui.webbrowser, "open", return_value=True))
        self.io = self.enterContext(patch.object(ui, "ler_painel", side_effect=self.simular))
        self.entradas = [linha("Agentes", "info", "Leitura finalizada"), linha("Fontes", "aviso", "Fonte em espera")]
        self.ui = None
        self.addCleanup(self.fechar)

    def simular(self, modo, iniciar, anteriores, sessao):
        linhas = self.entradas.copy()
        if anteriores:
            linhas.insert(0, linha("Servidor", "info", "Sessão anterior"))
        return (dict(online=True, url=f"http://127.0.0.1/{modo}", sessao="teste",
                     ocupado=True, progresso=35, fase="Análise"), linhas, "")

    def fechar(self):
        if self.ui:
            self.ui.executor.shutdown(wait=True)
            self.ui.fechar()
        else:
            self.raiz.destroy()
        self.ui = self.raiz = None
        gc.collect()

    def aguardar(self, condicao):
        fim = time.monotonic() + 5
        while time.monotonic() < fim:
            self.raiz.update()
            if condicao():
                return
            time.sleep(0.01)
        self.fail("A janela não atingiu o estado esperado.")

    def iniciar(self):
        self.ui = ui.Painel(self.raiz, "publico")
        self.aguardar(lambda: self.ui.estado.get("online"))

    def test_log_exibe_progresso_e_filtra_origem_nivel_e_sessao(self):
        self.iniciar()
        self.assertEqual(self.ui.fase["text"], "Análise · 35%")
        self.assertIn("Leitura finalizada", self.ui.log.get("1.0", "end"))
        self.assertNotIn("Sessão anterior", self.ui.log.get("1.0", "end"))
        self.ui.anterior.set(True)
        self.ui._historico()
        self.aguardar(lambda: "Sessão anterior" in self.ui.log.get("1.0", "end"))
        self.ui.nivel.set("Aviso")
        self.ui._renderizar()
        self.assertIn("Fonte em espera", self.ui.log.get("1.0", "end"))
        self.assertNotIn("Leitura finalizada", self.ui.log.get("1.0", "end"))
        self.ui.origem.set("Agentes")
        self.ui._renderizar()
        self.assertIn("Nenhum evento corresponde", self.ui.log.get("1.0", "end"))

    def test_abertura_manual_e_troca_de_modo_sem_iniciar(self):
        self.iniciar()
        self.io.assert_called_once_with("publico", True, False, None)
        self.abertura.assert_not_called()
        self.ui.modo_nome.set(ui.MODOS["demo"])
        self.ui._trocar()
        self.aguardar(lambda: self.ui.estado.get("url", "").endswith("/demo"))
        self.io.assert_called_with("demo", False, False, None)
        self.ui.abrir.invoke()
        self.aguardar(lambda: self.abertura.called)
        self.abertura.assert_called_once_with("http://127.0.0.1/demo", new=2)

    def test_mudancas_de_conexao_sao_registradas_uma_vez(self):
        self.iniciar()
        online = self.ui.estado
        for estado in (dict(online=False, url=""), dict(online=False, url=""), online, online):
            self.ui._mostrar_estado(estado)
        linhas = self.ui.log.get("1.0", "end")
        self.assertEqual(linhas.count("interrompida"), 1)
        self.assertEqual(linhas.count("restabelecida"), 1)

    def test_resposta_atrasada_do_outro_modo_nao_sobrescreve(self):
        liberar = Event()
        def atrasar(modo, *args):
            if modo == "publico":
                liberar.wait(3)
            return self.simular(modo, *args)
        self.io.side_effect = atrasar
        self.ui = ui.Painel(self.raiz, "publico")
        self.ui.modo_nome.set(ui.MODOS["xp"])
        self.ui._trocar()
        liberar.set()
        self.aguardar(lambda: self.ui.estado.get("url", "").endswith("/xp"))
        self.assertEqual([c.args[:2] for c in self.io.call_args_list], [("publico", True), ("xp", False)])
        self.abertura.assert_not_called()


if __name__ == "__main__":
    unittest.main()
