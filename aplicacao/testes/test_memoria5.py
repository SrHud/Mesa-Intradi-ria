"""Contratos de memória do Professor V5 em rodadas locais, sem acesso externo."""

import json
import sys
import unittest
from copy import deepcopy
from math import ceil
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aprendizado as a
import treinamento as tr
from test_treinamento3 import bloco, CFG
from quantitativo import horario
from test_aprendizado import T, rodada, tese, velas


def passar(t=T, leitura="alta", motivo="Sem espaço para custos. EXEMPLO_PRIVADO."):
    r = rodada(t, [dict(autor="scout", simbolo="", tese=motivo)])
    r["diagnosticos"] = {
        "scout": {"TESTE": dict(leitura=leitura, fundamento="Informação interna não compartilhada")}
    }
    return r


def observar(t=T):
    fim = ceil(t / 300) * 300 + 1800
    return dict(
        modo="coleta",
        id="posterior",
        fim=horario(fim),
        mercado=dict(
            TESTE=dict(
                instante=horario(fim),
                fim_5m=horario(fim),
                serie_5m=[[100, 110, 98, 106, 200] for _ in range(6)],
            )
        ),
    )


def buscar(s, i, f):
    return velas(int(i.timestamp()))


def evoluir(hist, corte=T + 3600, busca=None):
    return a.revisar(hist, busca, corte)["evolucao5"]


class TreinoProfessor(unittest.TestCase):
    def controle(self, dias):
        return {
            "TESTE": dict(
                classe="acao_us",
                historico_5m=[
                    b
                    for dia in range(dias)
                    for i in range(6)
                    for b in bloco(T + 86400 * dia + 3600 * i)
                ],
            )
        }

    def test_controles_usam_apenas_dias_posteriores_e_previsoes_validas(self):
        mercado = self.controle(7)
        antes = tr.executar(mercado, T + 86400 * 5, CFG)["temporal5"]
        self.assertEqual((antes["dias"], antes["dias_teste"], antes["janelas"]), (5, 0, 0))
        self.assertIsNone(antes["controles"][0]["media_r"])
        depois = tr.executar(mercado, T + 86400 * 7, CFG)["temporal5"]
        self.assertEqual((depois["dias_teste"], depois["janelas"]), (2, 12))
        for c in depois["controles"]:
            self.assertEqual(c["n"], 12)
            self.assertLess(c["estresse_r"], c["media_r"])

    def test_controles_nao_se_emprestam_dados_entre_ativos(self):
        mercado = self.controle(6)
        mercado["NOVO"] = self.controle(3)["TESTE"]
        t = tr.executar(mercado, T + 86400 * 7, CFG)["temporal5"]
        self.assertEqual(t["janelas"], 6)
        self.assertEqual(t["dias_teste"], 1)


