import unittest, os, json, tempfile
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest.mock import patch
import motor as m
import fontes
import integracao4
import canais4
import apify4
import auditoria
import analistas
import social4
import cotacoes

T = datetime(2026, 12, 28, 5, 45, tzinfo=UTC)


class TestesMesaV4(unittest.TestCase):
    def test_sessao_bloqueada_com_relogio_original(self):
        original = dict(
            classe="acao_us",
            sessao="fora",
            valido=False,
            inicio_sessao=m.iso(T + timedelta(hours=7)),
            recebido_em=m.iso(T - timedelta(minutes=7)),
            instante=m.iso(T - timedelta(days=1)),
            preco=14,
        )
        h = [dict(versao="4.abcd", amplo=True, mercado={"AAPL": original})]
        x = integracao4.fechados(h, T, ["AAPL"])["AAPL"]
        self.assertEqual(x["instante"], original["instante"])
        self.assertFalse(m.checar({"AAPL": x}, T, m.parametros())["AAPL"]["valido"])
        self.assertFalse(integracao4.fechados(h, T + timedelta(minutes=24), ["AAPL"]))
        original["inicio_sessao"] = m.iso(T + timedelta(minutes=7))
        self.assertFalse(integracao4.fechados(h, T, ["AAPL"]))

    def test_renovacao_da_vela_usa_relogio_da_mesa(self):
        x = cotacoes._inicial("BTC-USD")
        x.update(
            classe="cripto",
            preco=90,
            instante=m.iso(T - timedelta(seconds=15)),
            erro="",
            sessao="continua",
            fim_5m=m.iso(T - timedelta(seconds=300)),
            barras=10,
            ohlcv_5m=[[1, 2, 1, 2, 2]] * 10,
        )
        r = m.checar({"BTC-USD": x}, T, m.parametros())["BTC-USD"]
        self.assertFalse(r["valido"])
        self.assertIn("vela", r["motivo"])

    def test_fontes_no_pedido_sem_regra_b(self):
        ctx = {
            "agora": T,
            "cfg": m.parametros(),
            "ambiente": {},
            "posicoes": [],
            "memorias": {},
            "docs": {},
            "status_fontes": {"Agenda BLS": "Indisponível (HTTP 403)"},
        }
        a = analistas.pedido("macro", ctx, {})
        self.assertIn("Agenda BLS", a)
        self.assertNotIn("regimes_excluidos", a)
        self.assertIn(
            "regimes_excluidos", analistas.pedido("macro", dict(ctx, variante="Teste B"), {})
        )

    def test_segredos_nao_chegam_a_ia(self):
        keys = (
            "APIFY_TOKEN",
            "X_BEARER_TOKEN",
            "APCA_API_KEY_ID",
            "TWELVE_DATA_API_KEY",
            "APCA_API_SECRET_KEY",
        )
        with patch.dict(os.environ, {k: "example-test" for k in keys}):
            for k in keys:
                self.assertNotIn(k, analistas.ambiente())

    def test_rede_nao_pode_sustentar_prova_w(self):
        f = dict(
            chave="W",
            url="https://old.reddit.com/r/stocks/",
            simbolo="NVDA",
            trecho="NVIDIA registra dez por cento de alta na semana.",
            instante=m.iso(T),
        )
        with self.assertRaisesRegex(ValueError, "Rede social"):
            auditoria.provar(
                f,
                dict(simbolo="NVDA", valido=True),
                {},
                [dict(url=f["url"], conteudo=f["trecho"], publicado=f["instante"])],
                T,
                "noticias",
            )

    def test_arquivo_vencido_pela_hora_original(self):
        with tempfile.TemporaryDirectory() as pasta, patch.object(apify4, "DIR", Path(pasta)):
            item = dict(
                title="NVIDIA teste",
                publishedAt=m.iso(T - timedelta(minutes=119)),
                url="https://example.org/stock",
            )
            self.assertEqual(1, apify4.gravar("noticias", "NVDA", [item], T))
            self.assertEqual([], apify4.disponiveis(T + timedelta(minutes=5), ["NVDA"])[0])

    def test_agenda_codigos_de_pais(self):
        for cur, expected in [("USD", "US"), ("GBP", "GB"), ("BRL", "BR"), ("EUR", "EU")]:
            item = dict(importance="high", currency=cur, name="Decisão", occurrence_time=m.iso(T))
            self.assertEqual(expected, apify4.normalizar("agenda", "NVDA", [item], T)[0]["pais"])

    def test_opiniao_explicita_sem_texto_persistente(self):
        with (
            tempfile.TemporaryDirectory() as pasta,
            patch.object(apify4, "DIR", Path(pasta)),
            patch.object(social4, "REDDIT", Path(pasta) / "reddit_agregado.json"),
        ):
            items = [
                {"title": f"I am bullish on NVIDIA {j}", "createdAt": m.iso(T)} for j in range(12)
            ]
            items += [
                {"title": f"I am bearish on NVIDIA {j}", "createdAt": m.iso(T)} for j in range(8)
            ]
            apify4.gravar("reddit", "NVDA", items, T)
            self.assertNotIn("bullish", social4.REDDIT.read_text())
            self.assertEqual(20, social4._agregado(T)[0]["NVDA"]["sentimento"])

    def test_yt_rejeita_canal_diferente(self):
        with self.assertRaises(ValueError):
            canais4._video("YouTube · Fed", b"<feed><channelId>OUTRO</channelId></feed>", T)

    def test_release_publicacao_anterior_e_identidade(self):
        nome = "GitHub · Bitcoin"
        d = dict(
            html_url="https://github.com/bitcoin/bitcoin/releases/tag/v99",
            published_at=m.iso(T),
            tag_name="v99",
        )
        self.assertEqual(canais4._release(nome, json.dumps(d), T)[0]["simbolo"], "BTC-USD")
        self.assertFalse(canais4._release(nome, json.dumps(d), T - timedelta(minutes=1)))
        d["html_url"] = "https://github.com/outro/repo/releases/tag/v99"
        with self.assertRaises(ValueError):
            canais4._release(nome, json.dumps(d), T)

    def test_pista_nao_libera_risco(self):
        status = {"Agenda Fed": "1 registro", "Fed mensal": "1 registro"}
        e = dict(simbolo="SOL-USD", canal="incidente", critico=True, pista=True, fonte="Solana")
        self.assertTrue(fontes.vetos("SOL-USD", T, T + timedelta(minutes=30), [e], status))
        self.assertFalse(fontes.vetos("BTC-USD", T, T + timedelta(minutes=30), [e], status))
