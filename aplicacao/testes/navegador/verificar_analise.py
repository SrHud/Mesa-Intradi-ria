"""Teste de interface sem servidor, terminal, IA ou rede. python -B -X utf8 verificar_analise.py"""

from contextlib import ExitStack
from copy import deepcopy
from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(SRC), str(SRC / "testes")]
import mesa
import painel
from test_fluxos7 import c, retrato

ATIVOS = [x + "-USD" for x in "ETH UNI AVAX SUI DOGE DOT LINK ADA LTC BCH BTC XRP".split()]
ATIVOS += ["ORCL", "BRL=X"]


def coleta(ampla):
    instante = c.T + timedelta(minutes=10 if ampla else 0)
    retr = retrato(instante)
    prof = mesa.aprendizado.revisar([], agora=instante)
    avisar = mesa.andamento.Andamento(lambda *a: None)
    with patch.object(mesa, "agora", return_value=instante):
        r = mesa.consolidar(
            "coleta",
            ampla,
            [],
            prof,
            avisar,
            False,
            mesa.m.parametros(),
            "8.1234abcde",
            "B.teste",
            None,
            retr,
            {},
        )
    # Replicar apenas a forma do retrato real. Todos os valores vêm dos testes locais.
    original = next(iter(r["mercado"].values()))
    mercado = {}
    simbolos = ATIVOS if ampla else ATIVOS[:3]
    for s in simbolos:
        d = deepcopy(original)
        for k in ("oferta7", "oferta_em"):
            d.pop(k, None)
        cripto = s.endswith("-USD")
        d.update(
            simbolo=s,
            classe="cripto" if cripto else "acao_us" if s == "ORCL" else "forex",
            moeda="BRL" if s == "BRL=X" else "USD",
            selecionado=True,
            fonte="Coinbase Exchange" if cripto else "Yahoo Finance",
        )
        if not cripto:
            d.update(bid=None, ask=None)
        d["estrategia6"].update(simbolo=s, estado="Em formação")
        mercado[s] = d
    r["mercado"] = mercado
    r["fila6"].update(
        finalistas=simbolos,
        indicativos=2 if ampla else 0,
        itens=[d["estrategia6"] for d in mercado.values()],
    )
    r.update(
        qualidade7=mesa.atualidade7.qualidade(r),
        mt57=dict(
            habilitado=ampla, conectado=False, simbolos=81 if ampla else 0, validos=0, eventos=0
        ),
        progresso_eventos=list(avisar.eventos),
    )
    return r


def preparar(raiz):
    rodadas = [coleta(False), coleta(True)]
    indice = []
    for r in rodadas:
        data = mesa.m.hora(r["fim"]).astimezone(mesa.m.BR)
        indice.append(
            dict(
                id=r["id"],
                amplo=r["amplo"],
                hora=data.strftime("%H:%M"),
                data=data.strftime("%d/%m"),
                finalistas=len(r["fila6"]["finalistas"]),
            )
        )
    (raiz / "indice.json").write_text(json.dumps(indice), encoding="utf8")
    # Retrato de uma análise fictícia mais recente. Não há chamada a nenhum agente.
    t = c.T + timedelta(minutes=30)
    recente = deepcopy(rodadas[-1])
    recente.update(
        modo="simulacao",
        id=t.strftime("%Y%m%dT%H%M%S%fZ"),
        inicio=mesa.m.iso(t),
        fim=mesa.m.iso(t),
        diagnosticos={},
        respostas_ia=[],
    )
    rodadas.append(recente)
    for xp in (False, True):
        for n in (0, 1, 2, 3):
            hist = deepcopy(rodadas[:n])
            prof = mesa.aprendizado.revisar(hist, agora=c.T + timedelta(hours=1))
            prof.update(
                modo7=dict(xp=xp, ia_xp=False), professor6=mesa.professor6.revisar(hist, raiz)
            )
            h, p = mesa.extrato(hist, prof)
            html = painel.renderizar(h, p, token="somente-teste-local")
            nome = ("xp" if xp else "publico") + str(n) + ".html"
            (raiz / nome).write_text(html.replace("__GERACAO__", str(n)), encoding="utf8")


def main():
    with TemporaryDirectory(dir=HERE) as pasta, ExitStack() as pilha:
        proibidos = [
            pilha.enter_context(patch(nome, side_effect=AssertionError(nome)))
            for nome in (
                "socket.socket.connect",
                "socket.getaddrinfo",
                "mesa.simular",
                "mesa.executar",
                "mesa.analistas.verificar",
                "mesa.analistas.chamar",
                "mesa.radar.recuperar",
            )
        ]
        pilha.enter_context(patch.object(painel, "_pesquisa_publica", return_value=None))
        preparar(Path(pasta))
        subprocess.run(
            ["node", "analisar.cjs", pasta],
            cwd=HERE,
            timeout=90,
            check=True,
            env=dict(os.environ, TEMP=pasta, TMPDIR=pasta, TMP=pasta),
        )
        for mock in proibidos:
            mock.assert_not_called()


if __name__ == "__main__":
    main()
