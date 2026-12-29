"""Testes determinísticos. Não acessam cotações, terminais nem modelos."""

import json
import unittest
from datetime import timedelta
import cenarios as c
import inteligencia7 as i
import motor as m
import analistas as a


class Inteligencia(unittest.TestCase):
    def setUp(self):
        self.ctx = c.contexto(c.T)
        self.d = c.mercado(c.T)["ORLA"]
        self.d.update(
            historico_5m=[],
            serie_5m=[[100, 101, 99, 100, 100] for _ in range(11)] + [[100, 103, 99.5, 102, 240]],
        )
        self.dados = {"ORLA": self.d}

    def ativo(self):
        return i.preparar(self.dados, self.ctx)["ativos"]["ORLA"]

    def padrao(self, nome):
        return next(x for x in self.ativo()["estrategias"] if x["nome"] == nome)

    def test_rompimento_e_reteste(self):
        self.assertEqual(self.padrao("Rompimento")["lado"], "compra")
        self.assertEqual(self.padrao("Rompimento")["nivel"], 101)
        self.d["serie_5m"][-2:] = [[100, 103, 99.5, 102, 200], [102, 104, 100, 103, 210]]
        self.assertEqual(self.padrao("Reteste")["estado"], i.PADRAO)
        self.assertEqual(self.padrao("Rompimento")["estado"], i.SEM)
        self.d["serie_5m"][-2:] = [[100, 101, 97, 98, 200], [98, 100, 96, 97, 210]]
        self.assertEqual(self.padrao("Reteste")["lado"], "venda")

    def test_rompimento_exige_volume_e_regime(self):
        self.d.update(volume_horario=1.49)
        self.assertEqual(self.padrao("Rompimento")["estado"], i.SEM)
        self.d.update(amostra_horario=4)
        self.assertEqual(self.padrao("Rompimento")["estado"], i.PADRAO)
        self.d.update(regime="Volatilidade elevada")
        self.assertEqual(self.padrao("Rompimento")["estado"], i.FORA)
        self.d.update(classe="forex", regime="Lateral", vwap=100)
        self.assertEqual(self.padrao("Rompimento")["estado"], i.INCOMPLETO)
        self.assertEqual(self.padrao("Retorno à VWAP")["estado"], i.INCOMPLETO)

    def test_pullback_exige_tendencia(self):
        self.d["serie_5m"][-3][3] = 100.5
        self.assertEqual(self.padrao("Pullback")["estado"], i.FORA)
        self.d.update(regime="Tendência de alta")
        self.assertEqual(self.padrao("Pullback")["lado"], "compra")

    def test_reversao_e_falso_rompimento(self):
        teste = [100, 100, 98, 99.2, 200]
        self.d.update(vwap=100)
        self.d["serie_5m"][-2:] = [teste, [99.2, 100, 99, 99.7, 240]]
        for nome in ["Reversão à média", "Falso rompimento", "Retorno à VWAP"]:
            self.assertEqual(self.padrao(nome)["lado"], "compra")
        teste[1] = 103
        self.assertEqual(self.padrao("Falso rompimento")["estado"], i.SEM)

    def test_gap_sem_inventar_fechamento_anterior(self):
        inicio = m.hora(self.d["fim_5m"]) - timedelta(hours=1)
        self.d.update(
            inicio_sessao=m.iso(inicio),
            historico_5m=[
                [int(inicio.timestamp()) + j * 300, *v] for j, v in enumerate(self.d["serie_5m"])
            ],
        )
        self.assertEqual(self.padrao("Gap de abertura")["estado"], i.INCOMPLETO)
        self.d.update(fechamento_anterior=95)
        self.assertEqual(self.padrao("Gap de abertura")["lado"], "compra")
        self.d.update(classe="cripto")
        self.assertEqual(self.padrao("Gap de abertura")["estado"], i.INCOMPLETO)

    def test_recusa_serie_curta_futura_vencida_ou_com_lacuna(self):
        for mudanca in [
            dict(serie_5m=self.d["serie_5m"][-11:]),
            dict(fim_5m=m.iso(c.T + timedelta(minutes=3))),
            dict(instante=m.iso(c.T - timedelta(minutes=8))),
            dict(serie_5m=[*self.d["serie_5m"][:-3], [], *self.d["serie_5m"][-2:]]),
            dict(divergencia=True),
        ]:
            with self.subTest(campos=list(mudanca)):
                x = i.preparar({"ORLA": {**self.d, **mudanca}}, self.ctx)
                self.assertFalse(x["padroes"])
                self.assertTrue(
                    all(p["estado"] == i.INCOMPLETO for p in x["ativos"]["ORLA"]["estrategias"])
                )

    def test_custo_sem_ofertas(self):
        self.d.update(bid=None, ask=None)
        self.assertEqual(self.ativo()["tetos_bps"], dict(compra=None, venda=None))
        self.assertTrue(self.ativo()["alertas"])

    def test_pacote_cego_por_autor_versao_e_corte(self):
        corte = int(c.T.timestamp() * 1e6)
        x = dict(
            disponivel_us=corte - 1,
            versao=self.ctx["versao"],
            motivo="meu teste",
            direcao="vetado",
            calibracao=dict(medidas=29, dias=6, acertos=3),
        )
        self.ctx["memoria7"] = {
            "scout": {"ORLA": [dict(x, versao="antiga"), dict(x, disponivel_us=corte), x]},
            "risco": {"ORLA": [dict(x, motivo="outro agente")]},
        }
        self.assertEqual(i.preparar(self.dados, self.ctx)["memorias"], 2)
        p = a._recorte6("ORLA", self.d, "scout", self.ctx, False)
        self.assertEqual(p["historico_particular"], [dict(motivo="meu teste")])
        self.assertFalse({"estrategias", "tetos_bps", "vigiar"} & p.keys())
        self.assertNotIn("outro agente", json.dumps(p))
        self.assertNotIn(
            "historico_particular", a._recorte6("ORLA", self.d, "scout", self.ctx, True)
        )

    def observacao(self, indicador="fechamento_5m", nivel=99, minutos=20):
        regra = dict(
            simbolo="ORLA",
            indicador=indicador,
            nivel=nivel,
            sentido="acima",
            ate_utc=m.iso(c.T + timedelta(minutes=minutos)),
        )
        d = dict(simbolo="ORLA", leitura="alta")
        r = dict(simbolo="", vigiar=[regra], diagnosticos=[d])
        i.anexar_vigias(r, self.dados)
        reg = dict(
            mercado=self.dados,
            versao=self.ctx["versao"],
            inteligencia7=i.preparar(self.dados, self.ctx),
            diagnosticos={"tecnico": {"ORLA": d}},
        )
        return i.revisar(reg, c.T)["observacoes"][0]

    def rever(self, x, minutos=6, **mudancas):
        t = c.T + timedelta(minutes=minutos)
        ctx = c.contexto(t)
        ctx["observacoes7"] = [x]
        dados = {"ORLA": dict(c.mercado(t)["ORLA"], **mudancas)}
        return i.preparar(dados, ctx)["observacoes"][0]

    def test_requer_fechamento_posterior(self):
        x = self.observacao()
        self.assertEqual(x["estado"], i.AGUARDA)
        self.assertEqual(self.rever(x, 1)["estado"], i.AGUARDA)
        self.assertEqual(self.rever(x)["estado"], i.ATINGIU)
        self.assertEqual(self.rever(x, 6, fonte="Outra bolsa")["estado"], i.INVALIDA)
        self.assertEqual(self.rever(x, 20)["estado"], i.EXPIRADA)
        self.assertEqual(self.rever(x, 6, instante=m.iso(c.T))["estado"], i.AGUARDA)

    def test_preco_indicador_e_prazo(self):
        self.assertEqual(self.rever(self.observacao("preco", 100), 1)["estado"], i.AGUARDA)
        self.assertEqual(self.rever(self.observacao("preco", 99), 1)["estado"], i.ATINGIU)
        self.assertEqual(self.rever(self.observacao("volume_relativo", 1.5))["estado"], i.ATINGIU)
        self.assertEqual(self.observacao(minutos=1)["estado"], i.INVALIDA)
        self.assertEqual(self.observacao(minutos=-1)["estado"], i.EXPIRADA)
        self.assertEqual(self.observacao(minutos=120)["validade"], self.ativo()["validade"])

    def test_rejeita_duplicadas_e_regra_para_a_proposta(self):
        regra = dict(
            simbolo="ORLA", indicador="preco", nivel=99, sentido="acima", ate_utc=m.iso(c.T)
        )
        for simbolo, regras in [
            ("", [regra, regra]),
            ("ORLA", [regra]),
            ("", [dict(regra, nivel=None)]),
        ]:
            d = dict(simbolo="ORLA")
            i.anexar_vigias(dict(simbolo=simbolo, vigiar=regras, diagnosticos=[d]), self.dados)
            self.assertNotIn("vigia7", d)

    def test_regra_fora_da_selecao_nao_vira_candidata(self):
        t = c.T + timedelta(minutes=6)
        ctx = c.contexto(t)
        x = self.observacao()
        ctx["observacoes7"] = [x, dict(x, versao="antiga")]
        info = i.preparar({}, ctx, c.mercado(t))
        self.assertEqual(info["ativos"], {})
        self.assertEqual([o["estado"] for o in info["observacoes"]], [i.ATINGIU])

    def test_concordancia_sem_voto(self):
        leituras = ["alta", "alta", "baixa", "lateral", "lateral", "incerto"]
        reg = dict(
            mercado=self.dados,
            inteligencia7=i.preparar(self.dados, self.ctx),
            diagnosticos={p: {"ORLA": dict(leitura=v)} for p, v in zip(m.PAPEIS, leituras)},
        )
        r = i.revisar(reg, c.T)
        self.assertEqual((r["pares"], r["direcionais"], r["coincidentes"]), (15, 3, 1))
        self.assertEqual(r["concordancia_pct"], 33.33)
        self.assertNotIn("propostas", reg)
        self.assertEqual(i.revisar(reg, c.T)["pares"], 15)

    def test_integracao_mock(self):
        reg = c.simular()
        info = reg["inteligencia7"]
        self.assertEqual(reg["versao"], "7.exemplo")
        self.assertEqual(info["pares"], 90)
        self.assertEqual(len(info["mandatos"]), 10)
        self.assertEqual(len(reg["propostas"]), 6)
        self.assertTrue(all(len(x["votos"]) == 5 for x in reg["propostas"]))
        json.dumps(info, allow_nan=False)
