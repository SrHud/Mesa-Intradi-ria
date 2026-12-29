"""Regressões da votação independente, revalidação e experiência local da V3."""

import gzip
import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cenarios as c

import analistas as a
import andamento
import auditoria
import mesa
import motor as m
import politicas
import servidor


class Pareceres(unittest.TestCase):
    def test_diagnosticos_privados_e_decisao_rastreavel(self):
        r = c.simular()
        ctx = c.contexto(c.T)
        ctx["diagnosticos"] = r["diagnosticos"]
        for agente in m.PAPEIS:
            primeira = json.loads(a.pedido(agente, ctx, r["mercado"]).splitlines()[-1])
            self.assertFalse({"diagnostico_privado", "apresentacoes"} & primeira.keys())
            segunda = json.loads(a.pedido(agente, ctx, r["mercado"], r["propostas"]).splitlines()[-1])
            self.assertEqual(segunda["diagnostico_privado"], r["diagnosticos"][agente])
            self.assertNotIn("diagnosticos", segunda)
            self.assertTrue(all("diagnosticos" not in p for p in segunda["apresentacoes"]))
        self.assertEqual(r["independencia"]["pares"], 60)
        p = r["relatorio"][0]
        self.assertEqual(len(p["auditoria"]["verificacoes"]), 9)
        self.assertTrue(all(v["diagnostico"]["simbolo"] == p["simbolo"] for v in p["votos"]))

    def test_veto_por_diagnostico_duplicado(self):
        def alterar(r, esquema):
            if esquema == a.IDEIA and r["simbolo"] == "ORLA":
                r["diagnosticos"] += [r["diagnosticos"][1]]
            return r

        r = c.simular(transformar=alterar)
        self.assertNotIn("BRISA", r["diagnosticos"]["scout"])
        self.assertEqual(r["relatorio"], [])

    def test_inversao_exige_explicacao(self):
        def alterar(r, esquema):
            if esquema == a.IDEIA and r["simbolo"] == "ORLA":
                r["diagnosticos"][1]["leitura"] = "baixa"
            return r

        r = c.simular(transformar=alterar)
        self.assertEqual(r["relatorio"], [])
        v = r["propostas"][1]["votos"][0]
        self.assertIn("mudança", v["motivo"])

    def test_aprovacao_geral_nao_resolve_pendencia(self):
        def alterar(r, esquema):
            if esquema == a.FECHAMENTO:
                for item in r["itens"]:
                    item["verificacoes"] = [v for v in item["verificacoes"] if v["item"] != "pendencia_1"]
            if esquema == a.PARECERES:
                for item in r["itens"]:
                    item.update(ok=False, pendencias=["Divergência da hora"])
            return r

        r = c.simular(transformar=alterar)
        self.assertEqual(r["relatorio"], [])
        self.assertIn("incompleta", r["propostas"][1]["auditoria"]["pendencias"][0])

    def test_prova_de_outro_parecer_e_vetada(self):
        def alterar(r, esquema):
            if esquema == a.FECHAMENTO:
                for item in r["itens"]:
                    item["verificacoes"][-1]["prova"] = "V1.1"
            return r

        r = c.simular(transformar=alterar)
        self.assertFalse(r["relatorio"])
        self.assertIn("parecer_5", r["propostas"][1]["auditoria"]["pendencias"][0])

    def test_sem_regra_ou_tipo_contraditorio(self):
        for adulterar in ("toque", "inexistente"):

            def alterar(r, esquema, valor=adulterar):
                if esquema == a.IDEIA:
                    r["regra"]["modo"] = valor
                return r

            r = c.simular(transformar=alterar)
            self.assertFalse(r["relatorio"])
            self.assertIn("Gatilho executável ausente ou inválido.", r["propostas"][1]["vetos"])

    def test_confirmacao_perto_do_prazo(self):
        def alterar(r, esquema):
            if esquema == a.IDEIA:
                r["tipo_entrada"] = "condicional"
                r["regra"].update(modo="acima", periodo="5m", prazo_min=6)
            return r

        r = c.simular(transformar=alterar)
        self.assertFalse(r["relatorio"])
        self.assertTrue(any("Sem tempo" in x for x in r["propostas"][1]["vetos"]))

    def test_mesma_noticia_nao_tem_duas_origens(self):
        x = dict(
            fato="A emissora lançou hoje um novo comunicado sobre o pagamento",
            origem="documento",
            familia="x",
            fato_id="original",
        )
        y = dict(x, familia="y", fato="Pagamento confirmado pelo emissor")
        self.assertEqual(len(auditoria.origens([x, y])), 1)
        self.assertEqual(len(auditoria.origens([x, dict(y, fato_id="diferente")])), 2)

    def test_publicacao_de_hora_incerta(self):
        ctx = c.contexto(c.T)
        d = c.mercado(c.T)["ORLA"]
        f = c.fonte("noticias", "ORLA", ctx)[0]
        ctx["docs"][f["chave"][2:]]["horario_incerto"] = True
        self.assertFalse(auditoria.auditar(dict(fontes=[f]), d, "noticias", [], ctx)[1])

    def test_dados_indicativos_e_spread_invertido(self):
        d = c.mercado(c.T)
        d["ORLA"].update(ask=100, bid=101)
        self.assertFalse(m.checar(d, c.T, m.parametros())["ORLA"]["valido"])
        r = c.simular()
        cen = r["relatorio"][0]["risco"]["cenarios"]
        self.assertAlmostEqual(cen["spread_bps"],2.0)
        sem=dict(r["mercado"]["BRISA"],ask=None,bid=None)
        self.assertTrue(any("simultâneos" in motivo for motivo in m.risco(dict(r["propostas"][1]),sem,m.parametros())))
        self.assertLess(cen["rr_custo_duplo"], r["relatorio"][0]["rr"])

    def test_choque_final_respeita_menor_teto_a_e_b(self):
        def alterar(r, esquema):
            if esquema == a.IDEIA:
                r["exposicao_pct"] = 9
            return r

        def etapa(k, d):
            if k == "final":
                d["contexto"] = dict(
                    regime="Transição", locais=[dict(classe="acao_us", alertas=["Possível pânico"])]
                )

        r = c.simular(laboratorio=True, transformar=alterar, etapa=etapa)
        for lista in (r["propostas"], r["etapas"]["experimento"]):
            p = lista[1]
            self.assertFalse(p["aprovada"])
            self.assertFalse(p["risco_final"]["ok"])
            self.assertAlmostEqual(p["risco"]["limite_pct"], 0.0875)
        self.assertIn("contexto", r["etapas"]["fontes_finais"])

    def test_evento_inicial_omitido_no_fim_ainda_bloqueia(self):
        def etapa(k, d):
            if k == "abertura":
                d["docs"]["fed"] = dict(
                    id="fed",
                    simbolo="GLOBAL",
                    agenda=True,
                    titulo="Comunicado",
                    pais="US",
                    agendado_em=m.iso(c.T + timedelta(minutes=18)),
                )

        r = c.simular(etapa=etapa)
        self.assertFalse(r["relatorio"])
        self.assertTrue(any("Evento na janela" in x for x in r["propostas"][1]["vetos"]))

    def test_entrada_pos_sinal_conserva_limites(self):
        r = c.simular()
        p = dict(
            r["relatorio"][0],
            tipo_entrada="condicional",
            regra=dict(modo="acima", periodo="1m", volume_min=None, prazo_min=4),
        )
        barras = [(100, 102.9, 99.9, 102.8), (102.8, 102.9, 99, 99)]
        res = mesa.quantitativo.desfecho(p, barras, 60, 2)
        self.assertEqual(res["estado"], "sem_entrada")
        self.assertIn("desvio", res["cancelamento"])
        self.assertNotIn("r", res)

    def test_abstencao_coletiva_poupa_seis_sessoes(self):
        def alterar(r, esquema):
            if esquema == a.IDEIA:
                r.update(m.passar("Não há dados suficientes."))
            return r

        r = c.simular(transformar=alterar, laboratorio=True)
        self.assertEqual(r["sessoes"], 6)
        self.assertEqual(r["relatorio"], [])
        self.assertEqual(sum(len(p["votos"]) for p in r["propostas"]), 30)
        self.assertTrue(all(v["decisao"] == "sem_proposta" for p in r["propostas"] for v in p["votos"]))

    def test_triagem_so_com_velas_posteriores_e_grupos_distintos(self):
        inicio = int(c.T.timestamp()) // 300 * 300

        def foto(t, mercado):
            return t, dict(inicio=t, politica={"janela_min": 30}, mercado=mercado, versao="3.teste")

        base = dict(
            leitura={"posicao_final": 2},
            valido=True,
            classe="cripto",
            viabilidade=dict(piso_pct=1.2, horizonte_min=30),
        )
        primeira = foto(inicio, {"A": dict(base, selecionado=True), "B": dict(base, selecionado=False)})
        velas = [[100, 102, 100, 100]] + [[100, 100, 100, 100]] * 6
        fim = inicio + 1800
        depois = dict(instante=fim, fim_5m=fim, serie_5m=velas)
        segunda = foto(fim, dict(A=depois, B=dict(depois, serie_5m=velas[:-1])))
        grupos = mesa.aprendizado.observar_triagem([primeira, segunda], fim)
        self.assertEqual(
            [(g["selecionado"], g["observados"], g["superaram"]) for g in grupos],
            [(True, 1, 0), (False, 1, 1)],
        )
        pendentes = mesa.aprendizado.observar_triagem([primeira, segunda], fim - 1)
        self.assertTrue(all(g["pendentes"] == 1 and g["observados"] == 0 for g in pendentes))
        sem_cobertura = mesa.aprendizado.observar_triagem([primeira], fim + 1)
        self.assertEqual(sem_cobertura[0]["cobertura_pct"], 0)

    def test_varredura_renova_apenas_precos_antigos_e_nao_recua(self):
        dados = c.mercado(c.T)
        dados["ORLA"]["idade_s"] = 55
        copia = dict(dados["ORLA"], instante=m.iso(c.T - timedelta(seconds=20)))
        info = andamento.Andamento(lambda *args: None)
        with (
            patch.object(mesa.cotacoes, "coletar", return_value={"ORLA": copia}) as consulta,
            patch.object(mesa.radar, "medir_mercado", side_effect=lambda d: d),
            patch.object(mesa, "agora", return_value=c.T),
        ):
            mesa.atualizar_pre_selecao(dados, ["ORLA", "BRISA"], m.parametros(), info)
            self.assertIn("ORLA", consulta.call_args.args[0])
            self.assertNotIn("BRISA", consulta.call_args.args[0])
        self.assertIn("retrocedeu", dados["ORLA"]["motivo"])

    def test_conflito_nas_velas_finais_invalida_analogia(self):
        original = c.mercado(c.T)["ORLA"]
        final = c.mercado(c.T)["ORLA"]
        self.assertEqual(mesa.serie_final(original, final)["historico_5m"], original["historico_5m"])
        final["serie_5m"][-1][1] += 1
        self.assertEqual(mesa.serie_final(original, final), {})

    def test_ticker_curto_nao_e_artigo(self):
        self.assertFalse(auditoria.citado("O", "O preço da Petrobras mudou."))
        self.assertFalse(auditoria.citado("DE", "Último dia de negociação"))
        self.assertTrue(auditoria.citado("O", "Último anúncio NYSE:O"))
        self.assertTrue(auditoria.citado("DE", "Último anúncio $DE"))

    def test_extremo_exige_movimento_e_participacao(self):
        d = c.mercado(c.T)
        for x in d.values():
            x.update(volume_horario=3, variacao_15m_pct=-3)
        ambiente = dict(locais=[dict(classe="acao_us", n=6, detalhe="")])
        politicas.cenarios(d, ambiente, [], c.T, m.parametros())
        self.assertIn("Possível pânico", ambiente["locais"][0]["alertas"])
        d["ORLA"]["volume_horario"] = 1
        d["ATLAS"]["volume_horario"] = 1
        politicas.cenarios(d, ambiente, [], c.T, m.parametros())
        self.assertEqual(ambiente["locais"][0]["alertas"], [])


