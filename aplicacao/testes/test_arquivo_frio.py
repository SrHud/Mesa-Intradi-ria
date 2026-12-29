"""Rotas frias em duas pastas descartáveis. Não usa o HD configurado pelo usuário."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from armazenamento import banco, arquivo, frio, painel_banco
from armazenamento.test_banco import rodada
from armazenamento.test_fluxo import N
import repositorio7


class Destino(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory(prefix="ensaio frio ")))
        self.raiz = base / "mesa"
        self.hd = base / "pasta do HD"
        self.bd = self.raiz / "dados" / "mesa.sqlite"
        self.historico = self.raiz / "historico"
        self.historico.mkdir(parents=True)
        r = rodada(1)
        (self.historico / (r["id"] + ".json")).write_bytes(json.dumps(r).encode())
        self.enterContext(patch.dict(os.environ, MESA_ARQUIVO_FRIO=""))
        for modulo in (frio, arquivo, repositorio7):
            self.enterContext(patch.object(modulo, "RESERVA", 1))
        self.assertEqual(repositorio7.sincronizar(self.raiz, {}, [N])["estado"], "ok")
        self.original = banco.assinatura(self.bd)

    def tearDown(self):
        self.assertEqual(self.original, banco.assinatura(self.bd))

    def test_local_sem_configuracao(self):
        p = banco.backup(self.bd)
        self.assertEqual(p.parent, self.raiz / "copias")
        info = frio.indicadores(self.raiz)
        self.assertEqual((info["externo"], info["copias"], info["aviso"]), (False, 1, ""))

    def test_destino_novo_leitura_sem_criacao_copia_verificada(self):
        antigo = banco.backup(self.bd)
        os.environ[frio.CHAVE] = str(self.hd)
        info = frio.indicadores(self.raiz)
        self.assertTrue(info["acessivel"])
        self.assertFalse(self.hd.exists())
        self.assertEqual(info["copias"], 0)
        atual = banco.backup(self.bd)
        self.assertTrue(antigo.exists())
        self.assertEqual(atual.parent, self.hd / "copias")
        with banco.abrir(atual, leitura=True) as con:
            banco.verificar(con)
            self.assertEqual(con.execute("select count(*) from negocios").fetchone()[0], 1)
        self.assertFalse(list(self.hd.rglob("*.parcial")))
        estado = repositorio7.sincronizar(self.raiz, {})
        self.assertEqual(estado["parquet"]["copias"], 1)
        self.assertTrue(estado["parquet"]["externo"])
        self.assertNotIn(str(self.hd), str(estado))

    def test_pasta_relativa_e_recusada_sem_perder_a_copia(self):
        os.environ[frio.CHAVE] = "nao-use"
        with self.assertLogs(frio.__name__, level="WARNING") as log:
            p = banco.backup(self.bd)
        self.assertIn("absoluta", str(log.output))
        self.assertEqual(p.parent, self.raiz / "copias")
        self.assertFalse(frio.indicadores(self.raiz)["acessivel"])

    def test_destino_inacessivel_mantem_mesa_operante(self):
        self.hd.write_bytes(b"destino indisponivel")
        os.environ[frio.CHAVE] = str(self.hd)
        with self.assertLogs(frio.__name__, level="WARNING"):
            p = banco.backup(self.bd)
        self.assertTrue(p.is_file())
        self.assertEqual(p.parent, self.raiz / "copias")
        estado = repositorio7.sincronizar(self.raiz, {})
        self.assertEqual((estado["estado"], estado["rodadas"]), ("ok", 1))
        info = estado["parquet"]
        self.assertTrue(info["aviso"])
        self.assertFalse(info["acessivel"])
        self.assertEqual(info["copias"], 1)
        self.assertEqual(self.hd.read_bytes(), b"destino indisponivel")
        pagina = self.raiz / "Estado-Banco.html"
        with banco.abrir(self.bd, leitura=True) as db:
            painel_banco.salvar(db, banco.resumo(db), self.bd, pagina)
        self.assertIn(info["aviso"], pagina.read_text(encoding="utf8"))

    def test_interrupcao_durante_gravacao_tenta_local(self):
        os.environ[frio.CHAVE] = str(self.hd)
        real = banco._copiar

        def copiar(arquivo, pasta):
            if pasta.parent == self.hd:
                raise sqlite3.OperationalError("falha de gravacao simulada")
            return real(arquivo, pasta)

        with patch.object(banco, "_copiar", side_effect=copiar), self.assertLogs(frio.__name__):
            p = banco.backup(self.bd)
        self.assertEqual(p.parent, self.raiz / "copias")
        self.assertTrue(p.is_file())
        with patch.object(banco, "_copiar", side_effect=ValueError("integridade")) as f:
            with self.assertRaises(ValueError):
                banco.backup(self.bd)
            f.assert_called_once()

    def test_parquet_em_disco_externo_e_em_fallback(self):
        if not frio.indicadores(self.raiz)["disponivel"]:
            self.skipTest("DuckDB opcional")
        os.environ[frio.CHAVE] = str(self.hd)
        p = arquivo.exportar(self.raiz)
        self.assertEqual(p.parent, self.hd / "arquivo")
        with closing(arquivo._duckdb()) as db:
            n = db.execute(
                "select count(*) from read_parquet(?)", [str(p / "negocios.parquet")]
            ).fetchone()
        self.assertEqual(n, (1,))
        self.assertEqual(repositorio7.sincronizar(self.raiz, {})["parquet"]["arquivos"], 1)
        os.environ[frio.CHAVE] = str(p / "manifesto.json")
        with self.assertLogs(frio.__name__, level="WARNING"):
            local = arquivo.exportar(self.raiz)
        self.assertEqual(local.parent, self.raiz / "dados" / "arquivo")
        self.assertEqual((p / "manifesto.json").is_file(), True)
        self.assertEqual(frio.indicadores(self.raiz)["arquivos"], 1)
