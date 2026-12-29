"""Integração manual V7 em diretório descartável, sem MT5, rede ou execução de IA."""

from contextlib import nullcontext
from datetime import timedelta
import gzip
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cenarios as c
import atualidade7
import mesa
import motor as m
from armazenamento import banco
from armazenamento.test_fluxo import N, O

XP = "PETR4.SA"


def retrato(t):
    ctx = c.contexto(t)
    d = c.mercado(t)["ORLA"]
    d.update(
        simbolo=XP,
        classe="acao_br",
        moeda="BRL",
        fonte="XP MT5",
        oferta7=dict(fonte="XP MT5", instante=m.iso(t - timedelta(seconds=1))),
        oferta_em=m.iso(t - timedelta(seconds=1)),
    )
    return {XP: d}, t, list(ctx["docs"].values()), {}, ctx["ambiente"]


class Manual(TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(TemporaryDirectory(prefix="fluxo V7 ")))
        self.progresso = []
        self.enterContext(patch.dict(os.environ, MESA_MT5="1", MESA_MT5_IA="0", MESA_SERIES5="1"))
        self.enterContext(patch.object(mesa.repositorio7, "RESERVA", 1))
        self.proibidos = [
            self.enterContext(
                patch(nome, side_effect=AssertionError("Dependência externa: " + nome))
            )
            for nome in (
                "socket.socket.connect",
                "socket.getaddrinfo",
                "mesa.analistas.verificar",
                "mesa.analistas.chamar",
                "mesa.radar.recuperar",
            )
        ]
        self.enterContext(patch.object(mesa.social5, "abertura", return_value={}))
        self.enterContext(patch.object(mesa, "agora", return_value=c.T))
        self.sessao = self.enterContext(
            patch.object(mesa.mt5xp, "sessao", side_effect=lambda _: nullcontext())
        )
        self.enterContext(
            patch.object(mesa.mt5xp, "estado", return_value=dict(fonte="XP MT5", estado="teste"))
        )
        self.drenar = self.enterContext(patch.object(mesa.mt5xp, "drenar", return_value=[N, O]))
        self.enterContext(
            patch.object(
                mesa.integracao4,
                "Lote",
                side_effect=lambda *args: nullcontext(SimpleNamespace(social={})),
            )
        )
        self.enterContext(
            patch.object(
                mesa.fluxo4,
                "Rodada",
                side_effect=lambda *args: nullcontext(SimpleNamespace(resumo=lambda: {})),
            )
        )
        self.enterContext(patch.object(mesa, "preparar", side_effect=lambda *args: retrato(c.T)))

    def tearDown(self):
        for bloqueado in self.proibidos:
            bloqueado.assert_not_called()

    def executar(self, modo, amplo=False):
        self.progresso.clear()
        return mesa.executar(
            modo, amplo=amplo, raiz=self.raiz, progresso=lambda n, t: self.progresso.append((n, t))
        )

    def test_painel_sem_historico_nao_dispara_coleta(self):
        h, p = self.executar("painel")
        self.assertEqual(h, [])
        self.assertEqual(p["banco7"]["estado"], "ok")
        self.assertEqual(p["banco7"]["rodadas"], 0)
        self.sessao.assert_not_called()
        self.drenar.assert_not_called()
        self.assertFalse((self.raiz / "Relatorio.json").exists())

    def test_coleta_disco_painel_e_reabertura(self):
        h, p = self.executar("coleta", amplo=True)
        pontos = [n for n, t in self.progresso]
        self.assertEqual(pontos, sorted(pontos))
        self.assertEqual(pontos[-1], 100)
        self.assertTrue(any("SQLite" in t for n, t in self.progresso))
        self.assertEqual(self.sessao.call_args.args[0], mesa.cotacoes.AMPLIADO)
        self.assertEqual(p["modo7"], dict(xp=True, ia_xp=False))
        self.assertNotIn("_raiz7", p)
        db = p["banco7"]
        self.assertEqual(db["estado"], "ok", db["avisos"])
        self.assertEqual(
            [db[k] for k in ("rodadas", "negocios", "ofertas_l1", "votos")], [1, 1, 1, 0]
        )
        r = h[0]
        self.assertEqual(r["mt57"]["estado"], "teste")
        self.assertEqual(r["pulso7"], [])
        self.assertEqual(r["qualidade7"][0]["mediana_s"], 2.0)
        self.assertIn("inteligencia7", r)
        pasta = self.raiz / "historico"
        caminho = pasta / (r["id"] + ".json")
        antes = caminho.read_bytes()
        item = json.loads(antes)["mercado"][XP]
        self.assertEqual(item["oferta7"]["instante"], item["oferta_em"])
        self.assertNotIn("historico_5m", item)
        arquivo = json.loads(gzip.decompress((pasta / r["arquivo_series"]).read_bytes()))
        self.assertEqual(len(arquivo[XP]["historico_5m"]), 242)
        self.assertEqual(json.loads((self.raiz / "Relatorio.json").read_bytes()), [])
        with banco.abrir(self.raiz / "dados" / "mesa.sqlite", leitura=True) as con:
            linha = con.execute("SELECT fonte_oferta,oferta_us-negocio_us FROM retratos").fetchone()
            self.assertEqual(tuple(linha), ("XP MT5", 1_000_000))
        h2, p2 = self.executar("painel")
        self.assertEqual(h2[0]["mercado"][XP]["oferta7"], item["oferta7"])
        self.assertEqual(p2["banco7"]["rodadas_novas"], 0)
        self.assertEqual(self.sessao.call_count, 1)
        self.assertEqual(self.drenar.call_count, 1)
        self.assertEqual(caminho.read_bytes(), antes)
        html = (self.raiz / "Painel.html").read_text(encoding="utf8")
        for campo in [
            "banco7",
            "qualidade7",
            "mt57",
            "inteligencia7",
            "pulso7",
            "oferta7",
            "oferta_em",
        ]:
            self.assertIn('"' + campo + '":', html)
        self.assertNotIn(str(self.raiz), html)

    def test_xp_local_interrompe_antes_de_conectar(self):
        with self.assertRaisesRegex(RuntimeError, "MESA_MT5_IA"):
            self.executar("simulacao", amplo=True)
        self.sessao.assert_not_called()
        self.drenar.assert_not_called()
        self.assertFalse(list((self.raiz / "historico").glob("*.json")))
        self.assertFalse((self.raiz / "dados" / "mesa.sqlite").exists())
        with patch.dict(os.environ, MESA_MT5_IA="1"):
            atualidade7.autorizar("simulacao")
        with patch.dict(os.environ, MESA_MT5="0"):
            atualidade7.autorizar("simulacao")

    def test_sem_banco_relatorio_e_html_continuam(self):
        with patch.object(mesa.repositorio7, "RESERVA", 2**60):
            h, p = self.executar("coleta")
        self.assertEqual(len(h), 1)
        self.assertEqual(p["banco7"]["estado"], "indisponivel")
        self.assertFalse((self.raiz / "dados" / "mesa.sqlite").exists())
        self.assertTrue((self.raiz / "Painel.html").exists())
        _, p2 = self.executar("painel")
        self.assertEqual(p2["banco7"]["rodadas_novas"], 1)
        self.assertEqual(p2["banco7"]["negocios"], 0)

    def test_votacao_ficticia_permite_apenas_memoria_anterior(self):
        r = c.simular()
        r["id"] = c.T.strftime("%Y%m%dT%H%M%S%fZ")
        r["estudos"] = []
        self.drenar.return_value = []
        with patch.dict(os.environ, MESA_MT5="0"), patch.object(mesa, "rodar", return_value=r):
            _, p = self.executar("simulacao")
        db = p["banco7"]
        self.assertEqual(db["estado"], "ok", db["avisos"])
        self.assertEqual((db["teses"], db["votos"]), (6, 30))
        fim = m.hora(r["fim"])
        ler = mesa.repositorio7.memoria
        self.assertEqual(ler(self.raiz, r["versao"], c.SIMBOLOS, fim), {})
        depois = ler(self.raiz, r["versao"], c.SIMBOLOS, fim + timedelta(microseconds=1))
        self.assertEqual(set(depois), set(m.PAPEIS))
        self.assertEqual(
            ler(self.raiz, r["versao"] + "x", c.SIMBOLOS, fim + timedelta(minutes=1)), {}
        )


