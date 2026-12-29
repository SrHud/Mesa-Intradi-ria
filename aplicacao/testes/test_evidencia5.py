"""Contratos da V5 com dados locais e horários fixos."""

import json, os, sys, re, threading, unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from http.client import HTTPConnection
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analistas, apify4, evidencia5 as ev, painel, servidor, mesa, motor as m

T = datetime(2026, 12, 28, 14, 0, 0, tzinfo=UTC)


def iso(s=0):
    return m.iso(T + timedelta(seconds=s))


class Provas(unittest.TestCase):
    def setUp(self):
        self.c = dict(variavel="preco", limite=98, sentido="abaixo_ou_igual", prazo_min=5)
        self.p = dict(simbolo="AAPL", vetos=[], contestacao=dict(criterio=self.c))
        self.d = dict(preco=100, instante=iso(), valido=True)

    def medir(self, etapa="revisão"):
        ev.contraprova(self.p, {"AAPL": self.d}, T, T - timedelta(minutes=3), etapa)

    def verificar_fonte(self, f, final=None):
        self.p.update(vetos=[], votos=[dict(fontes=[dict(f, origem="documento")])])
        ev.provas_finais(self.p, T, final or {})
        return self.p["vetos"]

    def test_condicao_no_limite_e_inclusiva(self):
        self.medir()
        self.assertEqual(self.p["vetos"], [])
        self.d.update(preco=98)
        self.medir("decisão")
        self.assertIn("decisão", self.p["vetos"][0])

    def test_criterio_impossivel_ou_expirado(self):
        for k, v in [
            ("preco", 0),
            ("variacao_15m_pct", -101),
            ("volume_relativo", -1),
            ("spread_bps", -0.1),
            ("preco", True),
        ]:
            self.c.update(variavel=k, limite=v)
            self.medir()
            self.assertIn("inválido", self.p["vetos"][-1])
        self.c.update(variavel="preco", limite=98, prazo_min=2)
        self.medir()
        self.assertIn("prazo", self.p["vetos"][-1])

    def test_vela_e_preco_com_relogios_distintos(self):
        self.c.update(variavel="volume_relativo", limite=1)
        self.d.update(volume_relativo=2, fim_5m=iso(-200))
        self.medir()
        self.assertTrue(self.p["vetos"])
        self.d.update(fim_5m=iso(-5))
        self.medir()
        self.medir("decisão")
        self.assertEqual(len(self.p["vetos"]), 1)
        self.assertTrue(self.p["contestacao"]["medicoes"][-1]["mesma_leitura"])

    def test_agressao_vencida_ou_invertida(self):
        f = dict(
            chave="S",
            simbolo="AAPL",
            tipo="agressao_spot",
            valor=66,
            instante=iso(-40),
            consultado_em=iso(-30),
        )
        novo = dict(f, instante=iso(), origem="Coinbase")
        final = dict(sentimento_extra=dict(medidas=[novo]))
        self.assertFalse(self.verificar_fonte(f, final))
        novo.update(valor=31)
        self.assertTrue(self.verificar_fonte(f, final))
        novo.update(valor=55)
        self.assertTrue(self.verificar_fonte(dict(f, instante=iso(-91)), final))

    def test_validar_referencia_e_fato_no_fim(self):
        for tipo, origem, dias in [("cot_futuros", "CFTC", 14), ("short_interest", "FINRA", 35)]:
            f = dict(
                chave="S",
                simbolo="AAPL",
                tipo=tipo,
                valor=220,
                consultado_em=iso(-50),
                fato="Posição publicada",
                url="https://example.org/r",
            )
            for extra in [0, 1]:
                f.update(referencia=str(T.date() - timedelta(days=dias + extra)))
                item = dict(f, origem=origem, local=False, consultado_em=iso())
                final = dict(sentimento_extra=dict(medidas=[item]))
                self.assertEqual(bool(self.verificar_fonte(f, final)), bool(extra))
                item.update(valor=230)
                self.assertTrue(self.verificar_fonte(f, final))

    def test_funding_e_web(self):
        f = dict(
            chave="P",
            contrato="ATIVO",
            url="https://example.org/p",
            instante=iso(-300),
            funding=0.2,
        )
        atual = dict(f, instante=iso(), funding_relativo_pct=0.1)
        final = dict(derivativos=atual)
        self.assertFalse(self.verificar_fonte(f, final))
        self.assertTrue(self.verificar_fonte(dict(f, instante=iso(-301)), final))
        atual.update(funding_relativo_pct=-0.1)
        self.assertTrue(self.verificar_fonte(f, final))
        self.assertFalse(self.verificar_fonte(dict(chave="W", instante=iso(-36 * 3600))))
        self.assertTrue(self.verificar_fonte(dict(chave="W", instante=iso(-36 * 3600 - 1))))

    def test_recortes_e_intervalos(self):
        now = int(T.timestamp())
        self.d["historico_1m"] = [
            [now - i * 60, 100, 103, 99, 101, 12] for i in [0, 1, 2, 2, 4, 16]
        ]
        tec = ev.recorte(self.d, "tecnico")
        self.assertNotIn("execucao_1m", ev.recorte(self.d, "macro"))
        self.assertEqual(len(tec["execucao_1m"]["velas"]), 2)
        self.assertEqual(len(tec["execucao_1m"]["lacunas"]), 13)
        self.assertEqual(
            ev.diferencas(self.d, dict(preco=98))["anterior_atual"], dict(preco=[98, 100])
        )

    def test_republicacao_nao_renova_a_observacao(self):
        e = dict(
            id="a",
            instante=iso(-120),
            consultado_em=iso(),
            simbolo="AAPL",
            fonte="SEC",
            titulo="Apple anuncia resultado trimestral",
            url="https://sec.gov/a",
        )
        n = dict(e, id="b", fonte="Notícia", url="https://example.org/b", pista=True)
        ctx = dict(docs={"a": dict(e, consultado_em=iso(-90))})
        mesa.checar_eventos([], ctx, dict(eventos=[e, n], contexto={}, status={}), T)
        self.assertEqual(e["latencia_s"], 30)
        self.assertEqual(n["rastro5"]["candidatos_primarios"], ["a"])
        self.assertTrue(n["pista"])

    def test_reddit_nao_guarda_contas(self):
        xs = [
            dict(createdAt=iso(-20), title=f"$AAPL evento {i}", author=f"nomeprivado{i % 6}")
            for i in range(12)
        ]
        res = apify4.normalizar("reddit", "AAPL", xs, T)
        self.assertEqual(res[0]["autores"], 6)
        self.assertNotIn("nomeprivado", json.dumps(res))
        xs[1].pop("author")
        self.assertNotIn("autores", apify4.normalizar("lite", "AAPL", xs, T)[0])

    def test_ambiente_de_analise_sem_credenciais(self):
        with patch.dict(
            os.environ,
            {"GH_TOKEN": "a", "MESA_YOUTUBE_KEY": "b", "MAIL_PASSWORD": "c", "PATH": "d"},
            clear=True,
        ):
            self.assertEqual(analistas.ambiente(), {"PATH": "d"})


