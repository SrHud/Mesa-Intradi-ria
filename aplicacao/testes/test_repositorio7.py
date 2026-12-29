"""Contrato de integração com armazenamento local, sem conexão com corretora ou IA."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from armazenamento import arquivo, banco
from armazenamento.test_banco import rodada
from armazenamento.test_fluxo import N, O
from armazenamento.test_velas import AGORA, DIA, ORIGEM
import repositorio7 as repo


VERSAO = "7.mock"
ATIVO = "PETR4.SA"


def sim(i):
    r = dict(
        rodada(i),
        modo="simulacao",
        versao=VERSAO,
        diagnosticos={
            "macro": {
                ATIVO: dict(
                    leitura="alta",
                    motivo_primario="gatilho",
                    confianca="baixa",
                    observado="a" * 400,
                    reavaliar="Verificar volume",
                    limite="Teste",
                )
            }
        },
    )
    r["mercado"][ATIVO].update(fonte="XP.MT5", oferta_em=f"2026-01-0{i}T14:00:00Z")
    return r


def prof(n):
    valores = dict(
        leituras=n, direcionais=n, avaliadas=n, acertos=n, pendentes=0, lacunas=0, dias=n
    )
    return dict(
        professor6=dict(
            versoes=[dict(versao=VERSAO, agentes=[dict(id="macro", **valores)], **valores)]
        )
    )


class Persistencia(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, MESA_ARQUIVO_FRIO=""))
        tmp = TemporaryDirectory(prefix="testes V7 ações ")
        self.addCleanup(tmp.cleanup)
        # Apenas bases sintéticas de poucos KiB. Exercita inclusive máquinas com a reserva atingida.
        self.enterContext(patch.object(repo, "RESERVA", 1))
        self.enterContext(patch.object(arquivo, "RESERVA", 1))
        self.raiz = Path(tmp.name)
        self.arq = self.raiz / "dados" / "mesa.sqlite"
        self.pasta = self.raiz / "historico"
        self.pasta.mkdir()

    def gravar(self, r):
        (self.pasta / (r["id"] + ".json")).write_bytes(json.dumps(r).encode())
        return r["id"]

    def test_primeira_carga_reconstroi_sem_futuro(self):
        for i in range(1, 4):
            rid = self.gravar(sim(i))

        def revisar(h, raiz):
            return prof(len(h))["professor6"]

        with patch.object(banco, "_modulos", return_value=SimpleNamespace(revisar=revisar)):
            resultado = repo.sincronizar(self.raiz, prof(3), corte_id=rid)
        self.assertEqual(resultado["estado"], "ok")
        self.assertEqual([x["acertos"] for x in resultado["calibracao"]], [3, 2, 1])
        self.assertEqual(resultado["rodadas_novas"], 3)
        self.assertEqual(repo.sincronizar(self.raiz, {})["rodadas_novas"], 0)

    def test_professor_integrado_e_memoria(self):
        with patch.object(banco, "_modulos", side_effect=AssertionError("Professor repetido")):
            for i in range(1, 5):
                rid = self.gravar(sim(i))
                z = repo.sincronizar(self.raiz, prof(i), corte_id=rid)
                self.assertEqual(z["estado"], "ok")
                self.assertEqual(z["rodadas_novas"], 1)
                self.assertEqual(z["calibracao"][0]["acertos"], i)
        corte = datetime.fromisoformat(sim(4)["fim"])
        mem = repo.memoria(self.raiz, VERSAO, [ATIVO], corte)
        self.assertEqual(set(mem), {"macro"})
        itens = mem["macro"][ATIVO]
        self.assertEqual(len(itens), 2)
        self.assertEqual([x["rodada_id"] for x in itens], [sim(3)["id"], sim(2)["id"]])
        self.assertEqual(itens[0]["calibracao"]["acertos"], 3)
        self.assertEqual(len(itens[0]["observado"]), 120)
        self.assertLess(itens[0]["disponivel_us"], banco.us(sim(4)["fim"]))
        self.assertFalse(repo.memoria(self.raiz, "6.anterior", [ATIVO], corte))
        self.assertFalse(repo.memoria(self.raiz, VERSAO, [ATIVO], corte.replace(tzinfo=None)))
        self.assertFalse(repo.memoria(self.raiz, VERSAO, [ATIVO], corte - timedelta(days=3)))
        self.assertFalse(repo.memoria(self.raiz, VERSAO, ["VALE3.SA"], corte))
        with banco.abrir(self.arq, leitura=True) as c:
            r = c.execute(
                "select fonte_oferta,negocio_us,oferta_us from retratos limit 1"
            ).fetchone()
            self.assertEqual(r[0], "XP.MT5")
            self.assertEqual(r[2] - r[1], 1_000_000)
            self.assertTrue(banco.buscar(c, "verificar volume"))

    def test_indisponivel_e_sem_vazamento(self):
        self.arq.parent.mkdir()
        self.arq.write_bytes(b"teste sem SQLite")
        resp = repo.sincronizar(self.raiz, {})
        self.assertEqual(resp["estado"], "indisponivel")
        self.assertNotIn(str(self.raiz), str(resp))
        self.assertFalse(repo.memoria(self.raiz, VERSAO, [ATIVO], datetime.now(UTC)))
        self.assertEqual(self.arq.read_bytes(), b"teste sem SQLite")

    def test_sem_espaco_nao_grava(self):
        self.gravar(rodada(1))
        with patch("repositorio7.shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            z = repo.sincronizar(self.raiz, {})
        self.assertEqual(z["estado"], "indisponivel")
        self.assertFalse(self.arq.exists())

    def test_banco_legivel_quando_falta_espaco(self):
        self.gravar(rodada(1))
        banco.sincronizar(self.raiz, self.arq)
        self.gravar(rodada(2))
        with patch("repositorio7.shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            z = repo.sincronizar(self.raiz, {}, [N, O])
        self.assertEqual(z["estado"], "parcial")
        self.assertEqual((z["rodadas"], z["negocios"], z["ofertas_l1"]), (1, 0, 0))

    def test_oferta_mt5_separada_do_negocio(self):
        r = rodada(1)
        r["mercado"][ATIVO].update(
            fonte="XP MT5", oferta7=dict(fonte="XP MT5", instante="2026-01-01T14:00:00.125Z")
        )
        self.gravar(r)
        z = repo.sincronizar(self.raiz, {})
        self.assertEqual(z["estado"], "ok")
        with banco.abrir(self.arq, leitura=True) as c:
            prov, diferenca = c.execute(
                "select fonte_oferta,oferta_us-negocio_us from retratos"
            ).fetchone()
            self.assertEqual((prov, diferenca), ("XP MT5", 1_125_000))

    def test_fluxo_em_lotes(self):
        self.gravar(rodada(1))
        z = repo.sincronizar(self.raiz, {}, [N, O] * 280)
        self.assertEqual(z["negocios"], 1)
        self.assertEqual(z["ofertas_l1"], 1)
        self.assertEqual(z["fluxo"]["duplicados"], 558)
        self.assertEqual(z["rodadas"], 1)
        self.assertEqual(z["estado"], "ok")

    def test_fluxo_invalido_reverte_sem_perder_rodada(self):
        self.gravar(rodada(1))
        z = repo.sincronizar(self.raiz, {}, [N] * 500 + [dict(O, bid=40)])
        self.assertEqual(z["estado"], "parcial")
        self.assertEqual(z["negocios"], 0)
        self.assertEqual(z["rodadas"], 1)

    def test_arquivo_parquet(self):
        if not repo._parquet(self.raiz)["disponivel"]:
            self.skipTest("DuckDB opcional")
        self.gravar(rodada(1))
        z = repo.sincronizar(self.raiz, {}, [N, O])
        self.assertEqual(z["estado"], "ok")
        with banco.abrir(self.arq) as c, banco.escrita(c):
            c.execute(
                "insert into velas values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ATIVO, ORIGEM, "Yahoo Finance", 60, DIA, 0, AGORA, AGORA, 10, 15, 9, 11, None),
            )
        antes = banco.assinatura(self.arq)
        path = arquivo.exportar(self.raiz)
        self.assertEqual(antes, banco.assinatura(self.arq))
        d = json.loads((path / "manifesto.json").read_bytes())
        self.assertEqual(d["estatistica"][0]["amplitude_mediana_pct"], 60)
        for nome in arquivo.TABELAS:
            alvo = path / (nome + ".parquet")
            self.assertEqual(banco.assinatura(alvo), d["tabelas"][nome]["sha256"])
            self.assertEqual(d["tabelas"][nome]["linhas"], 1)
        with closing(arquivo._duckdb()) as db:
            t = db.execute(
                "select fonte_us,preco_e8 from read_parquet(?)", [str(path / "negocios.parquet")]
            ).fetchone()
            self.assertEqual(t, (N["fonte_us"], 3521000000))
            self.assertEqual(
                db.execute(
                    "select v from read_parquet(?)", [str(path / "velas.parquet")]
                ).fetchone(),
                (None,),
            )

    def test_compativel_com_esquema_e_contagem(self):
        self.gravar(rodada(1))
        banco.sincronizar(self.raiz, self.arq)
        self.gravar(rodada(2))
        z = repo.sincronizar(self.raiz, {})
        self.assertEqual((z["rodadas_novas"], z["rodadas"]), (1, 2))
        with closing(sqlite3.connect(self.arq)) as db:
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("pragma integrity_check").fetchone()[0], "ok")
            self.assertFalse(db.execute("pragma foreign_key_check").fetchall())


if __name__ == "__main__":
    unittest.main()
