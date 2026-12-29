"""Decisões da V5 em velas fictícias. Bibliotecas padrão, sem rede."""

import json
import unittest
from datetime import UTC, datetime, timedelta

import contexto3
import decisao5
import motor as m
import politicas

H = datetime(2026, 12, 28, 14, 30, 15, tzinfo=UTC)
C = int(H.timestamp()) - 15
CFG = m.parametros()


def instrumento(s="AAPL", alto=106, baixo=99):
    serie = [[100, alto, baixo, 100, 100]] * 21
    return dict(
        simbolo=s,
        classe="acao_us",
        valido=True,
        sessao="regular",
        preco=100,
        bid=99.99,
        ask=100,
        instante=m.iso(H),
        fim_5m=m.iso(H - timedelta(seconds=15)),
        fim_sessao=m.iso(H + timedelta(hours=4)),
        score=48,
        atr_14=1,
        serie_5m=serie,
        tempos={"5m": {}},
        fase="Continuação",
        variacao_15m_pct=0,
    )


def serie(s, sent=1, n=49):
    d = instrumento(s)
    d["serie_5m"] = []
    arr = []
    for k in range(1, n + 1):
        fecho = 100 + sent * (0.2 * k + 0.01 * k * k)
        arr.append([C - 300 * (n + 1 - k), fecho, fecho + 0.1, fecho - 0.1, fecho, 200])
    d["historico_5m"] = arr
    d["preco"] = arr[-1][4]
    if s.endswith("-USD"):
        d.update(classe="cripto", sessao="continua")
    elif s.endswith("=X"):
        d.update(classe="forex")
    return d


def proposta():
    return dict(
        simbolo="AAPL",
        lado="compra",
        tipo_entrada="imediata",
        entrada=100,
        stop=99,
        alvo=103,
        exposicao_pct=5,
        custo_bps=20,
        vetos=[],
        quantitativo={"suficiente": False},
    )


class Viabilidade(unittest.TestCase):
    def test_compra_geometria_custo_e_limite(self):
        p = decisao5.plano(instrumento(), CFG, H)
        compra = p["compra"]
        self.assertEqual(p["estado"], "Investigar")
        self.assertTrue(compra["viavel"])
        self.assertFalse(p["venda"]["viavel"])
        self.assertEqual((compra["entrada"], compra["stop"], compra["barreira"]), (100, 99, 106))
        self.assertEqual(compra["necessario_pct"], 2.24)
        self.assertEqual(compra["alvo_min"], 102.24)
        self.assertAlmostEqual(compra["custo_max_bps"], 133.3333)
        self.assertEqual(compra["pior_entrada"], 100.15)
        self.assertGreater(compra["rr_pior"], compra["rr_estresse"])
        self.assertEqual(p["piso_atr"], 0.24)
        json.dumps(p, allow_nan=False)

    def test_venda_inverte_barreira_e_stop(self):
        d = instrumento(alto=101, baixo=94)
        d.update(bid=100, ask=100.01)
        venda = decisao5.plano(d, CFG, H)["venda"]
        self.assertTrue(venda["viavel"])
        self.assertEqual((venda["stop"], venda["barreira"]), (101, 94))
        self.assertAlmostEqual(venda["pior_entrada"], 99.85)
        self.assertEqual(venda["alvo_min"], 97.76)
        self.assertEqual(venda["necessario_pct"], 2.24)

    def test_pivo_proximo_precede_extremo(self):
        d = instrumento()
        d["serie_5m"][-3:] = [
            [100, 100.8, 99, 100, 100],
            [100, 101.5, 99, 100, 100],
            [100, 101.1, 99, 100, 100],
        ]
        p = decisao5.plano(d, CFG, H)["compra"]
        self.assertEqual(p["barreira"], 101.5)
        self.assertLess(p["custo_max_bps"], 0)
        self.assertFalse(p["viavel"])

    def test_sem_extrapolacao_quando_supera_maxima(self):
        d = instrumento()
        d.update(preco=107, ask=107, bid=106.99)
        p = decisao5.plano(d, CFG, H)
        self.assertIsNone(p["compra"]["barreira"])
        self.assertIsNone(p["compra"]["rr_pior"])
        self.assertEqual(p["estado"], "Observação")

    def test_barreira_na_entrada_nao_desaparece(self):
        d = instrumento(alto=100)
        x = decisao5.plano(d, CFG, H)["compra"]
        self.assertEqual(x["espaco_pct"], 0)
        self.assertFalse(x["viavel"])

    def test_livro_ausente_e_spread_superior_ao_piso(self):
        d = instrumento()
        d.update(bid=None, ask=None)
        p = decisao5.plano(d, CFG, H)
        self.assertEqual(p["estado"], "Observação")
        self.assertIsNone(p["spread_bps"])
        d.update(bid=99, ask=100)
        p = decisao5.plano(d, CFG, H)
        self.assertGreater(p["custo_bps"], 100)
        self.assertAlmostEqual(p["compra"]["necessario_pct"], 5.030303)

    def test_prazo_piso_e_hora_vencida(self):
        d = instrumento()
        d["fim_sessao"] = m.iso(H + timedelta(minutes=6))
        p = decisao5.plano(d, CFG, H)
        self.assertEqual(p["prazo_min"], 1)
        self.assertEqual(p["estado"], "Observação")
        d = instrumento()
        d["atr_14"] = 0.1
        p = decisao5.plano(d, CFG, H)
        self.assertFalse(p["compra"]["viavel"])
        self.assertIn("análogos", p["compra"]["motivo"])
        self.assertFalse(
            decisao5.plano(instrumento(), CFG, H + timedelta(seconds=91))["compra"]["viavel"]
        )

    def test_preco_futuro_e_sem_serie_gravam_ausencia(self):
        d = instrumento()
        d["fim_5m"] = m.iso(H + timedelta(seconds=285))
        self.assertFalse(decisao5.plano(d, CFG, H)["compra"]["viavel"])
        d = instrumento()
        d.pop("serie_5m")
        self.assertIsNone(decisao5.plano(d, CFG, H)["compra"]["necessario_pct"])

    def test_margem_consumida_pelo_desvio_maximo(self):
        d = instrumento(alto=102.30)
        p = decisao5.plano(d, CFG, H)["compra"]
        self.assertGreater(p["espaco_pct"], p["necessario_pct"])
        self.assertLess(p["rr_pior"], 2)
        self.assertFalse(p["viavel"])

    def test_prioridade_antes_do_score_sem_eliminar_pesquisa(self):
        d = {"AAPL": instrumento(), "MSFT": dict(instrumento("MSFT", 101), score=91)}
        escolhidos = contexto3.selecionar(d, d, dict(CFG, candidatos=1), H)
        self.assertEqual(escolhidos, ["AAPL"])
        self.assertEqual(d["MSFT"]["plano5"]["estado"], "Observação")
        self.assertEqual(contexto3.selecionar(d, d, CFG, H), ["AAPL", "MSFT"])
        self.assertTrue(d["MSFT"]["selecionado"])


