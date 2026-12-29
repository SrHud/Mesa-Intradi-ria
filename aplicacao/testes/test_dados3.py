"""Contratos V3 do escoute, posicionamento, emissores, relógios e janelas de notícia. Sem rede."""

import io
import json
import sys
import unittest
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import contexto3 as cx
import cotacoes as c
import fontes as f
import motor as m
import radar
import sentimento

H = datetime(2026, 12, 28, 11, 30, 1, tzinfo=UTC)
T = int(H.timestamp()) - 1
STATUS = {"Agenda Fed": "2 registros", "Fed mensal": "1 registros", "Agenda IBGE": "5 registros"}


def ativo(s="BTC-USD", n=18):
    d = c._inicial(s)
    # Amostra invertida no tempo seria flagrada pelos testes de causalidade.
    serie = [[t, 100, 102, 98, 100, 50] for t in range(T - n * 300, T, 300)]
    d.update(
        valido=True,
        sessao="continua" if d["classe"] == "cripto" else "regular",
        instante=c._iso(T),
        preco=100,
        historico_5m=serie,
        serie_5m=[b[1:] for b in serie],
        fim_5m=c._iso(T),
        score=60,
        variacao_15m_pct=-0.5,
    )
    return d


class Escoute(unittest.TestCase):
    def setUp(self):
        self.cfg = m.parametros()
        self.enterContext(patch.object(c, "_ler", side_effect=AssertionError("Sem rede")))
        self.enterContext(patch.object(radar, "time", return_value=T + 1))

    def test_piso_separa_direcao_e_conta_uma_vez(self):
        d = ativo()
        v = cx.viabilidade(d, self.cfg, H)
        self.assertEqual((v["n"], v["alta"], v["baixa"], v["ambos"], v["qualquer"]), (1, 1, 1, 1, 1))
        self.assertAlmostEqual(v["piso_pct"], 1.2)
        self.assertEqual(cx.viabilidade(d, self.cfg, H, 100)["qualquer"], 0)

    def test_intervalos_nao_sobrepostos_e_sem_vazar_futuro(self):
        d = ativo(n=30)
        v = cx.viabilidade(d, self.cfg, H)
        self.assertEqual(v["n"], 2)
        d["historico_5m"].extend([[T, 100, 10000, 1, 100, 200], [T + 300, 100, 1000, 1, 100, 2300]])
        self.assertEqual(cx.viabilidade(d, self.cfg, H), v)
        d["historico_5m"][0] = d["historico_5m"][1]
        self.assertEqual(cx.viabilidade(d, self.cfg, H)["n"], 1)

    def test_sem_serie_preco_vencido_e_horizonte_reduzido(self):
        d = ativo()
        d["fim_sessao"] = m.iso(H + timedelta(minutes=16))
        self.assertEqual(cx.viabilidade(d, self.cfg, H)["horizonte_min"], 10)
        d["historico_5m"] = []
        self.assertIsNone(cx.viabilidade(d, self.cfg, H)["frequencia_pct"])
        self.assertFalse(cx.selecionar({"BTC-USD": d}, ["BTC-USD"], self.cfg, H))
        d = ativo()
        self.assertFalse(cx.selecionar({"BTC-USD": d}, ["BTC-USD"], self.cfg, H + timedelta(minutes=3)))

    def test_precos_horario_mudam_selecao_com_rastro(self):
        a, b = ativo(), ativo("SOL-USD")
        a["volume_horario"] = 0.3
        b.update(score=59, volume_horario=3)
        d = {"BTC-USD": a, "SOL-USD": b}
        self.assertEqual(cx.selecionar(d, d, dict(self.cfg, candidatos=1), H), ["SOL-USD"])
        self.assertFalse(a["selecionado"])
        self.assertEqual(a["leitura"]["posicao_final"], 2)
        self.assertEqual(b["leitura"]["familia"], "Absorção possível")
        b["rompimento_falso"] = True
        self.assertEqual(cx._sinal(b)[0], "Reversão")

    def test_locais_funcionam_sem_mercado_americano(self):
        mercado = {s: ativo(s) for s in ("BTC-USD", "ETH-USD", "GBPUSD=X", "EURUSD=X")}
        ctx = radar.contexto(mercado)
        self.assertEqual(ctx["regime"], "Indeterminado")
        r = {x["classe"]: x for x in ctx["locais"]}
        self.assertEqual(r["forex"]["regime"], "Dólar em alta")
        self.assertEqual(r["cripto"]["regime"], "Baixa disseminada")
        mercado["ETH-USD"]["fim_5m"] = c._iso(T - 300)
        mercado["EURUSD=X"]["instante"] = c._iso(T - 91)
        self.assertTrue(all(x["regime"] == "Indeterminado" for x in radar.contexto(mercado)["locais"]))

    def test_cache_modo_amplo_renova_livro_e_derivativos(self):
        radar._dia_anterior.cache_clear()
        self.addCleanup(radar._dia_anterior.cache_clear)
        cripto = {s: ativo(s) for s in c.AMPLIADO if c._ATIVOS[s][0] == "cripto"}
        with patch.object(radar, "_consulta", return_value=[[T, 99, 101, 100, 100, 20]]) as obter:
            radar.enriquecer(cripto, cripto)
            primeiro = obter.call_count
            obter.reset_mock()
            radar.enriquecer(cripto, cripto)
            segundo = obter.call_count
            urls = [x.args[0] for x in obter.call_args_list]
        self.assertGreaterEqual(primeiro - segundo, 20 * len(cripto))
        self.assertEqual(sum("/book?" in url for url in urls), len(cripto))
        self.assertEqual(urls.count(radar._TICKERS), 1)
        self.assertEqual(sum("granularity=300" in u for u in urls), len(cripto))

    def test_progresso_de_coleta_e_series_mantem_ordem_e_contagem(self):
        passos = []
        nomes = ["BTC-USD", "ETH-USD"]
        with patch.object(c, "_coletar_um", side_effect=ativo):
            d = radar.escanear(False, lambda *args: passos.append(args))
        self.assertEqual(list(d)[:2], c.UNIVERSO[:2])
        self.assertEqual([p[0] for p in passos], list(range(1, len(d) + 1)))
        passos.clear()
        with (
            patch.object(radar, "_consulta", return_value=None),
            patch.object(radar, "_dia_anterior", return_value=None),
        ):
            radar.enriquecer(d, nomes, lambda *args: passos.append(args))
        self.assertGreater(len(passos), 2)
        self.assertEqual(passos[-1][:2], (len(passos), len(passos)))


