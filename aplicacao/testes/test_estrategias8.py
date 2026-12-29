"""Casos sintéticos da demonstração. Nunca consultam o terminal, IA ou internet."""

from copy import deepcopy
import json
import unittest

from test_agentes_demo import cenario, respostas, T
from demonstracao import agentes_demo as mesa
from motor import PAPEIS


class MandatosV8(unittest.TestCase):
    def setUp(self):
        self.amostra, self.ctx = cenario()

    def avaliar(self, **kwargs):
        return mesa.analisar(self.amostra, self.ctx, T, **kwargs)

    def test_autoria_e_rastreabilidade(self):
        r = self.avaliar()
        self.assertEqual(r["funil"]["votacao"], 6)
        self.assertEqual(len(r["hipoteses"]), 12)
        self.assertEqual({p["autor"] for p in r["propostas"]}, set(PAPEIS))
        self.assertGreaterEqual(len({p["estrategia"] for p in r["propostas"]}), 4)
        for p in r["propostas"]:
            self.assertTrue(
                all(p[k] for k in ("gatilho", "invalida", "rival", "estrategia", "evidencias"))
            )
            self.assertGreaterEqual(len(p["viabilidade"]["cenarios"]), 3)
            self.assertEqual(p["viabilidade"]["rr"], p["rr"])
            self.assertGreaterEqual(p["viabilidade"]["folga_bps"], 0)
            self.assertIn("risco_conjunto", p)
        json.dumps(r, allow_nan=False)

    def test_busca_neutra_nao_cria_catalisador(self):
        for item in self.ctx["noticias"].values():
            item.update(
                categoria="sem_evento", evento_s=None, motivo="Busca concluída sem fato novo."
            )
        r = self.avaliar()
        self.assertNotIn("noticias", {p["autor"] for p in r["propostas"]})
        self.assertEqual(r["aprovadas"], 1)
        for item in self.ctx["noticias"].values():
            item["categoria"] = "indisponivel"
        self.assertEqual(self.avaliar()["aprovadas"], 0)

    def test_contexto_indireto_nao_fabrica_tese_de_noticias(self):
        for item in self.ctx["noticias"].values():
            item["categoria"] = "contexto"
        self.assertNotIn("noticias", {p["autor"] for p in self.avaliar()["propostas"]})

    def test_revalidacao_conserva_niveis_e_recalcula(self):
        previa = self.avaliar()["propostas"]
        copia = deepcopy(previa)
        self.ctx["ia"] = respostas(previa)
        for d in self.amostra["instrumentos"]:
            d.update(tick_utc_s=T, bid=d["bid"] + 0.002, ask=d["ask"] + 0.002)
        r = self.avaliar(planos=previa)
        self.assertEqual(previa, copia)
        self.assertEqual(r["aprovadas"], 1)
        novo = r["propostas"][0]
        for k in ("autor", "simbolo", "lado", "estrategia", "stop", "alvo", "validade_s"):
            self.assertEqual(novo[k], previa[0][k], k)
        self.assertLess(novo["rr"], previa[0]["rr"])
        for p in previa:
            p["validade_s"] = T
        self.assertEqual(self.avaliar(planos=previa)["aprovadas"], 0)
        self.assertFalse(self.avaliar(planos=[])["propostas"])

    def test_sem_cotacao_valida_nao_ha_pesquisa_executavel(self):
        for d in self.amostra["instrumentos"]:
            d["tick_utc_s"] = T - 20
        r = self.avaliar()
        self.assertEqual(r["pesquisa"], [])
        self.assertEqual(r["propostas"], [])
        self.assertTrue(all(x.get("entrada") is None for x in r["hipoteses"]))

    def test_professor_aprende_sem_veto_permanente(self):
        p = self.avaliar()["propostas"][0]
        self.ctx["carteira"]["agentes"][0].update(fechadas=55, r_medio=-0.8)
        grupo = dict(
            autor=p["autor"],
            estrategia=p["estrategia"],
            modo="local",
            fechadas=40,
            inconclusivas=1,
            r_medio=-0.4,
            dias=9,
        )
        self.ctx["carteira"]["pesquisa"] = {"grupos": [grupo]}
        novo = self.avaliar()["propostas"][0]
        self.assertTrue(novo["aprovada"])
        self.assertLess(novo["exposicao_pct"], p["exposicao_pct"])
        grupo["modo"] = "ia"
        self.assertEqual(self.avaliar()["propostas"][0]["aprendizado"]["fator"], 1)

    def test_fator_cambial_compartilhado(self):
        self.ctx["carteira"]["posicoes"] = [dict(simbolo="USDCHF", lado="compra", risco_pct=0.25)]
        self.assertEqual(self.avaliar()["aprovadas"], 0)

    def test_atividade_do_horario_e_incerteza_social(self):
        for d in self.amostra["instrumentos"]:
            d["atividade_horaria"] = dict(
                amostras=8, mediana_ticks=100, atual_ticks=160, relativo=1.6
            )
        self.ctx["social"] = {
            s: dict(
                ok=True,
                instante_s=T - 60,
                mencoes=8,
                autores=6,
                fontes=2,
                saldo=-0.92,
                motivo="Mensagens divergentes.",
            )
            for s in self.ctx["noticias"]
        }
        r = self.avaliar()
        self.assertIn("horário", r["ativos"][0]["atividade_base"])
        self.assertEqual(r["aprovadas"], 0)
        for item in self.ctx["social"].values():
            item["instante_s"] = T + 10
        self.assertEqual(self.avaliar()["aprovadas"], 1)

    def test_cenarios_de_custo_nao_liberam_ordem(self):
        for d in self.amostra["instrumentos"]:
            d["classe"] = "acao_br"
            d["m5_utc"][-14][2] = d["bid"] + 0.65
            d["ask"] = d["bid"] + 0.09
        r = self.avaliar()
        self.assertFalse(r["aprovadas"])
        self.assertTrue(r["pesquisa"])
        for p in r["pesquisa"]:
            self.assertFalse(p["aprovada"])
            self.assertLess(p["viabilidade"]["folga_bps"], 0)
            self.assertGreaterEqual(p["custo_bps"] + p["spread_bps"], 12)

    def test_reteste_pede_duas_velas(self):
        for d in self.amostra["instrumentos"]:
            d["m5_utc"][-2][2:5] = [100.33, 99.95, 100.30]
        r = self.avaliar()
        p = next(h for h in r["hipoteses"] if h["autor"] == "tecnico")
        self.assertEqual(p["estrategia"], "Reteste")
        self.assertGreater(p["rr"], 2)

    def test_reversao_nao_exige_mesma_direcao_em_quinze_minutos(self):
        for d in self.amostra["instrumentos"]:
            v = d["m5_utc"]
            v[-4][2:5] = [100.80, 99.90, 100.65]
            v[-2][2:5] = [100.2, 99.30, 100.10]
            v[-6][2:5] = [100.50, 99.82, 100.25]
        r = self.avaliar()
        self.assertLess(r["ativos"][0]["impulso_atr"], 0)
        p = next(h for h in r["hipoteses"] if h["autor"] == "tecnico")
        self.assertEqual((p["estrategia"], p["lado"]), ("Falso rompimento", "compra"))
        self.assertNotEqual(p["etapa"], "observacao")
        self.assertFalse(r["aprovadas"])

    def test_experimento_sem_tese_fica_isolado(self):
        for d in self.amostra["instrumentos"]:
            v = d["m5_utc"]
            v[-3][2] = 101.15
            v[-6][2:5] = [100.26, 99.82, 100.25]
        r = self.avaliar()
        self.assertFalse(r["propostas"])
        self.assertTrue(r["pesquisa"])
        self.assertFalse(r["votos"])
        for p in r["pesquisa"]:
            self.assertEqual(p["origem"], "experimental")
            self.assertFalse(p["aprovada"])
            self.assertEqual(p["exposicao_pct"], 0)
            self.assertTrue(p["evidencias"])
            self.assertGreaterEqual(p["rr"], 1)

    def test_pesquisa_nao_conta_exposicao_duplicada(self):
        r = self.avaliar()
        self.assertEqual(sum(bool(p.get("duplicada_exposicao")) for p in r["propostas"]), 5)
        self.assertFalse(r["pesquisa"])

    def test_auxiliares_respeitam_duas_escalas_sem_antecipar_vela(self):
        for d in self.amostra["instrumentos"]:
            for nome, passo in (("m15_utc", 900), ("h1_utc", 3600)):
                corte = T // passo * passo
                d[nome] = [
                    [corte - j * passo, 100 + j, 101 + j, 99 + j, 99.5 + j, 10]
                    for j in range(6, 0, -1)
                ]
        r = self.avaliar()
        self.assertEqual(r["ativos"][0]["contexto_temporal"], dict(m15="Baixa", h1="Baixa"))
        self.assertFalse(r["aprovadas"])
        for d in self.amostra["instrumentos"]:
            d["h1_utc"][-1][0] += 3600
        self.assertEqual(self.avaliar()["ativos"][0]["contexto_temporal"]["h1"], "Sem dados")

    def test_reddit_diversificado_e_contextual(self):
        self.ctx["social"] = {
            s: dict(ok=True, instante_s=T - 90, mencoes=30, autores=15, fontes=1, saldo=-0.9)
            for s in self.ctx["noticias"]
        }
        r = self.avaliar()
        self.assertIn("Apenas contexto", r["ativos"][0]["social_resumo"])
        self.assertEqual(r["aprovadas"], 1)
        for social in self.ctx["social"].values():
            social["autores"] = 5
        self.assertNotIn("social_fato", self.avaliar()["ativos"][0])

    def test_limites_de_uma_hipotese_nao_autorizam_outra(self):
        p = self.avaliar()["propostas"]
        for plano in p:
            plano["estrategia"] = "Regra diferente"
        self.assertFalse(self.avaliar(planos=p)["propostas"])

    def test_voto_tecnico_exige_sustentacao(self):
        for d in self.amostra["instrumentos"]:
            d["m5_utc"][-2][2] = 100.42
            d.update(bid=100.41, ask=100.415)
        r = self.avaliar()
        self.assertFalse(r["aprovadas"])

    def test_funcionamento_dos_custos_configurados(self):
        from unittest.mock import patch
        from motor import parametros

        cfg = parametros()
        cfg["custos6"]["simbolos"] = {
            s: dict(entrada_bps=7, saida_bps=7, deslizamento_bps=1) for s in self.ctx["noticias"]
        }
        with patch("motor.parametros", return_value=cfg):
            r = self.avaliar()
        self.assertTrue(r["propostas"])
        self.assertFalse(r["aprovadas"])
        self.assertTrue(all(p["custo_bps"] >= 15 for p in r["propostas"]))

    def test_teto_otimista_distingue_custo_de_confirmacao(self):
        for d in self.amostra["instrumentos"]:
            d["ask"] = d["bid"] + 0.6
        r = self.avaliar()
        self.assertFalse(r["propostas"])
        for x in r["ativos"]:
            teto = x["potencial"]
            self.assertFalse(teto["viavel"])
            self.assertAlmostEqual(teto["folga_bps"], teto["alcance_bps"] - teto["necessario_bps"])
            self.assertNotIn("stop", x)

    def test_motivos_publicos_da_ponte(self):
        mensagem = "Histórico com lacuna entre velas."
        self.amostra["instrumentos"][0].update(apto=False, motivo=mensagem)
        self.amostra["instrumentos"][1].update(apto=False, motivo="CAMPO_PRIVADO")
        r = self.avaliar()
        self.assertEqual(r["ativos"][0]["motivo"], mensagem)
        self.assertNotIn("CAMPO_PRIVADO", json.dumps(r))