class Mercados(unittest.TestCase):
    def setUp(self):
        self.d = {s: serie(s) for s in ("BTC-USD", "ETH-USD", "EURUSD=X")}

    def test_alinhamento_retorno_e_regimes(self):
        x = decisao5.entre_mercados(self.d, H, CFG)
        self.assertEqual(len(x["macro5"]), 2)
        self.assertEqual(x["macro5"][0]["regime"], "Direções mistas")
        self.assertLess(x["macro5"][0]["classes"]["forex"], 0)
        self.assertGreater(x["macro5"][0]["classes"]["cripto"], 0)
        self.assertTrue(x["choques5"])
        r = x["relacoes5"][0]
        self.assertEqual((r["r"], r["n"], r["n_curta"]), (1.0, 48, 6))
        self.assertEqual(r["fim"], m.iso(H - timedelta(seconds=15)))

    def test_futuro_lacuna_e_precos_defasados(self):
        self.d["BTC-USD"]["historico_5m"].append([C, 1, 1, 1, 1, 1])
        r = decisao5.entre_mercados(self.d, H, CFG)
        self.assertTrue(all(x["r"] == 1 for x in r["relacoes5"]))
        del self.d["BTC-USD"]["historico_5m"][-8]
        r = decisao5.entre_mercados(self.d, H, CFG)
        self.assertEqual(r["relacoes5"], [])
        r = decisao5.entre_mercados(self.d, H + timedelta(seconds=100), CFG)
        self.assertTrue(all(g["regime"] == "Indeterminado" for g in r["macro5"]))
        self.assertFalse(r["choques5"])

    def test_serie_constante_nao_equivale_a_correlacao_zero(self):
        self.d["BTC-USD"] = instrumento("BTC-USD")
        self.assertFalse(decisao5.entre_mercados(self.d, H, CFG)["relacoes5"])

    def test_correlacao_nao_conta_duplicata_ou_vela_aberta(self):
        a, b = self.d["BTC-USD"], self.d["ETH-USD"]
        a["historico_5m"].append(a["historico_5m"][-3])
        a["historico_5m"].append([C, 1, 1, 1, 1, 1])
        b["historico_5m"].append([C, 1, 1, 1, 1, 1])
        x = politicas.correlacionados(self.d, ["BTC-USD", "ETH-USD"])
        self.assertEqual(x["BTC-USD"]["ETH-USD"]["n"], 46)

    def test_alertas_europeus_por_dia(self):
        doc = dict(
            agenda=True,
            pais="EU",
            simbolo="EURUSD=X",
            titulo="Decisão monetária",
            referencia="2026-12-28",
        )
        ambiente = {"locais": [dict(classe="forex", detalhe="", n=1)]}
        r = politicas.cenarios(self.d, ambiente, [doc], H, CFG)
        self.assertIn("Hora a conferir", r["locais"][0]["alertas"][0])
        self.assertFalse(
            decisao5.alertas_europa(self.d, [dict(doc, referencia="2026-12-29")], H, CFG)
        )

    def test_agenda_setorial_nao_vaza_para_outras_classes(self):
        x = {"locais": [dict(classe="cripto", detalhe="", n=1)]}
        doc = dict(
            agenda=True,
            pais="US",
            simbolo="USO",
            agendado_em=m.iso(H + timedelta(minutes=5)),
            titulo="Petróleo",
        )
        self.assertFalse(politicas.cenarios(self.d, x, [doc], H, CFG)["locais"][0]["alertas"])


