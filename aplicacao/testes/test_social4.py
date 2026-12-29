"""Provas locais do contrato social. Nunca usam chaves ou chamadas reais."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import social4 as s


def pagina(linhas, *, total=None, numero=1, paginas=1):
    return dict(
        current_page=numero,
        count=len(linhas) if total is None else total,
        pages=paginas,
        results=[
            dict(ticker=t, mentions=n, mentions_24h_ago=b, rank=i)
            for i, (t, n, b) in enumerate(linhas, 1)
        ],
    )


def dados_x(url, token):
    assert token == "simulada"
    fim = s._data(s_params(url)["end_time"][0])
    linhas = []
    for i, n in enumerate([1] * 5 + [2] * 5):
        d = fim - timedelta(minutes=10 - i)
        linhas.append(dict(start=s._iso(d), end=s._iso(d + timedelta(minutes=1)), tweet_count=n))
    return dict(data=linhas[::-1], meta={"total_tweet_count": 15})


def s_params(url):
    from urllib.parse import parse_qs, urlsplit

    return parse_qs(urlsplit(url).query)


class TestSocial(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(s, "REDDIT", tmp / "reddit_agregado.json"))
        self.agora = datetime.now(UTC)
        self.enterContext(patch.dict(os.environ, MESA_X_ATIVAR="0", X_BEARER_TOKEN="simulada"))
        self.apis = self.enterContext(
            patch.object(s, "_baixar", side_effect=AssertionError("Sem chamadas externas"))
        )
        self.stream = self.enterContext(
            patch.object(s, "_fluxo", return_value=({}, "Canal ausente"))
        )
        self.enterContext(patch.object(s, "sleep"))

    def test_coleta_universo_e_ausencia_nao_e_zero(self):
        def provider(url):
            if url.endswith("all-crypto"):
                return pagina([("BTC.X", 0, 3), ("SOL.X", 1, None), ("BCH.X", 18, 1)])
            return pagina([("NVDA", 10, 5), ("SPY", 201, 20), ("PETR4.SA", 90, 17)])

        self.apis.side_effect = provider
        self.stream.return_value = (
            dict(posts=12, disponivel=True, segundos=10, totais={"NVDA": 0, "BTC-USD": 1}),
            "12 posts",
        )
        notify = []
        r = s.coletar(
            ["NVDA", "SPY", "BTC-USD", "SOL-USD", "BCH-USD", "AAPL", "PETR4.SA", "NVDA", "INVÁLIDO"],
            notify.append,
        )
        a = r["ativos"]
        self.assertEqual(r["cobertura"], dict(total=7, encontrados=5, alertas=1))
        self.assertEqual(set(notify), set(r["fontes"]))
        self.assertEqual(a["NVDA"]["razao"], 2)
        self.assertTrue(a["NVDA"]["alerta"])
        self.assertEqual(a["NVDA"]["bluesky"], 0)
        self.assertIsNone(a["NVDA"]["sentimento"])
        self.assertEqual(a["BTC-USD"]["bluesky"], 1)
        self.assertEqual(a["BTC-USD"]["mencoes"], 0)
        self.assertFalse(a["SPY"]["alerta"])
        self.assertFalse(a["BCH-USD"]["alerta"])
        self.assertIsNone(a["SOL-USD"]["razao"])
        self.assertEqual(a["PETR4.SA"]["status"], "Fora do recorte")
        self.assertIsNone(a["PETR4.SA"]["mencoes"])
        self.assertIsNone(a["AAPL"]["mencoes"])
        self.assertIsNone(a["AAPL"]["bluesky"])
        self.assertNotIn("simulada", json.dumps(r, allow_nan=False))

    def test_tempestade_de_falhas_nao_expoe_detalhe_nem_inventa_atividade(self):
        self.apis.side_effect = OSError("X_BEARER_TOKEN=simulada")
        self.stream.side_effect = subprocess.TimeoutExpired("interna", 15)
        r = s.coletar(["AAPL", "BTC-USD"])
        self.assertIsNone(r["bluesky"]["posts"])
        self.assertFalse(r["bluesky"]["disponivel"])
        self.assertNotIn("simulada", json.dumps(r))
        for a in r["ativos"].values():
            self.assertEqual(a["status"], "Indisponível")
            self.assertFalse(a["alerta"])
            self.assertIsNone(a["mencoes"])

    def test_dados_inconsistentes_isolados_por_mercado(self):
        for ruim in [
            pagina([("AAPL", True, 10)]),
            pagina([("AAPL", -1, 10)]),
            pagina([("AAPL", 80, 10), ("AAPL", 60, 10)]),
            pagina([("AAPL", 80, 10)], total=50),
            pagina([("AAPL", 80, 10)], numero=2),
            pagina([("AAPL", 80, 10)], paginas=120),
        ]:
            with self.subTest(ruim=ruim):
                self.apis.side_effect = lambda url: (
                    ruim if url.endswith("all-stocks") else pagina([("BTC.X", 31, 14)])
                )
                a = s.coletar(["AAPL", "BTC-USD"])["ativos"]
                self.assertEqual(a["AAPL"]["status"], "Indisponível")
                self.assertTrue(a["BTC-USD"]["alerta"])

    def test_paginacao_recusa_recorte_incompleto(self):
        self.apis.side_effect = [
            pagina([("AAPL", 80, 10)], total=2, paginas=2),
            pagina([("MSFT", 80, 10)], total=3, numero=2, paginas=2),
        ]
        r = s.coletar(["AAPL", "MSFT"])
        self.assertEqual(r["cobertura"]["encontrados"], 0)
        self.assertEqual(r["cobertura"]["alertas"], 0)

    def test_importacao_com_repeticao_e_saldo_condicional(self):
        def amostra(ticker, originais, minutos=0, **kwargs):
            return dict(
                simbolo=ticker, originais=originais, mencoes=20,
                fim=s._iso(self.agora - timedelta(minutes=minutos)), **kwargs
            )

        dados = [
            amostra("NVDA", 16, 30, otimistas=12, pessimistas=2),
            amostra("AAPL", 10, otimistas=15, pessimistas=2),
            amostra("BTC-USD", 17),
            amostra("MSFT", 18, 31),
            amostra("SPY", 20, -1),
        ]
        s.REDDIT.write_text(json.dumps(dados), encoding="utf-8")
        a, _ = s._agregado(self.agora)
        self.assertEqual(a["NVDA"]["sentimento"], 50)
        self.assertFalse(a["NVDA"]["risco_repeticao"])
        self.assertIsNone(a["AAPL"]["sentimento"])
        self.assertTrue(a["AAPL"]["risco_repeticao"])
        self.assertEqual(a["AAPL"]["repeticao_pct"], 50)
        self.assertIsNone(a["BTC-USD"]["sentimento"])
        self.assertNotIn("MSFT", a)
        self.assertNotIn("SPY", a)

    def test_importacao_protege_a_saida_de_dados_brutos_e_duplicados(self):
        row = dict(simbolo="NVDA", originais=12, mencoes=13, fim=s._iso(self.agora), texto="privado")
        s.REDDIT.write_text(json.dumps([row]), encoding="utf-8")
        self.assertNotIn("privado", json.dumps(s._agregado(self.agora)))
        for parcial in ([row, row], [dict(row, mencoes=9)], [dict(row, otimistas=9, pessimistas=6)]):
            s.REDDIT.write_text(json.dumps(parcial), encoding="utf-8")
            with self.assertRaises(ValueError):
                s._agregado(self.agora)

    def test_x_requer_adesao_chave_e_lista_limitada(self):
        os.environ["MESA_X_SIMBOLOS"] = "NVDA"
        for ajuste in [
            {"MESA_X_ATIVAR": "0"},
            {"MESA_X_ATIVAR": "1", "X_BEARER_TOKEN": ""},
            {"MESA_X_ATIVAR": "1", "MESA_X_SIMBOLOS": "NVDA,FORA"},
            {"MESA_X_ATIVAR": "1", "MESA_X_SIMBOLOS": ",".join(s.c.AMPLIADO[:8])},
        ]:
            with patch.dict(os.environ, ajuste):
                self.assertEqual(s._x(s.c.AMPLIADO, self.agora)[0], {})
        self.apis.assert_not_called()

    def test_x_duas_janelas_completas_e_uma_chamada_por_ativo(self):
        self.apis.side_effect = dados_x
        with patch.dict(os.environ, MESA_X_ATIVAR="1", MESA_X_SIMBOLOS="NVDA,NVDA,MSFT"):
            a, _ = s._x(["NVDA"], self.agora)
        self.assertEqual(a["NVDA"]["atual"], 10)
        self.assertEqual(a["NVDA"]["anterior"], 5)
        self.assertTrue(a["NVDA"]["alerta"])
        self.apis.assert_called_once()
        url = self.apis.call_args.args[0]
        self.assertNotIn("simulada", url)
        self.assertEqual(s_params(url)["query"], ["$NVDA -is:retweet"])

    def test_x_falta_um_minuto_sem_alerta(self):
        def incompleto(url, token):
            dados = dados_x(url, token)
            dados["data"].pop()
            return dados

        self.apis.side_effect = incompleto
        with patch.dict(os.environ, MESA_X_ATIVAR="1", MESA_X_SIMBOLOS="NVDA"):
            a, _ = s._x(["NVDA"], self.agora)
        self.assertEqual(a, {})

    @unittest.skipUnless(shutil.which("node"), "Node.js não instalado")
    def test_filtro_bluesky_uma_contagem_por_tema(self):
        programa = """
        const f=require('./stream_social.cjs').filtro(['BTC-USD','PETR4.SA','SOL-USD','AAPL'])
        f.somar('Bitcoin BTC $BTC Petrobras PETR4 e muito sol')
        f.somar('$AAPL $AAPL')
        console.log(JSON.stringify(f.totais))
        """
        raw = subprocess.check_output(
            ["node", "-e", programa], cwd=Path(s.__file__).parent, timeout=4
        )
        self.assertEqual(json.loads(raw), {"BTC-USD": 1, "PETR4.SA": 1, "SOL-USD": 0, "AAPL": 1})


if __name__ == "__main__":
    unittest.main()
