"""Regressão offline da recarga da mesa. Execute com python -B -X utf8 verificar.py."""

from contextlib import ExitStack
from copy import deepcopy
from datetime import timedelta
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(SRC), str(SRC / "testes")]
import servidor
import mesa
from demonstracao import servico_demo as demo, agentes_demo, carteira_demo
from test_fluxos7 import retrato, c
from test_agentes_demo import cenario, T


def paginas(raiz):
    # Cria o histórico em memória com retratos dos testes unitários, sem coletores.
    hist = []
    for i in range(3):
        t = c.T + timedelta(minutes=10 * i)
        prof = mesa.aprendizado.revisar(hist, agora=t)
        prof["professor6"] = mesa.professor6.revisar(hist, raiz)
        prof["modo7"] = {"xp": False, "ia_xp": False}
        yield deepcopy(mesa.extrato(hist, prof))
        if i == 2:
            return
        andamento = mesa.andamento.Andamento(lambda *a: None)
        with patch.object(mesa, "agora", return_value=t):
            r = mesa.consolidar(
                "coleta",
                bool(i),
                hist,
                prof,
                andamento,
                False,
                mesa.m.parametros(),
                "8.teste",
                "B.teste",
                None,
                retrato(t),
                {},
            )
        r.update(
            qualidade7=mesa.atualidade7.qualidade(r),
            mt57={"estado": "teste"},
            progresso_eventos=list(andamento.eventos),
        )
        hist.append(r)


def estado_demo(raiz):
    # Cálculos locais e banco descartável, sem consultar terminal, contas ou IA.
    amostra, contexto = cenario()
    analise = agentes_demo.analisar(amostra, contexto, T)
    analise.update(corte_s=T, relogio=amostra["relogio"], modo="local")
    carteira = carteira_demo.registrar(raiz / "ficticia.sqlite", amostra, analise, T)
    return dict(ocupado=False, progresso=100, erro="", carteira=carteira)


def verificar(largura):
    with TemporaryDirectory(prefix="Mesa-Navegador-") as pasta, ExitStack() as pilha:
        raiz = Path(pasta)
        pilha.enter_context(patch.object(servidor, "BASE", raiz))
        bloqueios = [
            pilha.enter_context(patch(nome, side_effect=AssertionError(nome)))
            for nome in (
                "socket.socket.connect",
                "mesa.simular",
                "mesa.executar",
                "mesa.analistas.verificar",
                "mesa.analistas.chamar",
                "mesa.radar.recuperar",
                "servidor.amostra_demo",
                "servidor.diagnosticar_xp",
                "demonstracao.servico_demo.executar",
            )
        ]
        controle = Mock(spec=["consultar"])
        controle.consultar.return_value = estado_demo(raiz)
        pilha.enter_context(patch.object(demo, "Controle", return_value=controle))
        respostas = list(paginas(raiz))
        chamadas = []

        def executar_mock(modo, amplo=False, progresso=None):
            chamadas.append((modo, amplo))
            n = len(chamadas) - 1
            if n:
                assert modo == "coleta" and n <= 2 and amplo == (n == 2)
                progresso(42, "Lendo retrato fictício")
                sleep(0.65)
            else:
                assert modo == "painel"
            return respostas[n]

        with servidor.criar(executar_mock, porta=0) as srv:
            thread = Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                subprocess.run(
                    ["node", "navegar.cjs", f"http://127.0.0.1:{srv.server_port}/", str(largura)],
                    check=True,
                    timeout=50,
                    cwd=HERE,
                    env=dict(os.environ, TEMP=pasta, TMP=pasta, TMPDIR=pasta),
                )
            finally:
                srv.shutdown()
                thread.join()
        assert chamadas == [("painel", False), ("coleta", False), ("coleta", True)]
        assert controle.consultar.call_count >= 2
        for mock in bloqueios:
            mock.assert_not_called()


if __name__ == "__main__":
    for largura in [1440, 390]:
        verificar(largura)