class Telemetria(unittest.TestCase):
    def test_sem_avanco_retroativo(self):
        info = andamento.Andamento(lambda *x: None)
        registrar = andamento.paralelo(info, 28, 40, 6)

        def chamar(k):
            registrar(k, "teste", "ativo")
            registrar(k, "teste", "erro" if k == "macro" else "concluido")

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(chamar, m.PAPEIS))
        self.assertEqual(len(info.eventos), 12)
        valores = [v["n"] for v in info.eventos]
        self.assertEqual(valores, sorted(valores))
        self.assertEqual(valores[-1], 40)
        self.assertEqual(sum(x["estado"] == "erro" for x in info.eventos), 1)

    def test_fluxo_local_comprimido_e_monitor(self):
        pronto = threading.Event()
        confirmar = threading.Event()

        def executar(modo, *args, **kwargs):
            if modo != "painel":
                info = andamento.Andamento(kwargs["progresso"])
                info(18, "Treino", "quantitativo", "ativo", "Treinamento")
                pronto.set()
                confirmar.wait(4)
            return [], {}

        with patch.object(servidor.secrets, "token_urlsafe", return_value="teste"):
            srv = servidor.criar(executar)
        fio = threading.Thread(target=srv.serve_forever, daemon=True)
        fio.start()

        def consultar(path, pedido=None):
            c = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
            try:
                c.request(
                    "POST" if pedido else "GET",
                    path,
                    body=pedido,
                    headers={
                        "Content-Type": "application/json",
                        "X-Mesa": "teste",
                        "Accept-Encoding": "gzip",
                    },
                )
                r = c.getresponse()
                return r.status, r.getheader("Content-Encoding"), r.read()
            finally:
                c.close()

        try:
            _, tipo, conteudo = consultar("/")
            self.assertEqual(tipo, "gzip")
            self.assertIn(b"V8", gzip.decompress(conteudo))
            self.assertEqual(consultar("/rodada", '{"modo":"treinamento","amplo":true}')[0], 400)
            self.assertEqual(consultar("/rodada", '{"modo":"treinamento","amplo":false}')[0], 202)
            self.assertTrue(pronto.wait(3))
            d = json.loads(consultar("/estado")[2])
            self.assertTrue(d["ocupado"])
            self.assertEqual(d["modo"], "treinamento")
            self.assertEqual(d["agentes"]["quantitativo"]["estado"], "ativo")
            self.assertEqual(d["eventos"][-1]["n"], 18)
        finally:
            confirmar.set()
            srv.shutdown()
            srv.server_close()
            fio.join()

    def test_treinamento_preserva_carteira_e_fica_offline(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(mesa.analistas, "verificar", side_effect=AssertionError),
            patch.object(mesa.radar, "recuperar", side_effect=AssertionError),
        ):
            raiz = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, "coleta"):
                mesa.executar("treinamento", raiz=raiz, progresso=lambda *x: None)
            r = c.simular()
            r["id"] = "exemplo"
            mesa.registrar(raiz, r)
            mesa.gravar_json(raiz / "Relatorio.json", r["relatorio"])
            rel = (raiz / "Relatorio.json").read_bytes()
            h, p = mesa.executar("treinamento", raiz=raiz, progresso=lambda *x: None)
            self.assertEqual(p["treinamento"]["origem"], "exemplo")
            self.assertEqual(len(h), 1)
            self.assertEqual((raiz / "Relatorio.json").read_bytes(), rel)
            self.assertEqual(
                mesa.executar("painel", raiz=raiz, progresso=lambda *x: None)[1]["treinamento"],
                p["treinamento"],
            )
            (raiz / "historico" / "exemplo.series.gz").write_bytes(b"invalido")
            with self.assertRaisesRegex(ValueError, "alterada"):
                mesa.executar("treinamento", raiz=raiz, progresso=lambda *x: None)


if __name__ == "__main__":
    unittest.main()
