"""Matriz de votação da mesa em rodadas completas com respostas sintéticas locais."""

from collections import Counter
from datetime import timedelta
from itertools import permutations
from unittest import TestCase
from unittest.mock import patch

import analistas as a
import aprendizado
import cenarios as c
import motor as m


def votos(rodada):
    return [(p, v) for p in rodada["propostas"] for v in p["votos"]]


def abster(resposta, esquema):
    if esquema == a.IDEIA:
        resposta.update(
            m.passar("Sem espaço para custos e alvo."),
            tipo_entrada="",
            padrao="",
            teste_contrario="",
            regra=dict(modo="", periodo="", prazo_min=None, volume_min=None),
        )
    return resposta


class Matriz(TestCase):
    def test_quinto_parecer_contrario_deixa_a_mesa_sem_aprovadas(self):
        # BRISA é a única tese unânime do cenário de referência.
        with patch.dict(c.OBJ, {(1, 5): "A perda sob estresse excederia a margem prevista."}):
            r = c.simular()
        self.assertEqual(r["avisos"], [])
        self.assertEqual(len({p["simbolo"] for p in r["propostas"] if p["simbolo"]}), 6)
        pares = votos(r)
        self.assertEqual(
            Counter((p["autor"], v["agente"]) for p, v in pares), Counter(permutations(m.PAPEIS, 2))
        )
        self.assertEqual(Counter(v["decisao"] for _, v in pares), {"aprovar": 21, "vetar": 9})
        for p, v in pares:
            self.assertEqual(v["id"], p["id"])
            self.assertEqual(v["diagnostico"]["simbolo"], p["simbolo"])
            self.assertTrue(v["fontes"])
            for f in v["fontes"]:
                self.assertTrue(f["origem"])
                self.assertEqual(f["simbolo"], p["simbolo"])
        brisa = next(p for p in r["propostas"] if p["simbolo"] == "BRISA")
        self.assertEqual(sum(v["decisao"] == "aprovar" for v in brisa["votos"]), 4)
        self.assertEqual(brisa["vetos"], ["risco · vetar"])
        self.assertEqual(r["relatorio"], [])

    def conferir_cedula_bloqueada(self, r):
        pares = votos(r)
        ausentes = [v["agente"] for _, v in pares if v["decisao"] == "ausente"]
        self.assertEqual(ausentes, ["macro"] * 5)
        self.assertEqual(sum(v["decisao"] in ("aprovar", "vetar") for _, v in pares), 25)
        self.assertTrue(all(p["autor"] != v["agente"] for p, v in pares))
        propria = next(p for p in r["propostas"] if p["autor"] == "macro")
        self.assertEqual(sum(v["decisao"] == "aprovar" for v in propria["votos"]), 5)
        self.assertIn("Rodada incompleta.", propria["vetos"])
        self.assertEqual(r["relatorio"], [])

    def test_tentativa_de_autovoto_invalida_cedula_inteira(self):
        fase = a.fase

        def trocar(cli, ctx, mercado, avisos, lista=None):
            respostas = fase(cli, ctx, mercado, avisos, lista)
            if lista is not None:
                propria = next(p for p in lista if p["autor"] == "macro")
                respostas["macro"]["votos"][0]["id"] = propria["id"]
            return respostas

        with patch.object(a, "fase", side_effect=trocar):
            r = c.simular()
        self.conferir_cedula_bloqueada(r)

    def test_falha_na_votacao_bloqueia_ate_tese_unanime(self):
        def interromper(resposta, esquema):
            # A cédula do Macro é a única sem a tese de BRISA.
            if esquema == a.CEDULA and all(
                v["fontes"][0]["simbolo"] != "BRISA" for v in resposta["votos"]
            ):
                raise RuntimeError("Interrupção simulada.")
            return resposta

        r = c.simular(transformar=interromper)
        self.assertTrue(any("Interrupção simulada" in aviso for aviso in r["avisos"]))
        self.conferir_cedula_bloqueada(r)

    def conferir_sem_teses(self, r, respondentes):
        self.assertEqual(r["sessoes"], 6)
        self.assertEqual(len(r["respostas_ia"]), respondentes)
        self.assertEqual(Counter(v["decisao"] for _, v in votos(r)), {"sem_proposta": 30})
        self.assertEqual(r["relatorio"], [])
        memoria = aprendizado.revisar([r], agora=c.T + timedelta(minutes=5))["evolucao5"]
        self.assertEqual(memoria["leituras"], 6 * respondentes)
        self.assertEqual(memoria["abstencoes"], respondentes)
        self.assertEqual(memoria["falhas"], 6 - respondentes)

    def test_seis_abstencoes_preservam_leituras_sem_abrir_votacao(self):
        r = c.simular(transformar=abster, laboratorio=True)
        self.assertEqual(r["avisos"], [])
        self.conferir_sem_teses(r, 6)

    def test_uma_sessao_invalida_nao_vira_sexta_abstencao(self):
        def interromper(resposta, esquema):
            if esquema == a.IDEIA and resposta["simbolo"] == "BRISA":
                raise RuntimeError("Interrupção simulada.")
            return abster(resposta, esquema)

        r = c.simular(transformar=interromper, laboratorio=True)
        self.assertTrue(any("Interrupção simulada" in aviso for aviso in r["avisos"]))
        self.assertNotIn("macro", r["respostas_ia"])
        self.conferir_sem_teses(r, 5)
