"""Prévia, execução manual e uso dos resultados da Apify. Apenas loopback e respostas sintéticas."""

import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apify4 as a
import auditoria
import conector4
import servidor
import social4

H = datetime(2026, 12, 28, 14, 5, tzinfo=UTC)
S = "NVDA"
EXEMPLO = {"tipo": "noticias", "simbolo": S}


def materia(**extras):
    return {
        "title": "NVIDIA divulga novo anúncio",
        "url": "https://example.org/noticias/nvda",
        "source": "Agência de teste",
        "publishedAt": (H - timedelta(minutes=7)).isoformat(),
        **extras,
    }


def evento(**extras):
    return {
        "name": "Indicador mensal",
        "currency": "USD",
        "importance": "high",
        "occurrence_time": (H + timedelta(minutes=20)).isoformat(),
        "forecast": 1.4,
        "actual": 3.2,
        **extras,
    }


class Ambiente(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(a, "DIR", self.tmp))
        self.enterContext(patch.object(social4, "REDDIT", self.tmp / "reddit_agregado.json"))
        self.enterContext(
            patch.object(conector4, "_sessao", side_effect=AssertionError("MCP real proibido"))
        )
        self.chamada = self.enterContext(
            patch.object(conector4, "executar", return_value=([], "teste123"))
        )


