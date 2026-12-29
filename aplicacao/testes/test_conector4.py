"""MCP simulado, sem login, sem rede e sem dispêndio de créditos."""

import io
import json
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apify4
import conector4 as c

RUN = "A0102030405060708"
RETORNO = {"runId": RUN, "status": "SUCCEEDED"}
PAGINA = {"items": [{"campo": 1}], "itemCount": 1, "offset": 0}


class TestPonte(unittest.TestCase):
    def setUp(self):
        self.chamar = Mock()
        self.sessao = self.enterContext(
            patch.object(c, "_sessao", side_effect=lambda nome: nullcontext(self.chamar))
        )
        self.enterContext(patch.object(c, "sleep"))
        self.enterContext(patch.object(c.subprocess, "Popen", side_effect=AssertionError("Sem processo")))
        self.alvo = apify4.ATORES["noticias"]
        self.params = apify4.consulta("noticias", "NVDA")

    def test_compatibilidade_limites_e_roteamento_dos_quatro_servicos(self):
        for tipo, (servidor, actor) in apify4.ATORES.items():
            with self.subTest(servico=tipo):
                entrada = apify4.consulta(tipo, "PETR4.SA")
                self.chamar.reset_mock()
                self.chamar.side_effect = [RETORNO, PAGINA]
                self.assertEqual(c.executar(servidor, actor, entrada), (PAGINA["items"], RUN))
                self.sessao.assert_called_with(servidor)
                inicio, dados = self.chamar.call_args_list
                self.assertEqual(inicio.args[0], "call-actor")
                self.assertEqual(inicio.args[1]["waitSecs"], 40)
                self.assertEqual(inicio.args[1]["actor"], actor)
                self.assertEqual(inicio.args[1]["input"], entrada)
                self.assertEqual(inicio.args[1]["callOptions"], {
                    "maxItems": 20, "timeout": 100, "maxTotalChargeUsd": 0.10,
                })
                self.assertEqual(dados.args, ("get-dataset-items", dict(
                    runId=RUN, clean=True, limit=20
                )))

    def test_identidade_somente_metadados(self):
        self.chamar.return_value = {"actorInfo": {"fullName": self.alvo[1]}}
        self.assertTrue(c.verificar(*self.alvo))
        self.chamar.assert_called_once_with(
            "fetch-actor-details", {"actor": self.alvo[1], "output": {"metadata": True}}
        )
        with self.assertRaises(c.ErroConector):
            c.verificar(*apify4.ATORES["agenda"])

    def test_rejeita_parametros_inesperados_antes_da_sessao(self):
        for mods in [
            dict(maxItems=21), dict(maxItems=1), dict(maxItemsPerQuery=False),
            dict(mcpServerToken="secreto"), dict(sessionToken="secreto"),
            dict(queries=["A", "B"]), dict(proxyConfiguration={"secret": "secreto"}),
            dict(startUrls=["https://exemplo.invalid"]), dict(aiAnalysis=True),
        ]:
            with self.assertRaises(c.ErroConector):
                c.executar(*self.alvo, dict(self.params, **mods))
        for par in [("indevido", "outro"), ("apify", self.alvo[1]), ("apify", "outro")]:
            with self.assertRaises(c.ErroConector):
                c.executar(*par, self.params)
        self.sessao.assert_not_called()

    def test_consulta_pendente_por_id_sem_reiniciar(self):
        self.chamar.side_effect = [dict(RETORNO, status="RUNNING"), RETORNO, PAGINA]
        self.assertEqual(c.executar(*self.alvo, self.params)[1], RUN)
        self.assertEqual(
            [chamada.args[0] for chamada in self.chamar.call_args_list],
            ["call-actor", "get-actor-run", "get-dataset-items"]
        )
        self.assertEqual(self.chamar.call_args_list[1].args[1]["runId"], RUN)

    def test_nunca_repetir_chamada_paga_apos_falha_ou_tempo_esgotado(self):
        andamento = dict(RETORNO, status="RUNNING")
        for respostas in [
            [TimeoutError("secreto")],
            [dict(RETORNO, status="FAILED", statusMessage="secreto")],
            [andamento, dict(RETORNO, runId="trocado")],
            [andamento] * 4,
            [dict(RETORNO, actorName="outro")],
            [dict(RETORNO, runId="../invalido")],
            [RETORNO, {"items": [{"a": 1}] * 21}],
            [RETORNO, {"items": ["linha"]}],
            [RETORNO, {"items": [{}], "itemCount": 5}],
        ]:
            self.chamar.reset_mock()
            self.chamar.side_effect = respostas
            with self.assertRaises(c.ErroConector) as falha:
                c.executar(*self.alvo, self.params)
            self.assertNotIn("secreto", str(falha.exception))
            self.assertIn("Console", str(falha.exception))
            chamadas = self.chamar.call_args_list
            self.assertEqual(sum(a.args[0] == "call-actor" for a in chamadas), 1)
            if respostas[0] == RETORNO:
                self.assertEqual(falha.exception.run_id, RUN)

    def test_conteudo_estruturado_prioritario_e_falha_sanitizada(self):
        explicito = {"content": [{"type": "text", "text": '{"items":[]}'}]}
        self.assertEqual(c._conteudo(explicito), dict(items=[]))
        self.assertEqual(c._conteudo(dict(explicito, structuredContent=PAGINA)), PAGINA)
        with self.assertRaises(c.ErroConector) as erro:
            c._conteudo({"isError": True, "content": [{"type": "text", "text": "secreto"}]})
        self.assertNotIn("secreto", str(erro.exception))