class Virada(TestCase):
    def test_pulso_posterior_sem_reescrever_retrato(self):
        t = c.T
        d = dict(
            classe="acao_br", selecionado=True, preco=100, instante=m.iso(t - timedelta(seconds=17))
        )
        reg = dict(mercado={XP: dict(d)})
        with (
            patch.object(mesa.mt5xp, "ativo", return_value=True),
            patch.object(mesa.mt5xp, "retrato") as ler,
            patch.object(mesa.mt5xp, "valida", return_value=True),
        ):
            for idade in (-1, 16, 17, 18):
                ler.return_value = dict(
                    fonte="XP MT5", preco=101, instante=m.iso(t - timedelta(seconds=idade))
                )
                self.assertEqual(atualidade7.observar(reg, t), [])
            ler.return_value = dict(fonte="XP MT5", preco=101, instante=m.iso(t))
            self.assertEqual(atualidade7.observar(reg, t)[0]["variacao_pct"], 1)
            self.assertEqual(reg["mercado"][XP], d)
            for base in (None, 0, -100):
                reg["mercado"][XP]["preco"] = base
                self.assertEqual(atualidade7.observar(reg, t), [])

    def test_idade_p95_sem_referencia_nem_futuro(self):
        t = c.T
        dados = {
            str(i): dict(classe="acao_br", instante=m.iso(t - timedelta(seconds=i)))
            for i in range(1, 21)
        }
        dados["futuro"] = dict(classe="acao_br", instante=m.iso(t + timedelta(seconds=30)))
        dados["indice"] = dict(
            classe="acao_br", somente_referencia=True, instante=m.iso(t - timedelta(seconds=300))
        )
        q = atualidade7.qualidade(dict(mercado=dados, inicio=m.iso(t)))[0]
        self.assertEqual((q["total"], q["mediana_s"], q["p95_s"]), (21, 10.5, 19))

    def test_releitura_seletiva_sem_rebaixar_xp(self):
        t = c.T.replace(minute=5, second=15)
        anterior = dict(
            classe="acao_us",
            sessao="regular",
            instante=m.iso(t - timedelta(seconds=3)),
            fim_5m=m.iso(t - timedelta(seconds=315)),
            social={"mencoes": 1},
            sentimento_extra={"fonte": "teste"},
        )
        dados = {s: dict(anterior) for s in (XP, "AAPL", "NVDA", "TSLA", "MSFT")}
        dados["TSLA"]["divergencia"] = True
        dados["MSFT"]["instante"] = m.iso(t - timedelta(minutes=8))
        novo = dict(instante=m.iso(t), fim_5m=m.iso(t - timedelta(seconds=15)))
        with (
            patch.object(mesa.mt5xp, "ativo", return_value=True),
            patch.object(mesa.cotacoes, "coletar", return_value={"AAPL": novo}) as coletar,
            patch.object(mesa.radar, "medir_mercado") as medir,
        ):
            self.assertEqual(atualidade7.virada(dados, ["NVDA"], t, Mock(n=50)), 1)
        coletar.assert_called_once_with(["AAPL"])
        medir.assert_called_once_with(dados)
        self.assertEqual(dados["AAPL"]["social"], anterior["social"])
        self.assertEqual(dados["AAPL"]["sentimento_extra"], anterior["sentimento_extra"])
        self.assertEqual(dados["AAPL"]["releitura"]["fim_5m"], anterior["fim_5m"])
        self.assertEqual(dados[XP], anterior)
