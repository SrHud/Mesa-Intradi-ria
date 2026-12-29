import tempfile
import http.client
import json
import re
import threading
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from datetime import datetime, UTC
from demonstracao import contexto_demo as fontes
from demonstracao import pareceres_demo as ia
from demonstracao import servico_demo as s
import servidor


class Integracao(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.banco = Path(temp.name) / "teste.sqlite"
        self.amostra = dict(
            consulta_utc="2026-12-28T17:30:01Z",
            ok=True,
            conta_id="f" * 32,
            mensagem="teste",
            instrumentos=[
                dict(
                    simbolo="EURUSD",
                    classe="forex",
                    bid=1.1,
                    ask=1.11,
                    apto=True,
                    m1_utc=[],
                    m5_utc=[],
                    ticks=[[5, 6, 7]],
                    senha="NUNCA",
                )
            ],
            relogio=dict(estado="confirmado", offset_s=7200, confirmacoes=2),
        )

    def test_privacidade(self):
        pacote = ia.pacote(
            self.amostra,
            {"propostas": []},
            {"carteira": {"saldo": 20000}, "macro": {}, "noticias": {}},
        )
        for campo in ("NUNCA", self.amostra["conta_id"], "saldo", "senha", "ticks_extra"):
            self.assertNotIn(campo, json.dumps(pacote))
        self.assertNotIn(self.amostra["conta_id"], json.dumps(s._foto(self.amostra)))

    def test_rejeitar_voto(self):
        voto = dict(
            autor="macro", simbolo="EURUSD", lado="compra", decisao="aprovar", motivo="teste"
        )
        for autor, votos in (
            ("macro", [voto]),
            ("risco", [voto, voto]),
            ("risco", [dict(voto, lado="venda")]),
        ):
            with self.assertRaises(ValueError):
                ia.conferir(
                    autor, dict(simbolo="", lado="", motivo="abstenção", votos=votos), [voto]
                )

    def test_ia_nao_pode_alterar_niveis(self):
        p = dict(
            autor="scout",
            simbolo="EURUSD",
            lado="compra",
            entrada=1.1,
            stop=1.08,
            alvo=1.16,
            aprovada=True,
            validade_s=1810,
        )
        for mudanca in (dict(entrada=1.13), dict(stop=1.06), dict(simbolo="GBPUSD")):
            final = dict(propostas=[dict(p, **mudanca)], agentes=[])
            s._revalidar(dict(propostas=[p.copy()]), final, dict.fromkeys(ia.AUTORES, {}), 10, 100)
            self.assertFalse(final["propostas"][0]["aprovada"])

    def test_mutex(self):
        with s.exclusao(self.banco):
            with self.assertRaises(s.Interrompida):
                with s.exclusao(self.banco):
                    pass

    def test_chave(self):
        self.assertEqual(s._chave(self.banco), s._chave(self.banco))
        self.banco.with_suffix(".local").write_text("danificada")
        with self.assertRaises(s.Interrompida):
            s._chave(self.banco)

    def test_ia_rejeita_conta_diferente(self):
        lotes = ((0, None), (0, None), (0, None))
        with (
            patch.object(s.contexto_demo, "consultar", return_value=lotes),
            patch.object(
                s, "capturar", side_effect=[self.amostra, dict(self.amostra, conta_id="e" * 32)]
            ),
            patch.object(s.pareceres_demo, "avaliar", return_value={}),
            patch.object(s.agentes_demo, "analisar", return_value={
                "propostas": [dict(simbolo="EURUSD", tick_utc_s=10, aprovada=True)]
            }),
        ):
            with self.assertRaisesRegex(s.Interrompida, "conta demo mudou"):
                s.executar("ia", lambda *a: None, self.banco)
        self.assertFalse(self.banco.exists())

    def test_fontes(self):
        t = 1798480800
        inicio = datetime.fromtimestamp(t - 600, UTC).isoformat()
        fim = datetime.fromtimestamp(t + 2300, UTC).isoformat()
        feed = b"<rss><channel><item><title>EUR/USD</title><link>https://www.fxstreet.com/news/a</link><pubDate>Mon, 28 Dec 2026 17:29:00 +0000</pubDate></item></channel></rss>"
        agenda = json.dumps(
            [
                dict(title="evento", country="EUR", impact="Medium", date=inicio),
                dict(title="evento", country="USD", impact="High", date=fim),
            ]
        )
        ctx = fontes.montar(self.amostra, ((t, agenda), (t, feed), (t, [])), t)
        self.assertTrue(ctx["macro"]["EURUSD"]["bloqueio"])
        self.assertTrue(ctx["noticias"]["EURUSD"]["ok"])
        expirado = fontes.montar(self.amostra, ((t - 310, agenda), (t - 310, feed), (0, None)), t)
        for secao in expirado.values():
            self.assertFalse(secao["EURUSD"]["ok"])

    def test_rotas(self):
        with (
            patch.object(s, "executar", return_value={"carteira": {"saldo": 10000}}) as run,
            patch.object(s.Controle, "consultar", return_value={"ocupado": False}),
        ):
            srv = servidor.criar(None, somente_demo=True)
            self.addCleanup(srv.server_close)
            threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
            self.addCleanup(srv.shutdown)

            def req(path="/", dados=None, token=""):
                conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
                self.addCleanup(conn.close)
                conn.request(
                    "GET" if dados is None else "POST",
                    path,
                    None if dados is None else json.dumps(dados),
                    headers={"X-Mesa": token, "Content-Type": "application/json"},
                )
                res = conn.getresponse()
                return res.status, res.read()

            token = re.search(rb'"token":"([^"]+)"', req()[1]).group(1).decode()
            self.assertEqual(req("/demo-estado")[0], 403)
            self.assertEqual(req("/demo-estado", None, token)[0], 200)
            for pedido in (
                {"acao": "ia"},
                {"acao": "ia", "confirmar_ia": False},
                {"acao": "local", "confirmar_ia": 1},
                {"acao": "executar", "confirmar_ia": True},
            ):
                self.assertEqual(req("/demo-carteira", pedido, token)[0], 400)
            run.assert_not_called()
            self.assertEqual(
                req("/demo-carteira", {"acao": "local", "confirmar_ia": False}, token)[0], 202
            )
            run.assert_called_once()
