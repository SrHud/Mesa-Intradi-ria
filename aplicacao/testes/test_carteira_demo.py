"""Testes offline da carteira descartável. Nenhum terminal é inicializado."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demonstracao import carteira_demo as c

A = "a" * 32
B = "b" * 32
T = 1768500164.125
S = "EURUSD"


def cotacao(t=T, bid=99.99, ask=100.0, simbolo=S, **kwargs):
    return dict(
        simbolo=simbolo, classe="forex", apto=True, tick_utc_s=t, bid=bid, ask=ask, **kwargs
    )


def amostra(*linhas, conta=A):
    return dict(
        ok=True,
        conta_id=conta,
        relogio=dict(estado="confirmado", confirmacoes=3),
        instrumentos=list(linhas) or [cotacao()],
    )


def voto(a):
    return dict(agente=a, decisao="aprovar", motivo="Critérios confirmados.")


def proposta(autor="macro", simbolo=S, **kwargs):
    p = dict(
        autor=autor,
        simbolo=simbolo,
        lado="compra",
        entrada=100.0,
        stop=99.0,
        alvo=103.0,
        aprovada=True,
        motivo="Teste de entrada.",
        votos=[voto(a) for a in c.AUTORES if a != autor],
        auxiliares=[voto(a) for a in c.APOIO],
        evidencias=[dict(instante_s=T - 10, fonte="Teste", motivo="Nota de teste")],
    )
    p.update(kwargs)
    return p


def analise(*ps):
    return dict(
        agentes=[dict(id=a, relatorio="Amostra") for a in c.EQUIPE],
        propostas=list(ps),
        pareceres_ia={"validos": 6},
    )


def trajeto(*ticks, ancora=(T, 99.99, 100.0)):
    fim, bid, ask = ticks[-1]
    return cotacao(
        fim, bid, ask, desde_s=ancora[0], ancora=ancora, ticks=list(ticks), completo=True
    )


class Carteira(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory(prefix="testes de carteira ")))
        self.arq = self.pasta / "dados" / "demo.sqlite"

    def abrir(self, p=None, conta=A, t=T):
        return c.registrar(self.arq, amostra(cotacao(t), conta=conta), analise(p or proposta()), t)

    def seguir(self, d, conta=A):
        return c.registrar(self.arq, amostra(d, conta=conta), agora_s=d["tick_utc_s"])

    def test_leitura_vazia_sem_criar_base(self):
        r = c.resumo(self.arq)
        self.assertEqual((r["saldo"], r["patrimonio"], r["abertas"]), (10000, 10000, 0))
        self.assertEqual(len(r["agentes"]), 10)
        self.assertEqual(c.desde(self.arq), {})
        self.assertFalse(self.arq.exists())

    def test_bloqueios_e_contagem_de_pareceres(self):
        for k in range(14):
            p = proposta()
            a = amostra(cotacao(T + k))
            doc = analise(p)
            match k:
                case 0:
                    p["votos"][0]["decisao"] = "vetar"
                case 1:
                    p["votos"][2]["decisao"] = "abster"
                case 2:
                    p["votos"][2]["agente"] = p["autor"]
                case 3:
                    p["votos"][2] = p["votos"][3]
                case 4:
                    p["votos"].pop()
                case 5:
                    p["evidencias"] = []
                case 6:
                    p["evidencias"][0]["instante_s"] = T + 100
                case 7:
                    p["auxiliares"][0].update(decisao="vetar")
                case 8:
                    p.update(objecoes=["Sem resposta"])
                case 9:
                    p["votos"][1]["motivo"] = ""
                case 10:
                    doc["agentes"].pop()
                case 11:
                    p["alvo"] = 102.0001
                case 12:
                    p.update(stop=90, alvo=130, exposicao_pct=10)
                case 13:
                    p.update(validade_s=T + 2000)
            r = c.registrar(self.arq, a, doc, T + k)
            self.assertEqual(r["abertas"], 0, k)
        self.assertEqual(
            (r["rejeitadas"], r["propostas"], r["vetos"], r["abstencoes"]), (14, 14, 2, 1)
        )
        self.assertTrue(all(x["fechadas"] == 0 for x in r["agentes"]))
        self.assertEqual(next(x for x in r["agentes"] if x["id"] == "quantitativo")["votos"], 0)

    def test_relogio_inseguro_futuro_atrasado_ou_ativo_inapto(self):
        for i in range(5):
            t = T + i
            d = cotacao(t)
            a = amostra(d)
            a["consulta_utc"] = str(t)
            if i == 0:
                a["relogio"]["estado"] = "divergente"
            if i == 1:
                d.update(apto=False)
            if i == 2:
                d.update(tick_utc_s=t - 15.01)
            if i == 3:
                d.update(tick_utc_s=t + 1)
            if i == 4:
                d.update(bid=100.1)
            r = c.registrar(self.arq, a, analise(proposta()), t)
            self.assertFalse(r["abertas"], i)
        self.assertEqual(r["rejeitadas"], 5)

    def test_liquida_por_primeiro_tick_stop_com_salto_adverso(self):
        r = self.abrir()
        self.assertEqual((r["abertas"], r["fechadas"], r["aprovadas"]), (1, 0, 1))
        self.assertEqual((r["votos"], r["avaliacoes"]), (5, 9))
        self.assertAlmostEqual(r["resultado_aberto"], -0.5)
        self.assertEqual(c.desde(self.arq), {S: T})
        r = self.seguir(trajeto([T + 7, 98.8, 98.81], [T + 11, 104.0, 104.01]))
        self.assertEqual(c.desde(self.arq), {})
        f = r["historico"][0]
        self.assertEqual((f["estado"], f["saida"], f["fechamento_s"]), ("stop", 98.8, T + 7))
        self.assertAlmostEqual(f["resultado"], -12.4)
        self.assertAlmostEqual(f["r"], -12.4 / 10.4)
        self.assertAlmostEqual(r["saldo"], 9987.6)
        self.assertEqual(r["acerto_pct"], 0)
        self.assertEqual(sum(x["fechadas"] for x in r["agentes"]), 1)

    def test_venda_sai_pelo_ask_e_alvo_nao_bonus(self):
        p = proposta(lado="venda", entrada=99.99, stop=101.0, alvo=97.0)
        self.abrir(p)
        r = self.seguir(trajeto([T + 1, 96.99, 97.01], [T + 7, 96.1, 96.3]))
        f = r["historico"][0]
        self.assertEqual((f["estado"], f["saida"], f["fechamento_s"]), ("alvo", 97, T + 7))
        self.assertGreater(r["r_medio"], 2)
        self.assertEqual(r["acerto_pct"], 100)

    def test_lacuna_antes_de_expirar_pode_ser_recuperada(self):
        self.abrir()
        r = self.seguir(cotacao(T + 9, 90, 91, completo=False))
        self.assertTrue(r["posicoes"][0]["lacuna"])
        self.assertEqual(c.desde(self.arq), {S: T})
        r = self.seguir(trajeto([T + 5, 103, 104], [T + 9, 90, 91], [T + 12, 90, 91]))
        self.assertEqual((r["ganhos"], r["inconclusivas"]), (1, 0))

    def test_lacuna_expirada_nao_inventa_saida_ou_ganho(self):
        self.abrir()
        r = self.seguir(cotacao(T + 1801, bid=116, ask=117, completo=False))
        self.assertEqual((r["inconclusivas"], r["fechadas"], r["saldo"]), (1, 0, 10000))
        self.assertIsNone(r["acerto_pct"])
        self.assertIsNone(r["historico"][0]["saida"])
        self.assertIsNone(r["historico"][0]["resultado"])
        self.assertGreater(r["risco_dia_pct"], 0)

    def test_fim_de_janela_sem_salto(self):
        self.abrir()
        ticks = [[T + i, 100.2, 100.3] for i in range(30, 1830, 30)]
        r = self.seguir(trajeto(*ticks))
        self.assertEqual(r["historico"][0]["estado"], "tempo")
        self.assertAlmostEqual(r["resultado"], 1.6)

    def test_ancora_ausente_ou_dados_finais_divergentes(self):
        self.abrir()
        d = trajeto([T + 1, 90, 91])
        d["ancora"] = [T, 98, 99]
        self.assertTrue(self.seguir(d)["posicoes"][0]["lacuna"])
        d = trajeto([T + 1, 90, 91])
        d["bid"] = 89
        self.assertTrue(self.seguir(d)["posicoes"][0]["lacuna"])
        self.assertEqual(c.desde(self.arq), {S: T})

    def test_troca_contas_recorta_na_propria_marca(self):
        self.abrir()
        self.abrir(conta=B, t=T + 4)
        self.assertEqual(c.desde(self.arq), {S: T})
        self.assertEqual(c.desde(self.arq, B), {S: T + 4})
        r = self.seguir(
            trajeto([T + 1, 95, 96], [T + 4, 99.99, 100.0], [T + 5, 103.0, 104.0]), conta=B
        )
        self.assertEqual((r["ganhos"], r["perdas"]), (1, 0))
        self.assertEqual(c.resumo(self.arq, A)["abertas"], 1)
        self.assertEqual(c.desde(self.arq), {S: T})

    def test_multiplas_posicoes_budget_e_limite_diario(self):
        outro = "GBPUSD"
        r = c.registrar(
            self.arq,
            amostra(cotacao(), cotacao(simbolo=outro)),
            analise(proposta(exposicao_pct=6), proposta("risco", outro, exposicao_pct=5)),
            T,
        )
        self.assertEqual((r["abertas"], r["rejeitadas"]), (1, 1))
        r = self.seguir(trajeto([T + 1, 70, 71]))
        self.assertEqual(r["risco_disponivel_pct"], 0)
        self.assertEqual(self.abrir(t=T + 3)["abertas"], 0)
        self.assertEqual(self.abrir(t=T + 86400)["abertas"], 1)

    def test_teto_em_duas_posicoes_e_mesma_marca(self):
        outro = "GBPUSD"
        a = amostra(cotacao(), cotacao(simbolo=outro))
        r = c.registrar(
            self.arq,
            a,
            analise(proposta(exposicao_pct=6), proposta("risco", outro, exposicao_pct=4)),
            T,
        )
        self.assertEqual((r["abertas"], r["exposicao_pct"]), (2, 10))
        r = c.registrar(self.arq, a, agora_s=T + 1)
        self.assertFalse(any(p["lacuna"] for p in r["posicoes"]))
        r = c.registrar(self.arq, {"ok": False}, agora_s=T + 1)
        self.assertEqual((r["abertas"], r["rodadas"]), (0, 0))
        self.assertEqual(c.resumo(self.arq, A)["abertas"], 2)

    def test_relatorio_ia_sem_proposta_e_sem_credenciais(self):
        doc = analise()
        doc["pareceres_ia"]["login"] = "privado"
        doc["server"] = "privado"
        r = c.registrar(self.arq, amostra(), doc, T)
        self.assertEqual((r["rodadas"], r["propostas"]), (1, 0))
        self.assertNotIn("privado", str(r))
        self.assertNotIn(A, str(r))
        self.assertEqual(c.resumo(self.arq)["ultima_analise"]["pareceres_ia"], {"validos": 6})
        self.assertNotIn(b"privado", self.arq.read_bytes())

    def test_concorrencia_mesma_amostra_sem_duplicacao(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            lotes = list(pool.map(lambda _: self.abrir(), range(8)))
        self.assertEqual(lotes[-1]["rodadas"], 1)
        self.assertEqual(c.resumo(self.arq)["propostas"], 1)
        with closing(sqlite3.connect(self.arq)) as db:
            self.assertEqual(db.execute("pragma integrity_check").fetchone()[0], "ok")
            self.assertFalse(db.execute("pragma foreign_key_check").fetchall())

    def test_base_estranha_preservada(self):
        self.arq.parent.mkdir()
        with closing(sqlite3.connect(self.arq)) as db:
            db.execute("CREATE TABLE externa (n INT)")
        antes = self.arq.read_bytes()
        with self.assertRaises(ValueError):
            self.abrir()
        self.assertEqual(antes, self.arq.read_bytes())