class Eventos(unittest.TestCase):
    def setUp(self):
        self.req = self.enterContext(patch.object(f, "ler", side_effect=OSError("Sem acesso à rede")))
        self.enterContext(patch.object(c, "_ler", side_effect=OSError("Sem acesso à rede")))

    def responder(self, dados):
        self.req.side_effect = None
        self.req.return_value = dados

    def test_ata_hora_de_verao_e_sessao(self):
        self.assertEqual(f._ny_local(datetime(2026, 8, 6, 14)).utcoffset(), timedelta(hours=-4))
        self.assertEqual(f._ny_local(datetime(2026, 12, 8, 14)).utcoffset(), timedelta(hours=-5))
        self.responder(
            b'December 2026 <div class="panel-body"><div class="col-xs-2">2:00 p.m.</div><div class="col-xs-7">FOMC Minutes</div><div class="col-xs-3">30</div></div>'
        )
        agenda = f._fed_mensal(H)
        self.assertEqual(agenda[0]["agendado_em"], "2026-12-30T19:00:00Z")
        prazo = m.hora(agenda[0]["agendado_em"])
        self.assertTrue(f.vetos("BTC-USD", prazo - timedelta(seconds=5), prazo, agenda, STATUS))
        self.assertFalse(f.vetos("BTC-USD", H, H + timedelta(minutes=30), agenda, STATUS))

    def test_hora_incerta_limita_apenas_o_mercado_relevante(self):
        self.responder(
            json.dumps(dict(items=[dict(data_divulgacao="28/12/2026 12:00:00", titulo="IPCA")]))
        )
        docs = f.ibge(H)
        self.assertIsNone(docs[0]["agendado_em"])
        self.assertTrue(f.vetos("PETR4.SA", H, H + timedelta(minutes=30), docs, STATUS))
        self.assertFalse(f.vetos("ETH-USD", H, H + timedelta(minutes=30), docs, STATUS))
        self.assertTrue(f.vetos("ETH-USD", H, H + timedelta(minutes=30), [], {}))

    def test_copom_janela_aberta_e_excecao_ata(self):
        antes = datetime(2027, 10, 27, 21, 0, tzinfo=UTC)
        docs = f._copom(antes)
        self.assertEqual(docs[0]["agendado_em"], "2027-10-27T21:30:00Z")
        self.assertEqual(docs[1]["agendado_em"], "2027-11-03T11:00:00Z")
        self.assertTrue(f.vetos("BRL=X", antes, antes + timedelta(minutes=30), docs, STATUS))
        self.assertFalse(f.vetos("BRL=X", antes, antes + timedelta(minutes=29), docs, STATUS))
        self.assertTrue(
            f.vetos("BRL=X", antes + timedelta(hours=1), antes + timedelta(hours=2), docs, STATUS)
        )

    def test_sec_mapeamento_amplo_identidade_futuro_e_republicacao(self):
        self.assertTrue(
            all(s in f.CIK for s, d in c._ATIVOS.items() if d[0] == "acao_us" and d[2] == "EQUITY")
        )
        s = "UBER"
        dados = dict(
            cik=str(f.CIK[s]),
            name="Teste",
            tickers=[s],
            filings={
                "recent": dict(
                    form=["8-K"] * 3,
                    acceptanceDateTime=[m.iso(H), m.iso(H), m.iso(H + timedelta(minutes=1))],
                    accessionNumber=["012-1", "012-1", "012-2"],
                    primaryDocument=["arquivo.htm"] * 3,
                )
            },
        )
        self.responder(json.dumps(dados))
        docs = f._normalizar(f.sec(H, s))
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["protocolo"], "012-1")
        self.assertTrue(f.vetos(s, H - timedelta(minutes=5), H + timedelta(minutes=10), docs, STATUS))
        self.assertFalse(
            f.vetos("AAPL", H - timedelta(minutes=5), H + timedelta(minutes=10), docs, STATUS)
        )
        with self.assertRaises(ValueError):
            f.sec(H, "AAPL")

    def test_cvm_dia_atual_apenas_quando_horario_verificado(self):
        dados = io.BytesIO()
        cab = "Codigo_CVM;Categoria;Data_Entrega;Link_Download;Assunto;Protocolo_Entrega\n"
        dias = ["2026-12-28", "2026-12-28T08:10:00-03:00", "2026-12-28T15:00:00Z"]
        csv = cab + "".join(
            f"9512;Fato Relevante;{dia};https://www.rad.cvm.gov.br/teste;Teste;{i}\n"
            for i, dia in enumerate(dias)
        )
        with zipfile.ZipFile(dados, "w") as z:
            z.writestr("ipe_cia_aberta_2026.csv", csv.encode("latin-1"))
        self.responder(dados.getvalue())
        docs = f.cvm(H, ["PETR4.SA"])
        self.assertEqual(len(docs), 2)
        self.assertEqual(sum(e["horario_incerto"] for e in docs), 1)
        self.assertTrue(f.vetos("PETR4.SA", H, H + timedelta(minutes=30), docs, STATUS))

    def test_cvm_rejeita_emissor_ambiguo_e_considera_apenas_ativo(self):
        f._codigo_b3.cache_clear()
        self.addCleanup(f._codigo_b3.cache_clear)
        linhas = [
            dict(issuingCompany="WEGE", codeCVM="05410", status="A"),
            dict(issuingCompany="WEGE", codeCVM="7777", status="A"),
        ]
        self.responder(json.dumps(dict(results=linhas)))
        with self.assertRaises(ValueError):
            f._codigo_b3("WEGE")
        linhas[1]["status"] = "I"
        self.responder(json.dumps(dict(results=linhas)))
        self.assertEqual(f._codigo_b3("WEGE"), "5410")

    def test_incidente_critico_nao_consume_resolucao_futura(self):
        item = dict(
            id="xyz",
            name="Erro",
            impact="critical",
            created_at=m.iso(H - timedelta(hours=1)),
            resolved_at=m.iso(H + timedelta(minutes=10)),
        )
        self.responder(json.dumps(dict(incidents=[item])))
        docs = f.cripto(H)
        self.assertTrue(f.vetos("ETH-USD", H, H + timedelta(minutes=30), docs, STATUS))
        self.assertFalse(f.vetos("NVDA", H, H + timedelta(minutes=30), docs, STATUS))
        self.assertFalse(f.cripto(H + timedelta(minutes=20))[0]["critico"])

    def test_reacao_de_pares_exclui_outra_classe_do_mesmo_emissor(self):
        dados = {s: ativo(s) for s in ("GOOGL", "AAPL", "MSFT")}
        dados["GOOG"] = dict(ativo("GOOGL"), simbolo="GOOG")
        dados["GOOG"]["serie_5m"][-2][3] = 104
        dados["MSFT"]["serie_5m"][-2][3] = 102
        e = f.evento("SEC", "Protocolo", "https://www.sec.gov", H, "GOOG", H - timedelta(minutes=10))
        f.reacoes([e], dados)
        self.assertEqual(e["reacao"]["setor"]["simbolos"], ["AAPL", "MSFT"])
        self.assertAlmostEqual(e["reacao"]["setor"]["excesso_pp"], 3)

    def test_reacao_respeita_referencia_e_sem_futuro(self):
        d = ativo("UBER")
        d["benchmark"] = "SPY"
        d["serie_5m"][-2][3] = 101
        e = f.evento("SEC", "Protocolo", "https://www.sec.gov", H, "UBER", H - timedelta(minutes=10))
        futuro = f.evento(
            "SEC", "Protocolo futuro", "https://www.sec.gov", H, "UBER", H + timedelta(minutes=1)
        )
        f.reacoes([e, futuro], {"UBER": d, "SPY": ativo("SPY")})
        self.assertAlmostEqual(e["reacao"]["impulso_pct"], 1)
        self.assertAlmostEqual(e["reacao"]["impulso_relativo_pp"], 1)
        self.assertLess(e["reacao"]["residual_pct"], 0)
        self.assertNotIn("reacao", futuro)

    def test_coleta_dinamica_acima_de_cinco_aciona_progresso_mesmo_sem_rede(self):
        simbolos = ["AAPL", "NVDA", "MSFT", "TSLA", "UBER", "AMZN"]
        passos = []
        with patch.object(f, "sec", return_value=[]) as sec:
            docs, status = f.coletar(H, simbolos, lambda *args: passos.append(args))
        self.assertEqual(sec.call_count, 6)
        self.assertEqual(len(passos), passos[-1][1])
        self.assertEqual(passos[-1][0], passos[-1][1])
        self.assertTrue(f.vetos("NVDA", H, H + timedelta(minutes=30), docs, status))