class TestSessao(unittest.TestCase):
    def simular(self, teto=True):
        opcoes = {"maxItems": {}, "timeout": {}}
        if teto:
            opcoes["maxTotalChargeUsd"] = {}
        status = {"name": "apify", "authStatus": "oAuth", "tools": {
            "call-actor": {"inputSchema": {"properties": {"callOptions": {"properties": opcoes}}}},
            "get-dataset-items": {},
        }}
        fila = [
            {"id": 1, "result": {}},
            {"method": "thread/started", "params": {}},
            {"id": 2, "result": {"thread": {"id": "temporaria"}}},
            {"id": 3, "result": {"data": [status]}},
            {"id": 4, "result": {"structuredContent": RETORNO}},
            {"id": 5, "result": {"structuredContent": PAGINA}},
        ]
        proc = Mock()
        proc.stdout = io.BytesIO(b"".join((json.dumps(r)+"\n").encode() for r in fila))
        proc.stdin = Mock()
        proc.poll.return_value = None
        self.enterContext(patch.object(c.analistas, "localizar", return_value="codex"))
        self.enterContext(patch.object(c.subprocess, "Popen", return_value=proc))
        return proc

    def test_thread_efemera_sem_turno_de_ia_e_termino_do_processo(self):
        p = self.simular()
        c.executar(*apify4.ATORES["reddit"], apify4.consulta("reddit", "NVDA"))
        msgs = [json.loads(e.args[0]) for e in p.stdin.write.call_args_list]
        self.assertEqual([m["method"] for m in msgs], [
            "initialize", "initialized", "thread/start", "mcpServerStatus/list",
            "mcpServer/tool/call", "mcpServer/tool/call",
        ])
        self.assertTrue(msgs[2]["params"]["ephemeral"])
        self.assertEqual(msgs[2]["params"]["sandbox"], "read-only")
        p.terminate.assert_called_once()
        self.assertTrue(p.stdout.closed)

    def test_servidor_sem_suporte_ao_teto_nao_dispara(self):
        p = self.simular(teto=False)
        with self.assertRaises(c.ErroConector):
            c.executar(*apify4.ATORES["reddit"], apify4.consulta("reddit", "NVDA"))
        self.assertEqual(p.stdin.write.call_count, 4)
        p.terminate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
