"""Contratos de pesquisa V8. Somente operações nos SQLite temporários, sem MT5."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from demonstracao import carteira_demo as c, pesquisa8
from test_carteira_demo import A, B, T, S, analise, amostra, cotacao, proposta, trajeto


def rejeitada(t=T, autor="macro", **kwargs):
    p = proposta(
        autor=autor,
        aprovada=False,
        estrategia="Rompimento",
        tick_utc_s=t,
        validade_s=t + 1800,
        custo_bps=4.0,
    )
    p["votos"][0]["decisao"] = "vetar"
    p["votos"][1]["decisao"] = "abster"
    p["auxiliares"][1]["decisao"] = "vetar"
    p.update(kwargs)
    return p


def estudo(*ps, modo="local", obs=()):
    return dict(analise(), pesquisa=list(ps), hipoteses=list(obs), modo=modo)


class Pesquisa(TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(TemporaryDirectory(prefix="pesquisa sem conta ")))
        self.arq = self.raiz / "demo.sqlite"

    def iniciar(self, *ps, t=T, conta=A, modo="local"):
        return c.registrar(
            self.arq,
            amostra(cotacao(t), conta=conta),
            estudo(*(ps or [rejeitada(t)]), modo=modo),
            t,
        )

    def seguir(self, d, conta=A):
        return c.registrar(self.arq, amostra(d, conta=conta), agora_s=d["tick_utc_s"])

    def intacta(self, r):
        self.assertEqual(
            (r["saldo"], r["patrimonio"], r["resultado"], r["exposicao_pct"], r["risco_dia_pct"]),
            (10000, 10000, 0, 0, 0),
        )
        self.assertEqual((r["propostas"], r["votos"], r["abertas"], r["fechadas"]), (0, 0, 0, 0))

    def test_coorte_liquida_e_veto_sem_creditar_operacao(self):
        r = self.iniciar()
        self.intacta(r)
        self.assertEqual(c.desde(self.arq), {S: T})
        self.assertIsNone(r["pesquisa"]["r_medio"])
        self.assertEqual(r["pesquisa"]["posicoes"][0]["autor"], "macro")
        marcado = self.seguir(trajeto([T + 1, 100.4, 100.5]))
        self.assertIsNone(marcado["pesquisa"]["posicoes"][0]["r"])
        r = self.seguir(trajeto([T + 1, 100.4, 100.5], [T + 6, 98.8, 98.9], [T + 7, 104, 105]))
        self.intacta(r)
        q = r["pesquisa"]
        self.assertEqual((q["fechadas"], q["perdas"], q["alvo_pct"]), (1, 1, 0))
        self.assertEqual(q["historico"][0]["saida"], 98.8)
        self.assertAlmostEqual(q["r_medio"], -1.24 / 1.04)
        self.assertAlmostEqual(q["r_medio_so_spread"], -1.2)
        self.assertAlmostEqual(q["grupos"][0]["r_medio"], q["r_medio"])
        self.assertEqual(q["grupos"][0]["dias"], 1)
        self.assertEqual(sum(x["vetos_com_perda"] for x in q["revisores"]), 2)
        self.assertEqual(sum(x["abstencoes"] for x in q["revisores"]), 1)
        self.assertEqual(c.desde(self.arq), {})
        self.assertIsNone(c.resumo(self.arq, A, T + 5)["pesquisa"]["r_medio"])

    def test_alvo_hipotetico_venda_e_piso_sem_reducao(self):
        self.iniciar(rejeitada(lado="venda", entrada=99.99, alvo=98.0, stop=101.0, custo_bps=0))
        q = self.seguir(trajeto([T + 1, 97.9, 98.1], [T + 3, 97.5, 97.6]))["pesquisa"]
        x = q["historico"][0]
        self.assertEqual((x["estado"], x["saida"], x["fechamento_s"]), ("alvo", 98.0, T + 3))
        self.assertAlmostEqual(x["custo_total_bps"], 5)
        self.assertLess(x["r"], x["r_so_spread"])
        self.assertEqual((q["alvos"], q["alvo_pct"], q["acerto_pct"]), (1, 100, 100))
        self.assertEqual(sum(x["vetos_com_ganho"] for x in q["revisores"]), 2)

    def test_tempo_positivo_nao_conta_como_alvo(self):
        p = rejeitada(validade_s=T + 20, alvo=101.5, custo_bps=9)
        p.pop("votos")
        p.pop("auxiliares")
        self.iniciar(p)
        q = self.seguir(trajeto([T + 20, 100.6, 100.7]))["pesquisa"]
        self.assertEqual((q["fechadas"], q["ganhos"], q["alvo_pct"], q["revisores"]), (1, 1, 0, []))
        self.assertAlmostEqual(q["r_medio"], 0.51 / 1.09)

    def test_experimento_sem_votacao_nao_alimenta_grupo_do_professor(self):
        self.iniciar(rejeitada(origem="experimental", alvo=101.5))
        q = self.seguir(trajeto([T + 3, 102, 102.2]))["pesquisa"]
        self.assertEqual((q["grupos"], q["revisores"]), ([], []))
        self.assertEqual(q["grupos_experimentais"][0]["fechadas"], 1)
        self.assertEqual(q["historico"][0]["origem"], "experimental")

    def test_aprovacao_redundante_nao_conta_como_rejeicao_medida(self):
        p = rejeitada(bloqueios=["Exposição já reservada por outra tese sobre o mesmo ativo."])
        q = self.iniciar(p, rejeitada(autor="tecnico", duplicada_exposicao=True))["pesquisa"]
        self.assertEqual((q["propostas"], q["revisores"]), (0, []))
        self.assertEqual(c.desde(self.arq), {})

    def test_integracao_entre_dez_mandatos_e_carteiras(self):
        from demonstracao import agentes_demo
        from test_agentes_demo import cenario, T as agora

        for completa in (True, False):
            with self.subTest(completa=completa):
                arquivo = self.raiz / f"cenario-{completa}.sqlite"
                amostra_demo, contexto = cenario()
                contexto["carteira"] = c.resumo(arquivo, amostra_demo["conta_id"], agora)
                if not completa:
                    contexto["noticias"] = {}
                leitura = agentes_demo.analisar(amostra_demo, contexto, agora)
                r = c.registrar(arquivo, amostra_demo, leitura, agora)
                self.assertEqual(len(r["agentes"]), 10)
                self.assertEqual(r["abertas"], int(completa))
                self.assertEqual(r["pesquisa"]["abertas"], 0 if completa else 5)
                if not completa:
                    self.assertTrue(r["pesquisa"]["observacoes"])
                    self.assertEqual(r["exposicao_pct"], 0)

    def test_lacuna_recuperavel_e_inconclusiva_ao_vencer(self):
        self.iniciar()
        r = self.seguir(cotacao(T + 4, 90, 91, completo=False))
        self.assertTrue(r["pesquisa"]["posicoes"][0]["lacuna"])
        self.assertEqual(c.desde(self.arq), {S: T})
        r = self.seguir(cotacao(T + 1801, 90, 91, completo=False))
        self.intacta(r)
        q = r["pesquisa"]
        self.assertEqual((q["inconclusivas"], q["fechadas"]), (1, 0))
        self.assertIsNone(q["r_medio"])
        self.assertIsNone(q["historico"][0]["saida"])
        self.assertIsNone(q["historico"][0]["r_so_spread"])

    def test_observacao_sem_niveis_nao_fabrica_lado_ou_resultado(self):
        h = dict(
            simbolo=S,
            autor="tecnico",
            etapa="observacao",
            motivo="Sem pivô confirmado",
            entrada=None,
            alvo=None,
            stop=None,
            login="restrito",
        )
        a = estudo(obs=[h, h])
        q = c.registrar(self.arq, amostra(), a, T)["pesquisa"]
        self.assertEqual((q["observacoes"], q["propostas"], q["fechadas"]), (1, 0, 0))
        self.assertIsNone(q["acerto_pct"])
        self.assertNotIn("restrito", str(q))
        self.assertFalse(
            set(q["hipoteses"][0]) & {"lado", "entrada", "alvo", "stop", "r", "resultado"}
        )
        self.assertEqual(c.desde(self.arq), {})

    def test_dados_incompletos_ou_vencidos(self):
        for i, alteracoes in enumerate(
            [
                dict(evidencias=[]),
                dict(aprovada=True),
                dict(stop=None),
                dict(autor="professor"),
                dict(lado="compra", entrada=99.99),
                dict(tick_utc_s=T - 50),
                dict(estrategia=""),
                dict(validade_s=T - 20),
                dict(validade_s=T + 2400),
                dict(custo_bps=-5),
                dict(alvo=99),
                dict(evidencias=[dict(instante_s=T + 500, motivo="Futuro", fonte="Teste")]),
            ]
        ):
            t = T + i
            r = self.iniciar(rejeitada(t, **alteracoes), t=t)
            self.assertFalse(r["pesquisa"]["propostas"], alteracoes)
        a = amostra(cotacao(T + 45))
        a["relogio"]["estado"] = "divergente"
        self.assertFalse(
            c.registrar(self.arq, a, estudo(rejeitada(T + 45)), T + 45)["pesquisa"]["propostas"]
        )
        self.assertFalse(
            c.registrar(self.arq, amostra(cotacao(T + 50)), estudo(rejeitada(T + 50)), T + 66)[
                "pesquisa"
            ]["propostas"]
        )

    def test_repeticao_e_sobreposicao_por_autor(self):
        self.iniciar(rejeitada(), rejeitada(), rejeitada(autor="tecnico"))
        r = self.iniciar(t=T + 1)
        self.assertEqual((r["pesquisa"]["propostas"], r["pesquisa"]["abertas"]), (2, 2))
        self.assertEqual(len(r["pesquisa"]["grupos"]), 2)
        self.assertEqual(c.desde(self.arq), {S: T})
        self.seguir(trajeto([T + 5, 103.0, 103.1]))
        self.assertEqual(self.iniciar(t=T + 8, modo="ia")["pesquisa"]["abertas"], 1)
        q = self.seguir(trajeto([T + 12, 98, 98.5], ancora=(T + 8, 99.99, 100.0)))["pesquisa"]
        self.assertEqual((q["fechadas"], q["marcas_distintas"]), (3, 2))
        self.assertEqual(
            {(x["modo"], x["autor"]) for x in q["grupos"]},
            {("local", "macro"), ("local", "tecnico"), ("ia", "macro")},
        )

    def test_ancora_da_carteira_tem_prioridade_e_contas_nao_misturam(self):
        self.iniciar(conta=B)
        self.iniciar(t=T + 1)
        a = dict(analise(proposta()), pesquisa=[rejeitada(T + 2)])
        r = c.registrar(self.arq, amostra(cotacao(T + 2)), a, T + 2)
        self.assertEqual((r["abertas"], r["pesquisa"]["abertas"]), (1, 1))
        self.assertEqual(c.desde(self.arq), {S: T + 2})
        self.assertEqual(c.desde(self.arq, B), {S: T})
        r = self.seguir(trajeto([T + 4, 103, 104], ancora=(T + 2, 99.99, 100.0)))
        self.assertEqual(r["ganhos"], 1)
        self.assertEqual(r["pesquisa"]["ganhos"], 0)
        self.assertEqual(c.resumo(self.arq, B)["pesquisa"]["abertas"], 1)

    def test_sem_negociar_trecho_antes_da_decisao(self):
        c.registrar(self.arq, amostra(), estudo(rejeitada()), T + 5)
        q = self.seguir(trajeto([T + 3, 95, 96], [T + 10, 103.0, 104.0]))["pesquisa"]
        self.assertEqual(q["historico"][0]["estado"], "alvo")

    def test_migracao_aditiva_sob_concorrencia_sem_tocar_na_leitura(self):
        with closing(sqlite3.connect(self.arq)) as db:
            db.executescript(c._DDL)
            db.execute("INSERT INTO contas VALUES(?,?)", (A, T - 5))
            db.execute(
                "INSERT INTO rodadas VALUES (1,?,?,?,?)",
                (A, T - 5, "anterior", json.dumps(analise())),
            )
            db.commit()
        antes = self.arq.read_bytes()
        r = c.resumo(self.arq, A)
        self.assertEqual(r["rodadas"], 1)
        self.assertEqual(r["pesquisa"]["propostas"], 0)
        self.assertEqual(c.desde(self.arq), {})
        self.assertEqual(self.arq.read_bytes(), antes)
        with patch.object(pesquisa8, "registrar", side_effect=RuntimeError("interrompido")):
            with self.assertRaises(RuntimeError):
                self.iniciar()
        with closing(sqlite3.connect(self.arq)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM rodadas").fetchone()[0], 1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.iniciar(), range(8)))
        r = c.resumo(self.arq, A)
        self.assertEqual((r["rodadas"], r["pesquisa"]["propostas"]), (2, 1))
        with closing(sqlite3.connect(self.arq)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