class Conteudo(Ambiente):
    def test_buscas_objetivas_sem_perfis_e_limites_explicitos(self):
        for servico in ("reddit", "lite"):
            with self.subTest(servico=servico):
                q = a.consulta(servico, "PETR4.SA")
                self.assertEqual(q.get("searchTerms", q.get("searches")), ["Petrobras"])
                self.assertLessEqual(q.get("maxPostsCount", q.get("maxItems")), 20)
                for k in (
                    "searchUsers",
                    "startUrls",
                    "searchComments",
                    "includeNSFW",
                    "aiAnalysis",
                    "sessionToken",
                ):
                    self.assertFalse(q.get(k))
        self.assertTrue(a.consulta("noticias", "EMBJ3.SA")["edition"].startswith("BR:"))
        self.assertEqual(a.consulta("noticias", "BTC-USD")["queries"], ["Bitcoin"])
        self.assertEqual(a.consulta("agenda", S)["minImportance"], "high")
        self.chamada.assert_not_called()

    def test_noticias_exigem_hora_fuso_ativo_e_https_e_eliminam_repeticoes(self):
        casos = [
            materia(),
            materia(),
            materia(publishedAt="2026-12-28T14:03:15", title="NVIDIA sem fuso"),
            materia(publishedAt="2026-12-28T14:05:01Z", title="Futuro NVDA"),
            materia(publishedAt=(H - timedelta(hours=2, seconds=1)).isoformat(), title="Antiga NVDA"),
            materia(title="NVDA sem origem", url=""),
            materia(title="NVIDIA HTTP", url="http://example.org/nvda"),
            materia(title="NVDA URL identificada", url="https://nome:senha@example.org/x"),
            materia(title="A outra emissora NVDAX apresenta resultados"),
            None,
            [],
            "texto sem estrutura",
        ]
        docs = a.normalizar("noticias", S, casos, H)
        self.assertEqual([d["titulo"] for d in docs], [materia()["title"]])
        self.assertEqual(docs[0]["instante"], "2026-12-28T13:58:00Z")
        self.assertEqual(docs[0]["primeira_observacao"], "2026-12-28T14:05:00Z")
        self.assertTrue(docs[0]["pista"])
        self.assertFalse(docs[0]["elegivel_como_evidencia"])

    def test_noticia_e_pista_e_nao_pode_ser_prova_de_voto(self):
        (doc,) = a.normalizar("noticias", S, [materia()], H)
        cotacao = {"simbolo": S, "valido": True, "classe": "acao_us"}
        prova = {"simbolo": S, "chave": "D:" + doc["id"], "trecho": "", "instante": "", "url": ""}
        with self.assertRaises(ValueError):
            auditoria.provar(prova, cotacao, {doc["id"]: doc}, [], H, "noticias")

    def test_codigo_ambiguo_requer_nome_ou_cifrao(self):
        itens = [
            materia(title="Previsão de sol na sexta"),
            materia(title="Solana publica atualização"),
            materia(title="$SOL sobe nas bolsas"),
        ]
        docs = a.normalizar("noticias", "SOL-USD", itens, H)
        self.assertEqual({d["titulo"] for d in docs}, {x["title"] for x in itens[1:]})

    def test_agenda_nao_revela_resultado_futuro_e_filtra_impacto_moedas_e_periodo(self):
        itens = [
            evento(),
            evento(name="Baixo", importance="low"),
            evento(name="Outra moeda", currency="JPY"),
            evento(name="Data distante", occurrence_time=(H + timedelta(days=3)).isoformat()),
            evento(name="Data antiga", occurrence_time=(H - timedelta(hours=3)).isoformat()),
            evento(name="Dado publicado", currency="EUR", occurrence_time=H.timestamp() - 90),
        ]
        futuro, publicado = a.normalizar("agenda", S, itens, H)
        self.assertEqual(futuro["forecast"], 1.4)
        self.assertNotIn("actual", futuro)
        self.assertEqual(futuro["agendado_em"], "2026-12-28T14:25:00Z")
        self.assertEqual(futuro["simbolo"], "GLOBAL")
        self.assertEqual(publicado["actual"], 3.2)
        self.assertEqual(publicado["simbolo"], "EURUSD=X")
        self.assertTrue(all(d["pista"] and d["agenda"] for d in (futuro, publicado)))

    def test_cache_separa_ativos_e_expira_por_fonte(self):
        a.gravar("agenda", S, [evento()], H)
        a.gravar("noticias", S, [materia()], H)
        self.assertEqual(len(a.disponiveis(H, [S])[0]), 2)
        self.assertEqual(len(a.disponiveis(H, ["AAPL"])[0]), 1)
        self.assertEqual(a.disponiveis(H - timedelta(seconds=1), [S])[0], [])
        docs, estados = a.disponiveis(H + timedelta(minutes=16), [S])
        self.assertEqual([d["canal"] for d in docs], ["agenda"])
        self.assertIn("vencida", " ".join(estados.values()).lower())
        self.assertEqual(a.disponiveis(H + timedelta(minutes=31), [S])[0], [])

    def test_reddit_e_lite_gravam_so_contagens_sem_perfil_conteudo_ou_urls(self):
        for servico in ("reddit", "lite"):
            with self.subTest(servico=servico):
                base = {
                    "author": "USUARIO_PRIVADO",
                    "id": "ID_PRIVADO",
                    "title": "Nvidia notícia original",
                    "body": "TEXTO_PRIVADO",
                }
                itens = [
                    {**base, "createdAt": H.isoformat(), "url": "https://example.org/privado"},
                    {**base, "created_utc": H.timestamp() - 1},
                    {**base, "title": "$NVDA outra publicação", "createdUtc": int(H.timestamp() * 1000)},
                    {**base, "timestamp": H.timestamp() + 1},
                    {**base, "timestamp": H.timestamp() - 1801},
                    {**base, "title": "Outro ativo", "timestamp": H.timestamp()},
                ]
                self.assertEqual(a.gravar(servico, S, itens, H), 1)
                self.assertEqual(list(self.tmp.iterdir()), [social4.REDDIT])
                local = json.loads(social4.REDDIT.read_text(encoding="utf8"))
                self.assertEqual(
                    local, [{"simbolo": S, "fim": "2026-12-28T14:05:00Z", "mencoes": 3, "originais": 2}]
                )
                leitura, _ = social4._agregado(H)
                self.assertEqual(leitura[S]["repeticao_pct"], 33.3)
                self.assertIsNone(leitura[S]["sentimento"])

    def test_reddit_renova_apenas_ativo_solicitado_e_descarta_amostras_vencidas(self):
        a.gravar("reddit", S, [{"title": "NVDA", "created": H.timestamp()}], H)
        a.gravar("lite", "BTC-USD", [{"title": "Bitcoin", "timestamp": H.timestamp()}], H)
        self.assertEqual(set(social4._agregado(H)[0]), {S, "BTC-USD"})
        a.gravar("reddit", S, [], H)
        self.assertEqual(set(social4._agregado(H)[0]), {"BTC-USD"})
        a.gravar("reddit", S, [], H + timedelta(minutes=31))
        self.assertEqual(json.loads(social4.REDDIT.read_text(encoding="utf8")), [])

    def test_execucao_normaliza_resultado_sem_expor_itens_brutos(self):
        self.chamada.return_value = (
            [materia(publishedAt=datetime.now(UTC).isoformat(), author="Pessoa privada"), {}],
            "teste1",
        )
        resultado = a.executar("noticias", S)
        self.chamada.assert_called_once_with(*a.ATORES["noticias"], a.consulta("noticias", S))
        self.assertEqual(resultado, {"recebidos": 2, "aceitos": 1, "rodada": "teste1"})
        self.assertNotIn("Pessoa privada", next(self.tmp.iterdir()).read_text(encoding="utf8"))

    def test_rejeita_identificadores_fora_dos_limites_antes_do_conector(self):
        for tipo, s in (("desconhecido", S), ("noticias", "../invalido"), ("lite", ""), ("reddit", None)):
            with self.subTest(tipo=tipo, simbolo=s), self.assertRaises(ValueError):
                a.executar(tipo, s)
        self.chamada.assert_not_called()
        self.assertFalse(list(self.tmp.iterdir()))