class Conectividade(unittest.TestCase):
    def test_retry_unico_so_em_falha_de_transporte(self):
        with (
            patch.object(f.urllib.request, "build_opener") as abrir,
            patch.object(f, "sleep"),
            patch.object(c, "_ritmo"),
        ):
            consulta = abrir.return_value.open
            consulta.side_effect = [f.URLError("temporário"), io.BytesIO(b"ok")]
            self.assertEqual(f.ler(f.IBGE), b"ok")
            self.assertEqual(consulta.call_count, 2)
            consulta.reset_mock()
            consulta.side_effect = f.HTTPError(f.IBGE, 403, "Acesso recusado", None, None)
            with self.assertRaises(f.HTTPError):
                f.ler(f.IBGE)
            self.assertEqual(consulta.call_count, 1)
            consulta.reset_mock()
            consulta.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                f.ler(f.IBGE)
            self.assertEqual(consulta.call_count, 2)


class Sentimento(unittest.TestCase):
    def test_cot_defasagem_identidade_e_conflito(self):
        def cot(dia, nome="EURO FX"):
            return dict(
                cftc_contract_market_code="099741",
                contract_market_name=nome,
                report_date_as_yyyy_mm_dd=dia,
                lev_money_positions_long="20",
                lev_money_positions_short="30",
            )

        dados = [cot("2026-12-27"), cot("2026-12-29"), cot("2026-12-28", "OUTRO"), cot("2026-12-12")]
        with patch.object(c, "_ler", return_value=dados):
            x = sentimento._cot(H, True)["EURUSD=X"]
            self.assertIsNone(x["instante"])
            self.assertEqual(x["saldos_liquidos"]["alavancados"], -10)
            self.assertEqual(x["referencia"], "2026-12-27")
            dados.append(cot("2026-12-27"))
            self.assertFalse(sentimento._cot(H, True))

    def test_diferencia_posicao_e_fluxo_e_detecta_leituras_vencidas(self):
        d = {
            "medidas": [
                dict(tipo="cot_futuros", instante=None, local=False),
                dict(tipo="agressao_spot", instante=m.iso(H - timedelta(seconds=91)), local=False),
            ],
            "avisos": [],
            "diferenca_spot_pct": 1,
        }
        sentimento.classificar(d, H)
        self.assertIn("Posição defasada", d["cobertura"])
        self.assertIn("fora da janela", d["cobertura"])
        self.assertNotIn("Fluxo imediato", d["cobertura"])
        self.assertIsNone(d["diferenca_spot_pct"])


if __name__ == "__main__":
    unittest.main()
