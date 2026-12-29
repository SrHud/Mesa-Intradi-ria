"""Ensaios da mesa, sem acesso à conta, web ou cotações externas."""

import json
import tempfile
import threading
import unittest
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import cenarios as c

import analistas as a
import aprendizado
import auditoria
import fontes
import mesa
import motor as m
import politicas
import servidor


class Mesa(unittest.TestCase):
    def test_sessoes_votos_autores_e_filtros(self):
        r = c.simular()
        self.assertEqual(r["avisos"], [])
        self.assertEqual(r["sessoes"], 21)
        self.assertEqual([p["simbolo"] for p in r["relatorio"]], ["BRISA"])
        self.assertEqual(
            [sum(v["decisao"] == "aprovar" for v in p["votos"]) for p in r["propostas"]],
            [4, 5, 3, 2, 4, 4],
        )
        for p in r["propostas"]:
            self.assertEqual(len(p["votos"]), 5)
            self.assertEqual(set(m.PAPEIS) - {p["autor"]}, {v["agente"] for v in p["votos"]})
            self.assertTrue(p["quantitativo"]["resumo"])
            self.assertTrue(p["contestacao"]["resolvida"])
        self.assertEqual(r["lab"]["aprovadas"], [])

    def test_laboratorio_independente(self):
        r = c.simular(laboratorio=True)
        self.assertEqual(r["sessoes"], 28)
        self.assertEqual(len(r["relatorio"]), 1)
        self.assertTrue(r["lab"]["segunda_votacao"])
        self.assertIn("experimento", r["etapas"])
        self.assertEqual(r["lab"]["placares"][r["relatorio"][0]["id"]], 5)
        self.assertEqual(len(r["relatorio"][0]["votos"]), 5)

    def test_votos_cegos(self):
        r = c.simular()
        for p in r["propostas"]:
            texto = a.pedido(p["autor"], c.contexto(c.T), r["mercado"], r["propostas"])
            dados = json.loads(texto.splitlines()[-1])
            self.assertEqual(len(dados["apresentacoes"]), 5)
            self.assertNotIn(p["simbolo"], dados["mercado"])
            for x in dados["apresentacoes"]:
                self.assertFalse({"autor", "vetos", "votos", "aprovada", "auditoria"} & set(x))
                self.assertNotEqual(x["id"], p["id"])

    def test_objecao_insuperada_com_cinco_votos(self):
        r = c.simular(veto=True)
        self.assertEqual(r["relatorio"], [])
        p = r["propostas"][1]
        self.assertTrue(all(v["decisao"] == "aprovar" for v in p["votos"]))
        self.assertFalse(p["contestacao"]["resolvida"])

    def test_cedula_repetida_ou_incompleta(self):
        def mudar(r, schema):
            if schema == a.CEDULA:
                r["votos"][0]["id"] = r["votos"][1]["id"]
            return r

        r = c.simular(transformar=mudar)
        self.assertEqual(r["relatorio"], [])
        self.assertTrue(r["avisos"])

    def test_autor_nao_altera_niveis_na_replica(self):
        def mudar(r, schema):
            if schema == a.RESPOSTA:
                r["alvo"] = 155
            return r

        r = c.simular(transformar=mudar)
        self.assertEqual(r["propostas"][1]["alvo"], 103)
        self.assertFalse(a.validar({"id": "a", "resposta": "sim", "fontes": [], "alvo": 155}, a.RESPOSTA))

    def test_votos_sobre_outro_ativo(self):
        def mudar(r, schema):
            if schema == a.CEDULA:
                for v in r["votos"]:
                    for f in v["fontes"]:
                        f["simbolo"] = "OUTRO"
            return r

        self.assertEqual(c.simular(transformar=mudar)["relatorio"], [])

    def test_pendencia_e_voto_afirmativo_invalida(self):
        def mudar(r, schema):
            if schema == a.CEDULA:
                for v in r["votos"]:
                    v["objecao"] = "Falta evidência."
            return r

        self.assertEqual(c.simular(transformar=mudar)["relatorio"], [])

    def test_preco_venceu_mesmo_com_votos(self):
        r = c.simular()
        lista = r["propostas"]
        d = r["mercado"]
        self.assertEqual(m.decidir(lista, d, d, d, c.T, c.T + timedelta(minutes=2), m.parametros()), [])
        self.assertFalse(lista[1]["aprovada"])

    def test_restricao_adaptativa_no_preco_atual(self):
        r = c.simular()
        p = r["propostas"][1]
        p.update(stop=98.5, alvo=104.1, exposicao_pct=10)
        d = c.mercado(c.T)
        d["BRISA"].update(preco=100.10,ask=100.10,bid=100.08)
        self.assertEqual(m.decidir(r["propostas"], r["mercado"], d, d, c.T, c.T, m.parametros()), [])
        self.assertAlmostEqual(p["perda_pct"], 0.17984016)
        self.assertFalse(p["risco"]["ok"])

    def test_reservas_e_ordem_temporal(self):
        e = [
            dict(principal=True, r=v, fim_observado=m.iso(c.T + timedelta(minutes=t)))
            for t, v in [(20, -1), (15, -1), (10, -1), (5, 1)]
        ]
        self.assertEqual(
            politicas.sequencia([{"modo": "simulacao", "estudos": e}], c.T + timedelta(minutes=30)), 3
        )
        r = c.simular()
        d = r["mercado"]
        anterior = [dict(simbolo="BTC-USD", validade=m.iso(c.T), perda_pct=0.99)]
        self.assertFalse(m.decidir(r["propostas"], d, d, d, c.T, c.T, m.parametros(), anterior))

    def test_b_com_resultado_final_desfavoravel(self):
        p = dict(
            id="f",
            simbolo="ATLAS",
            rr=3,
            regime="Lateral",
            aprovada=True,
            quantitativo=dict(suficiente=True, expectativa_r=0.5),
            quantitativo_final=dict(suficiente=True, expectativa_r=-0.5),
        )
        self.assertFalse(politicas.laboratorio([p], c.contexto(c.T))["aprovadas"])

    def test_correlacao_sincronizada(self):
        dados = c.mercado(c.T)
        dados["ORLA"]["historico_5m"] = dados["BRISA"]["historico_5m"][-40:]
        r = politicas.correlacionados(dados, ["ORLA", "BRISA"])
        self.assertAlmostEqual(r["BRISA"]["ORLA"]["r"], 1.0)
        self.assertEqual(r["ORLA"]["BRISA"]["n"], 39)

    def test_reconstrucao_local_sem_cache(self):
        r = c.simular()
        r["id"] = "1"
        d = c.mercado(c.T + timedelta(hours=1))
        for s, linha in d.items():
            linha["historico_1m"] = list(
                c.velas(s, c.T.replace(minute=4, second=0), c.T.replace(minute=30, second=0))
            )
        t = m.iso(c.T + timedelta(hours=1))
        coleta = dict(id="2", modo="coleta", mercado=d, inicio=t, fim=t, propostas=[], relatorio=[])
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            (raiz / "historico").mkdir()
            mesa.registrar(raiz, r)
            mesa.registrar(raiz, coleta)
            h = mesa.historico(raiz)
            prof = aprendizado.revisar(h, agora=c.T + timedelta(hours=2))
            self.assertEqual(prof["total"], 6)
            self.assertEqual(h[0]["estudos"][1]["estado"], "alvo")
            (raiz / "historico" / "2.series.gz").write_bytes(b"corrompido")
            with self.assertRaises(ValueError):
                mesa.historico(raiz)

    def test_sem_dados_dispensa_ia(self):
        reg = {"avisos": []}
        with patch.object(a, "chamar") as ia:
            mesa.simular(reg, None, c.contexto(c.T), {}, lambda *x: None)
            self.assertFalse(ia.called)
            self.assertEqual(len(reg["propostas"]), 6)

    def test_erro_de_sessao_limpa_relatorio(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            arquivo = raiz / "Relatorio.json"
            arquivo.write_text('[{"s":"anterior"}]')
            with patch.object(a, "verificar", side_effect=RuntimeError("Falha")):
                with self.assertRaises(RuntimeError):
                    mesa.executar("simulacao", raiz=raiz, progresso=lambda *x: None)
            self.assertEqual(json.loads(arquivo.read_text()), [])


class Provas(unittest.TestCase):
    def setUp(self):
        self.d = c.mercado(c.T)["ORLA"]
        self.ctx = c.contexto(c.T)
        self.docs = self.ctx["docs"]
        self.f = dict(
            chave="W",
            simbolo="ORLA",
            trecho="ORLA registrou aumento de 16% na atividade em janeiro.",
            url="https://fonte.invalid/publicacao",
            instante=m.iso(c.T),
        )
        self.web = [dict(url=self.f["url"], publicado=self.f["instante"], conteudo=self.f["trecho"])]

    def test_data_e_texto(self):
        def provar():
            return auditoria.provar(self.f, self.d, self.docs, self.web, c.T, "noticias")

        self.assertEqual(provar()["origem"], "web")
        self.web[0].update(
            publicado="2010-01-01T00:00:00Z", conteudo=self.f["trecho"] + " " + self.f["instante"]
        )
        with self.assertRaises(ValueError):
            provar()
        self.web[0].update(publicado=self.f["instante"], conteudo="outro")
        with self.assertRaises(ValueError):
            provar()

    def test_data_futura_e_outro_emissor(self):
        for v in (
            dict(self.f, simbolo="BRISA"),
            dict(self.f, instante=m.iso(c.T + timedelta(minutes=1))),
            c.fonte("noticias", "BRISA", self.ctx)[0] | {"simbolo": "ORLA"},
        ):
            with self.assertRaises(ValueError):
                auditoria.provar(v, self.d, self.docs, self.web, c.T, "noticias")

    def test_sgs_nao_aceita_valor_futuro(self):
        bruto = json.dumps([dict(data="14/01/2026", valor=2), dict(data="20/01/2026", valor=1)])
        with patch.object(fontes, "ler", return_value=bruto):
            self.assertEqual(fontes.sgs(c.T, 432)[0]["referencia"], "2026-01-14")

    def test_nao_conta_republicacoes(self):
        original = dict(familia="a", origem="web", fato="Preço de 103.")
        self.assertEqual(len(auditoria.origens([original, dict(original, familia="b")])), 1)

    def test_booleanos_do_auditor(self):
        item = dict(id="abc", resumo="Parecer", pendencias=[], ok=True)
        self.assertTrue(a.validar(dict(itens=[item]), a.PARECERES))
        for valor in (1, None, "sim"):
            self.assertFalse(a.validar(dict(itens=[dict(item, ok=valor)]), a.PARECERES))

    def test_proibido_usar_arquivo_local_como_fonte_independente(self):
        self.d["sentimento_extra"] = dict(medidas=[dict(simbolo="ORLA", local=True)])
        f = dict(self.f, chave="S", url="", instante="", trecho="")
        with self.assertRaises(ValueError):
            auditoria.provar(f, self.d, self.docs, [], c.T, "sentimento")

    def test_precisa_confirmacao_do_posicionamento(self):
        r = dict(fontes=c.fonte("sentimento", "ORLA", self.ctx)[1:])
        self.assertFalse(auditoria.auditar(r, self.d, "sentimento", [], self.ctx)[1])


class Local(unittest.TestCase):
    def test_manual_e_sem_duplicacao(self):
        acordar = threading.Event()

        def executar(modo, *args, **kwargs):
            if modo != "painel":
                acordar.wait(2)
            return [], {}

        with patch.object(servidor.secrets, "token_urlsafe", return_value="token_teste"):
            srv = servidor.criar(executar)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        def enviar(token):
            con = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
            try:
                con.request(
                    "POST",
                    "/rodada",
                    body='{"modo":"coleta","amplo":false}',
                    headers={"Content-Type": "application/json", "X-Mesa": token},
                )
                return con.getresponse().status
            finally:
                con.close()

        try:
            self.assertEqual(enviar(""), 403)
            self.assertEqual(enviar("token_teste"), 202)
            self.assertEqual(enviar("token_teste"), 409)
        finally:
            acordar.set()
            srv.shutdown()
            srv.server_close()
            t.join()


if __name__ == "__main__":
    unittest.main()