class Painel(Ambiente):
    def setUp(self):
        super().setUp()
        self.rodada = Mock(return_value=([], {}))
        self.token = "somente_local_teste"
        with (
            patch.object(servidor, "renderizar", return_value="painel de teste"),
            patch.object(servidor.secrets, "token_urlsafe", return_value=self.token),
        ):
            self.srv = servidor.criar(self.rodada)
        worker = threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.srv.shutdown)

    def post(self, objeto, rota="/apify", cabecalhos=None):
        headers = {"Content-Type": "application/json", "X-Mesa": self.token}
        headers.update(cabecalhos or {})
        conteudo = objeto if isinstance(objeto, bytes) else json.dumps(objeto).encode()
        h = HTTPConnection("127.0.0.1", self.srv.server_port, timeout=4)
        try:
            h.request("POST", rota, body=conteudo, headers=headers)
            r = h.getresponse()
            corpo = r.read()
            return r.status, json.loads(corpo) if corpo else {}
        finally:
            h.close()

    def previa(self, servico="noticias"):
        status, res = self.post({"tipo": servico, "simbolo": S})
        self.assertEqual(status, 200, res)
        self.assertEqual((res["ator"], res["entrada"]), (a.ATORES[servico][1], a.consulta(servico, S)))
        return {"autorizar": True, "chave": res["chave"]}

    def test_previa_dos_quatro_servicos_nao_cobra_nem_grava(self):
        for tipo in ("noticias", "agenda", "reddit", "lite"):
            with self.subTest(tipo=tipo):
                self.assertTrue(self.previa(tipo)["chave"])
        self.chamada.assert_not_called()
        self.assertFalse(list(self.tmp.iterdir()))

    def test_rejeita_pedido_com_origem_ou_token_indevidos(self):
        for h in (
            {"Host": "example.org"},
            {"Origin": "https://example.org"},
            {"X-Mesa": ""},
            {"X-Mesa": "errado"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            with self.subTest(cabecalhos=h):
                self.assertEqual(self.post(EXEMPLO, cabecalhos=h)[0], 403)
        self.chamada.assert_not_called()

    def test_rejeita_corpo_invalido_ou_parametros_de_execucao_livres(self):
        self.previa()
        for pedido in (
            [],
            b"{}",
            b"{",
            b"x" * 1025,
            {"tipo": "xyz", "simbolo": S},
            {"tipo": "reddit", "simbolo": "../x"},
            {**EXEMPLO, "maxItems": 5000},
            {**EXEMPLO, "autorizar": True},
            {"chave": [], "autorizar": True},
        ):
            with self.subTest(pedido=str(pedido)[:60]):
                self.assertEqual(self.post(pedido)[0], 400)
        self.assertEqual(self.post(EXEMPLO, cabecalhos={"Content-Type": "text/plain"})[0], 400)
        self.chamada.assert_not_called()

    def test_confirmacao_exige_booleano_explicito_e_sem_edicao_de_parametros(self):
        pedido = self.previa()
        for valor in (1, False, "true", None):
            self.assertEqual(self.post({**pedido, "autorizar": valor})[0], 400)
        self.assertEqual(self.post({**pedido, "simbolo": "TSLA"})[0], 400)
        self.assertEqual(self.post({**pedido, "chave": "outra"})[0], 409)
        self.chamada.assert_not_called()
        self.assertEqual(self.post(pedido)[0], 200)
        self.chamada.assert_called_once_with(*a.ATORES["noticias"], a.consulta("noticias", S))

    def test_confirmacao_tambem_exige_origem_e_token_sem_consumir_previa(self):
        pedido = self.previa()
        self.assertEqual(self.post(pedido, cabecalhos={"X-Mesa": "invalido"})[0], 403)
        self.assertEqual(self.post(pedido, cabecalhos={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.chamada.assert_not_called()
        self.assertEqual(self.post(pedido)[0], 200)
        self.chamada.assert_called_once()

    def test_nova_previa_substitui_anterior_e_expira_em_dois_minutos(self):
        anterior = self.previa()
        with patch.object(servidor, "monotonic", return_value=10):
            atual = self.previa("agenda")
            self.assertEqual(self.post(anterior)[0], 409)
        with patch.object(servidor, "monotonic", return_value=131):
            self.assertEqual(self.post(atual)[0], 409)
        self.chamada.assert_not_called()

    def test_clique_duplo_simultaneo_dispara_somente_uma_vez(self):
        pedido = self.previa("lite")
        partida = threading.Barrier(2, timeout=3)

        def clicar():
            partida.wait()
            return self.post(pedido)[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            cliques = [pool.submit(clicar) for _ in range(2)]
            self.assertEqual(sorted(c.result(timeout=4) for c in cliques), [200, 409])
        self.chamada.assert_called_once_with(*a.ATORES["lite"], a.consulta("lite", S))

    def test_consulta_em_andamento_bloqueia_outra_consulta_e_rodada(self):
        entrada, soltar = threading.Event(), threading.Event()

        def esperar(*args):
            entrada.set()
            if not soltar.wait(4):
                raise TimeoutError
            return [], "teste1"

        self.chamada.side_effect = esperar
        pedido = self.previa()
        with ThreadPoolExecutor(max_workers=1) as pool:
            ocupada = pool.submit(self.post, pedido)
            try:
                self.assertTrue(entrada.wait(3))
                self.assertEqual(self.post(self.previa("agenda"))[0], 409)
                self.assertEqual(self.post({"modo": "coleta", "amplo": False}, rota="/rodada")[0], 409)
            finally:
                soltar.set()
            self.assertEqual(ocupada.result(timeout=4)[0], 200)
        self.chamada.assert_called_once()
        self.rodada.assert_called_once_with("painel")

    def test_falha_consumiu_token_nao_expoe_excecao_e_libera_proxima_previa(self):
        pedido = self.previa()
        self.chamada.side_effect = OSError("resposta privada do Actor")
        status, res = self.post(pedido)
        self.assertEqual(status, 502)
        self.assertNotIn("privada", res["erro"])
        self.assertEqual(self.post(pedido)[0], 409)
        self.chamada.assert_called_once()
        self.chamada.side_effect = None
        self.assertEqual(self.post(self.previa())[0], 200)
        self.assertEqual(self.chamada.call_count, 2)


if __name__ == "__main__":
    unittest.main()