class Risco(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(cfg=CFG, ambiente={}, posicoes=[], perdas=0, inicio=H, agora=H)

    def test_hipotese_de_estresse_nao_veta_preco_observado_valido(self):
        p = proposta()
        x = politicas.adaptar(p, instrumento(alto=102.9), self.ctx, {})
        self.assertTrue(x["ok"])
        c = x["cenarios"]
        self.assertLess(c["rr_pior"], 2)
        self.assertGreater(c["limite_preco_rr"], 100)
        self.assertTrue(c["barreira_antes_alvo"])
        self.assertEqual(c["perda_conjunta_pct"], 0.06)
        self.assertEqual(c["abertas"], 0)

    def test_entrada_executavel_abaixo_de_2r_bloqueia(self):
        p = proposta()
        d = instrumento()
        d.update(preco=100.145, bid=100.14, ask=100.15)
        x = politicas.adaptar(p, d, self.ctx, {})
        self.assertFalse(x["ok"])
        self.assertTrue(any("Entrada observada" in motivo for motivo in p["vetos"]))

    def test_exposicoes_ativas_sem_contar_vencidas(self):
        self.ctx["posicoes"] = [
            ("NVDA", 0.19, m.iso(H + timedelta(minutes=1))),
            ("MSFT", 0.15, m.iso(H - timedelta(minutes=2))),
        ]
        c = politicas.adaptar(proposta(), instrumento(), self.ctx, {})["cenarios"]
        self.assertEqual(c["abertas"], 1)
        self.assertEqual(c["perda_conjunta_pct"], 0.25)
        self.assertEqual(c["perda_correlata_pct"], 0.19)

    def test_margem_adversa_compra(self):
        d = instrumento()
        c = politicas.adaptar(proposta(), d, self.ctx, {})["cenarios"]
        self.assertFalse(c["risco_pior_ok"])
        self.assertGreater(c["desvio_viavel_bps"], 0)
        self.assertLess(c["desvio_viavel_bps"], CFG["desvio_max_bps"])
        e = 100 * (1 + c["desvio_viavel_bps"] / 10000)
        self.assertFalse(m.risco(dict(proposta(), entrada=e), d, CFG))
        self.assertTrue(m.risco(dict(proposta(), entrada=e + 0.0001), d, CFG))
        self.assertLess(c["rr_choque"], c["rr_pior"])

    def test_margem_adversa_venda(self):
        d = instrumento()
        p = dict(proposta(), lado="venda", alvo=97, stop=101)
        c = politicas.adaptar(p, d, self.ctx, {})["cenarios"]
        self.assertLess(c["pior_entrada"], c["limite_preco_rr"])
        e = 100 * (1 - c["desvio_viavel_bps"] / 10000)
        self.assertFalse(m.risco(dict(p, entrada=e), d, CFG))
        self.assertTrue(m.risco(dict(p, entrada=e - 0.0001), d, CFG))

    def test_choque_com_exposicao_anterior_limita_margem(self):
        self.ctx["posicoes"] = [("BOVA11.SA", 0.939, m.iso(H + timedelta(minutes=1)))]
        p = dict(proposta(), alvo=104)
        c = politicas.adaptar(p, instrumento(), self.ctx, {})["cenarios"]
        self.assertFalse(c["risco_pior_ok"])
        self.assertGreater(c["perda_conjunta_pior_pct"], 1)
        self.assertLess(c["desvio_viavel_bps"], 3)
        self.assertFalse(p["vetos"])

    def test_teto_dia(self):
        self.ctx["posicoes"] = [("NVDA", 0.95, m.iso(H + timedelta(minutes=1)))]
        p = proposta()
        self.assertFalse(politicas.adaptar(p, instrumento(), self.ctx, {})["ok"])
        self.assertTrue(any("simultâneas" in v for v in p["vetos"]))


if __name__ == "__main__":
    unittest.main()