class Professor(unittest.TestCase):
    def test_memorias_dez_perfis_motivos_privados(self):
        r = passar()
        prof = a.revisar([r], agora=T + 10)
        v = prof["evolucao5"]
        self.assertEqual(
            (v["simulacoes"], v["sem_tese"], v["abstencoes"], v["leituras"]), (1, 1, 1, 1)
        )
        self.assertEqual(v["abstencoes_por_motivo"], {"Custo ou espaço": 1})
        self.assertEqual(len(v["agentes"]), 10)
        self.assertEqual({x["id"] for x in v["agentes"]}, set(prof["memorias"]))
        self.assertEqual(prof["memorias"]["scout"]["observacao5"]["abstencoes"], 1)
        self.assertEqual(prof["memorias"]["macro"]["observacao5"]["abstencoes"], 0)
        self.assertNotIn("EXEMPLO_PRIVADO", json.dumps(prof, allow_nan=False))
        self.assertIsNone(v["versoes"][0]["media_r"])
        self.assertEqual(v["agentes"][0]["indicador"], "1 abstenção · 0 propostas")

    def test_sessao_ausente_ou_triagem_vazia_nao_conta_como_abstencao(self):
        r = passar(motivo="Autor indisponível.")
        r["diagnosticos"] = {}
        r2 = passar(T + 600)
        r2.pop("diagnosticos")
        v = evoluir([r, r2])
        self.assertEqual((v["falhas"], v["abstencoes"]), (1, 0))
        self.assertEqual(v["sem_tese"], 2)

    def test_excluir_futuro_duplicatas_e_exemplo(self):
        r = passar()
        h = [r, deepcopy(r), dict(passar(T + 10), modo="demonstracao"), passar(T + 200)]
        self.assertEqual(evoluir(h, T + 90)["simulacoes"], 1)

    def test_abstencao_direcional_sem_ganho_ou_operacao(self):
        h = [passar(), observar()]
        v = evoluir(h)
        x = v["agentes"][0]["apos_abstencao"]
        self.assertEqual((x["direcionais"], x["observadas"], x["mesmo_sentido"]), (1, 1, 1))
        self.assertEqual(v["teses"], 0)
        self.assertEqual(v["quatro"]["conclusivos"], 0)
        self.assertIsNone(v["versoes"][0]["media_r"])
        h[0] = passar(leitura="baixa")
        self.assertEqual(evoluir(h)["agentes"][0]["apos_abstencao"]["mesmo_sentido"], 0)

    def test_sem_sobreposicao_ou_lacunas_preenchidas(self):
        h = [passar(), passar(T + 300), observar()]
        self.assertEqual(evoluir(h)["agentes"][0]["apos_abstencao"]["observadas"], 1)
        self.assertEqual(evoluir(h, T + 60)["agentes"][0]["apos_abstencao"]["pendentes"], 1)
        h[-1]["mercado"]["TESTE"]["serie_5m"][2] = []
        x = evoluir(h)["agentes"][0]["apos_abstencao"]
        self.assertEqual((x["observadas"], x["lacunas"]), (0, 1))

    def test_nao_misturar_prazos_nem_mercados(self):
        r = passar()
        r["mercado"]["TESTE"]["fim_sessao"] = horario(T + 540)
        self.assertEqual(evoluir([r, observar()])["agentes"][0]["apos_abstencao"]["direcionais"], 0)
        r = rodada()
        r["mercado"]["TESTE"]["fonte"] = "F1"
        co = observar()
        d = co["mercado"]["TESTE"]
        d.update(fonte="F2", historico_1m=velas())
        self.assertEqual(a.revisar([r, co], agora=T + 3600)["conclusivos"], 0)
        d["fonte"] = "F1"
        self.assertEqual(a.revisar([r, co], agora=T + 3600)["conclusivos"], 1)

    def test_veto_decisivo_persistencia_sem_alterar_decisao(self):
        r = rodada(propostas=[tese(sim=4)])
        r["propostas"][0]["votos"][-1]["categoria"] = "merito"
        p = deepcopy(r["propostas"])
        v = evoluir([r], busca=buscar)
        self.assertEqual((v["quatro"]["total"], v["quatro"]["positivos"]), (1, 1))
        self.assertGreater(v["quatro"]["media_r"], 0)
        self.assertEqual(v["quatro"]["ultimos"][0]["agente"], "risco")
        self.assertEqual(v["versoes"][0]["aprovadas"], 0)
        self.assertEqual(r["propostas"], p)
        self.assertEqual(evoluir([r], T + 7200)["quatro"], v["quatro"])
        self.assertEqual(evoluir([r], T + 400)["quatro"]["inconclusivos"], 1)

    def test_dados_falhas_e_risco_fora_do_merito(self):
        for cat in ("operacional", "dados", "risco"):
            r = rodada(propostas=[tese(sim=4)])
            r["propostas"][0]["votos"][-1]["categoria"] = cat
            q = evoluir([r], busca=buscar)["quatro"]
            self.assertEqual((q["total"], q["outros_bloqueios"], q["so_merito"]), (1, 1, 0))
        for item in (
            {"objecao": "pendente"},
            {"vetos": ["Preço fora do limite."]},
            {"auditoria": {"ok": False}},
            {"contestacao": {"resolvida": False}},
        ):
            r = rodada(propostas=[tese(sim=4, **item)])
            self.assertEqual(evoluir([r], busca=buscar)["quatro"]["so_merito"], 0)

    def test_regra_obrigatoria_nas_versoes_novas(self):
        for versao in ("4.teste", "5.teste"):
            r = rodada()
            r["versao"] = versao
            ler = Mock(return_value=velas())
            self.assertEqual(a.revisar([r], ler, T + 900)["estados"], {"invalido": 1})
            ler.assert_not_called()

    def test_perfis_auxiliares_realmente_medem_resultados(self):
        p = tese(
            auditoria={"ok": True},
            contestacao={"pergunta": "Pressão ou correção?", "resolvida": True},
            quantitativo={"suficiente": False},
        )
        r = rodada(propostas=[p])
        agentes = {x["id"]: x for x in evoluir([r], busca=buscar)["agentes"]}
        for k in ("advogado", "auditor", "professor"):
            self.assertTrue(agentes[k]["indicador"].startswith("1/1"))
            self.assertEqual(agentes[k]["votos"], 0)
        self.assertTrue(agentes["quantitativo"]["indicador"].startswith("0/1"))

    def test_cinco_dias_de_referencia_e_periodo_posterior(self):
        h = [rodada(T + 86400 * d) for d in range(6)]
        corte = T + 6 * 86400
        before = evoluir(h[:-1], corte, busca=buscar)["validacao"][0]
        self.assertEqual((before["desenvolvimento"], before["validacao"]), (5, 0))
        self.assertIsNone(before["delta_r"])
        x = evoluir(h, corte, busca=buscar)["validacao"][0]
        self.assertEqual((x["desenvolvimento"], x["validacao"], x["divergencias"]), (5, 1, 1))
        self.assertLess(x["delta_r"], 0)
        self.assertFalse(x["suficiente"])
        self.assertEqual(evoluir(h, T + 5 * 86400 - 1, busca=buscar)["validacao"][0], before)

    def test_janelas_divergentes_sobrepostas_nao_duplicam_retorno(self):
        h = [rodada(T + 86400 * d) for d in range(6)]
        h.append(rodada(T + 5 * 86400 + 60))
        x = evoluir(h, T + 6 * 86400, busca=buscar)["validacao"][0]
        self.assertEqual((x["divergencias"], x["sobrepostas"]), (1, 1))

    def test_amostra_minima_e_versoes_separadas(self):
        h = [rodada(T + 86400 * d + 600 * i) for d in range(10) for i in range(6)]
        corte = T + 10 * 86400
        x = evoluir(h, corte, busca=buscar)["validacao"][0]
        self.assertEqual((x["validacao"], x["divergencias"]), (5, 30))
        self.assertTrue(x["suficiente"])
        self.assertGreater(x["delta_estresse_r"], x["delta_r"])
        self.assertEqual(x["sem_um_dia_r"], [x["media_diaria_r"]] * 2)
        h[-1]["lab"]["versao"] = "B2"
        x = evoluir(h, corte, busca=buscar)["validacao"]
        self.assertEqual(len(x), 2)
        self.assertFalse(any(j["suficiente"] for j in x))
