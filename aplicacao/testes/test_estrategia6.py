"""Cenários determinísticos para estrutura, preços de saída e fila manual da V6."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
import unittest

import estrategia6 as e
import motor as m

H = datetime(2026, 12, 28, 14, 0, 15, tzinfo=UTC)
Q = H - timedelta(seconds=15)
CFG = dict(m.parametros(), custos6={}, ruido_atr6=0.25)


def linha(hora=H, *, ask=100.0, reteste=False):
    fim = int(hora.timestamp() // 300) * 300
    velas = [[100, 104, 99.5, 100, 12] for _ in range(21)]
    if reteste:
        for i, alto in enumerate([100.1, 100.2, 100.1, 100.1]):
            velas[i - 4][1] = alto
        completas = int((hora - H).total_seconds() // 300)
        velas.extend(
            [[100, 100.27, 99.9, 100.21, 30], [100.21, 100.8, 100.1, 100.5, 30]][:completas]
        )
    return dict(
        simbolo="AAA",
        classe="acao_us",
        moeda="USD",
        fonte="Bolsa",
        valido=True,
        instante=m.iso(hora),
        fim_5m=m.iso(datetime.fromtimestamp(fim, UTC)),
        preco=ask,
        ask=ask,
        bid=ask - 0.01,
        atr_14=1,
        serie_5m=velas[-21:],
        fim_sessao=m.iso(hora + timedelta(hours=3)),
        sessao="regular",
    )


def fila(d, agora=H, hist=None, cfg=CFG):
    dados = {"AAA": d} if d else {}
    return e.avaliar(dados, hist or [], cfg, agora)


def retrato(d, agora=H, hist=None):
    return dict(modo="coleta", fim=m.iso(agora), fila6=fila(d, agora, hist))


def item(d, agora=H, hist=None, cfg=CFG):
    return fila(d, agora, hist, cfg)["itens"][0]


class Custos(unittest.TestCase):
    def test_prioriza_simbolo_sem_somar_piso_ou_praca(self):
        taxas = dict(entrada_bps=6, saida_bps=2, deslizamento_bps=1)
        cfg = dict(
            CFG,
            custos6=dict(simbolos={"AAA": taxas}, pracas={"Bolsa": dict(taxas, entrada_bps=10)}),
        )
        e.validar_custos(cfg)
        d = linha()
        d.update(bid=100, ask=100.02)
        c = e.custo(d, cfg)
        self.assertEqual(c["origem"], "Símbolo")
        self.assertAlmostEqual(c["total_bps"], 11, 5)
        d.update(simbolo="BBB")
        self.assertAlmostEqual(e.custo(d, cfg)["total_bps"], 15, 5)
        d.update(fonte="Outra")
        self.assertEqual(e.custo(d, cfg)["total_bps"], 8)

    def test_spread_sem_chave_ou_com_livro_ausente(self):
        d = linha()
        d.update(bid=100, ask=100.5)
        self.assertEqual(e.custo(d, CFG)["total_bps"], 50)
        d.update(bid=None, ask=None)
        c = e.custo(d, CFG)
        self.assertIsNone(c["spread_bps"])
        self.assertEqual(c["total_bps"], 8)
        self.assertFalse(c["executavel"])
        self.assertEqual(item(d)["estado"], e.FORMACAO)

    def test_rejeita_taxa_invalida_e_chave_inesperada(self):
        for numero in [-1, None, False, float("inf"), 10000, "5"]:
            with self.subTest(numero=numero), self.assertRaises(ValueError):
                taxas = dict(entrada_bps=numero, saida_bps=2, deslizamento_bps=1)
                e.validar_custos(dict(CFG, custos6=dict(simbolos={"AAA": taxas})))
        for invalido in [None, {"AAA": {}}, {"pracas": []}, {"pracas": {" ": {}}}]:
            with self.assertRaises(ValueError):
                e.validar_custos(dict(CFG, custos6=invalido))
        with self.assertRaises(ValueError):
            e.validar_custos(dict(CFG, ruido_atr6=-0.1))

    def test_stop_dentro_do_spread_invalida_compra_e_venda(self):
        d = linha()
        d.update(bid=0.5256, ask=0.526, atr_14=0.001)
        for lado, entrada in [("compra", d["ask"]), ("venda", d["bid"])]:
            p = dict(lado=lado, entrada=entrada, stop=0.5259, custo_bps=40)
            self.assertIn("spread", " ".join(e.bloqueios(p, d, CFG)))

    def test_margem_de_ruido_e_custo(self):
        p = dict(lado="compra", entrada=100, stop=99.74, custo_bps=8)
        self.assertEqual(e.bloqueios(p, linha(), CFG), [])
        self.assertIn("ruído", " ".join(e.bloqueios(dict(p, stop=99.75), linha(), CFG)))
        self.assertIn("Custo", " ".join(e.bloqueios(dict(p, custo_bps=5), linha(), CFG)))
        self.assertTrue(e.bloqueios(p, dict(linha(), ask=None), CFG))


class Estrutura(unittest.TestCase):
    def test_compra_imediata_duas_ofertas_com_preco_pior_e_margem(self):
        d = linha()
        x = item(d)
        self.assertIs(x, d["estrategia6"])
        self.assertTrue(x["pronto"])
        self.assertEqual(x["tipo_entrada"], "imediata")
        self.assertEqual((x["entrada"], x["stop"], x["alvo"]), (100, 99.5, 104))
        self.assertGreaterEqual(x["rr_pior"], 2)
        self.assertNotIn("votos", x)
        json.dumps(x, allow_nan=False)

    def test_venda_usa_bid(self):
        d = linha()
        d.update(bid=100, ask=100.02, serie_5m=[[100, 100.5, 96, 100, 20]] * 21)
        x = item(d)
        self.assertEqual((x["lado"], x["entrada"], x["stop"], x["alvo"]), ("venda", 100, 100.5, 96))

    def test_pivo_estreito_exige_estrutura_mais_distante(self):
        d = linha()
        d["serie_5m"][-3:] = [[100, 104, 99.94, 100], [100, 104, 99.9, 100], [100, 104, 99.91, 100]]
        x = item(d)
        self.assertEqual(x["niveis"][0]["suporte"], 99.9)
        self.assertEqual(x["stop"], 99.5)
        self.assertTrue(x["pronto"])

    def test_nao_usa_vela_do_futuro_ou_periodo_incompleto(self):
        d = linha()
        inicio = int(Q.timestamp())
        d["historico_5m"] = [[inicio - i * 300, 100, 107, 99, 100, 5] for i in range(84, 21, -1)]
        d["historico_5m"].append([inicio, 100, 5555, 77, 100, 5])
        eq = item(d)["niveis"]
        self.assertEqual([x["periodo"] for x in eq], ["5m", "15m", "60m"])
        self.assertEqual([x["barras"] for x in eq], [21, 21, 7])
        self.assertEqual([x["resistencia"] for x in eq], [104, 107, 107])
        d["inicio_sessao"] = m.iso(Q - timedelta(hours=2))
        eq = item(d)["niveis"]
        self.assertEqual(eq[-1]["barras"], 2)
        self.assertIsNone(eq[-1]["resistencia"])

    def test_periodos_longos_interrompidos_em_lacuna(self):
        d = linha()
        inicio = int(Q.timestamp())
        d["historico_5m"] = [
            [inicio - i * 300, 100, 107, 99, 100, 5] for i in range(84, 21, -1) if i != 23
        ]
        eq = item(d)["niveis"]
        self.assertEqual([x["barras"] for x in eq], [21, 7, 1])

    def test_dados_vencidos_ou_futuros_nao_geram_hipotese(self):
        for ajuste in [
            dict(instante=m.iso(H + timedelta(seconds=1))),
            dict(instante=m.iso(H - timedelta(seconds=91))),
            dict(divergencia=True),
            dict(valido=False),
            dict(somente_referencia=True),
        ]:
            self.assertFalse(fila(dict(linha(), **ajuste))["itens"])


class Transicoes(unittest.TestCase):
    def setUp(self):
        self.r1 = retrato(linha(reteste=True))
        self.velha = deepcopy(self.r1)
        self.x = self.r1["fila6"]["itens"][0]
        self.t2 = H + timedelta(minutes=10)
        self.d2 = linha(self.t2, reteste=True, ask=100.5)

    def test_confirmacao_exige_vela_inteira_e_entrada_exige_oferta(self):
        self.assertEqual(self.x["estado"], e.CONFIRMACAO)
        self.assertEqual(self.x["nivel"], 100.2)
        # A primeira barra se iniciou 15 s antes da criação. Não confirma a hipótese.
        t = H + timedelta(minutes=5)
        self.assertEqual(
            item(linha(t, reteste=True, ask=100.3), t, [self.r1])["estado"], e.CONFIRMACAO
        )
        r2 = retrato(self.d2, self.t2, [self.r1])
        y = r2["fila6"]["itens"][0]
        self.assertEqual(y["estado"], e.ENTRADA)
        self.assertGreater(y["distancia_bps"], CFG["desvio_max_bps"])
        self.assertEqual(y["confirmado_em"], m.iso(Q + timedelta(minutes=10)))
        t = self.t2 + timedelta(seconds=30)
        z = item(linha(t, reteste=True, ask=100.19), t, [self.r1, r2])
        self.assertEqual(z["estado"], e.PRONTA)
        self.assertEqual(z["tipo_entrada"], "imediata")
        self.assertEqual(z["entrada"], 100.19)
        self.assertEqual(z["nivel"], 100.2)
        self.assertEqual(z["validade"], self.x["validade"])
        self.assertEqual(z["reteste_em"], m.iso(t))
        self.assertEqual(self.velha, self.r1)

    def test_nova_cotacao_nao_pode_ultrapassar_tolerancia(self):
        d = linha(self.t2, reteste=True, ask=99.8)
        z = item(d, self.t2, [self.r1])
        self.assertEqual(z["estado"], e.INVALIDA)
        self.assertIn("desvio", z["motivo"])

    def test_nao_inventa_toque_em_leitura_repetida(self):
        r2 = retrato(self.d2, self.t2, [self.r1])
        d = linha(self.t2, reteste=True, ask=100.2)
        x = item(d, self.t2 + timedelta(seconds=1), [r2])
        self.assertEqual(x["estado"], e.ENTRADA)

    def test_lacuna_ou_toque_do_stop_invalidam(self):
        for linha_alterada in [[100, 101, 99.2, 100.1], [100, 99, 98, 100]]:
            d = deepcopy(self.d2)
            d["serie_5m"][-1] = linha_alterada
            self.assertEqual(item(d, self.t2, [self.r1])["estado"], e.INVALIDA)

    def test_mudanca_de_praca_custo_ou_revisao_invalida(self):
        x = item(dict(self.d2, fonte="Outra"), self.t2, [self.r1])
        self.assertEqual(x["estado"], e.INVALIDA)
        taxas = dict(entrada_bps=120, saida_bps=120, deslizamento_bps=10)
        cfg = dict(CFG, custos6=dict(simbolos={"AAA": taxas}))
        x = item(self.d2, self.t2, [self.r1], cfg)
        self.assertEqual(x["estado"], e.INVALIDA)
        r2 = retrato(self.d2, self.t2, [self.r1])
        t = self.t2 + timedelta(seconds=35)
        d = linha(t, reteste=True, ask=100.19)
        d["serie_5m"][-1][3] = 100.15
        self.assertEqual(item(d, t, [r2])["estado"], e.INVALIDA)

    def test_fora_da_rodada_nao_renova_validade(self):
        x = item(None, self.t2, [self.r1])
        self.assertEqual(x["estado"], e.CONFIRMACAO)
        self.assertFalse(x["executavel"])
        self.assertEqual(x["validade"], self.x["validade"])
        expira = m.hora(self.x["validade"])
        y = fila(None, expira, [self.r1])
        self.assertEqual(y["itens"][0]["estado"], e.INVALIDA)
        self.assertEqual(y["resumo"][e.INVALIDA], 1)
        z = fila(linha(expira), expira, [self.r1])
        self.assertEqual(z["encerradas"][0]["estado"], e.INVALIDA)
        self.assertEqual(z["itens"][0]["criado_em"], m.iso(expira))

    def test_rejeita_historico_demonstrativo_ou_futuro(self):
        for r in [
            dict(self.r1, modo="demonstracao"),
            dict(self.r1, fim=m.iso(self.t2 + timedelta(seconds=1))),
        ]:
            self.assertFalse(fila(None, self.t2, [r])["itens"])

    def test_espera_de_agenda_nao_vira_reteste(self):
        anterior = retrato(linha())
        anterior["fila6"]["itens"][0].update(
            estado=e.CONFIRMACAO, pronto=False, motivo="Aguardar agenda macro."
        )
        t = H + timedelta(seconds=10)
        x = item(linha(t), t, [anterior])
        self.assertEqual(x["tipo_entrada"], "imediata")
        self.assertIsNone(x["confirmado_em"])
        self.assertTrue(x["pronto"])

    def test_alvo_nao_pode_ser_abreviado_para_forcar_ativacao(self):
        d = dict(self.d2, atr_14=0.5)
        y = item(d, self.t2, [self.r1])
        self.assertEqual(y["estado"], e.INVALIDA)
        self.assertEqual(y["alvo"], self.x["alvo"])

    def test_reteste_na_direcao_de_venda(self):
        def espelhar(d):
            d.update(ask=200 - d["bid"], bid=200 - d["ask"], preco=200 - d["preco"])
            d["serie_5m"] = [
                [200 - a, 200 - l, 200 - h, 200 - c, v] for a, h, l, c, v in d["serie_5m"]
            ]
            return d

        r1 = retrato(espelhar(linha(reteste=True)))
        x = r1["fila6"]["itens"][0]
        self.assertEqual(x["estado"], e.CONFIRMACAO)
        self.assertEqual(x["lado"], "venda")
        r2 = retrato(espelhar(self.d2), self.t2, [r1])
        self.assertEqual(r2["fila6"]["itens"][0]["estado"], e.ENTRADA)
        t = self.t2 + timedelta(seconds=30)
        z = item(espelhar(linha(t, reteste=True, ask=100.19)), t, [r2])
        self.assertEqual(z["estado"], e.PRONTA)
        self.assertAlmostEqual(z["entrada"], 99.81)
        self.assertGreaterEqual(z["rr_pior"], 2)