class Aplicacao(unittest.TestCase):
    def test_historico_diferido_escapa_html(self):
        h = [
            dict(mercado={}, eventos=[dict(titulo="</script><p>Injetado @FOTOS5@")]),
            dict(mercado={}),
        ]
        html = painel.renderizar(h, {})
        self.assertNotIn("</script><p>Injetado", html)
        self.assertEqual(html.count('id="foto5-0"'), 1)
        self.assertIn("eventos", h[0])
        self.assertNotIn("_adiado5", h[0])

    def test_sincroniza_sem_consulta_nem_simulacao(self):
        marca = ["a.json", 0]
        modos = []

        def executar(modo, **_):
            modos.append(modo)
            return [dict(id=marca[0][:-5], mercado={})], {}

        with servidor.criar(executar, observar=lambda: tuple(marca)) as srv:
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                con = HTTPConnection("127.0.0.1", srv.server_port, timeout=4)
                con.request("GET", "/")
                html = con.getresponse().read().decode()
                token = re.search('"token":"([^"]+)"', html)[1]
                marca[0] = "b.json"
                con.request("GET", "/estado", headers={"X-Mesa": token})
                self.assertEqual(json.loads(con.getresponse().read())["geracao"], 1)
                con.request("GET", "/")
                self.assertIn('"id":"b"', con.getresponse().read().decode())
                con.close()
                self.assertEqual(modos, ["painel", "painel"])
            finally:
                srv.shutdown()
                th.join(2)
