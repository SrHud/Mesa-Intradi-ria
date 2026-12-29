"""Regressão da revalidação de alcance no instante de encerramento, sem rede."""

from unittest import TestCase
from unittest.mock import patch

import analistas
import cenarios
import mesa


def simular(ultimo_estudo, *, alvo=104, depende=False, laboratorio=True, atr=None):
    original = cenarios.mercado

    def retrato(t):
        dados = original(t)
        if atr is not None:
            dados["BRISA"]["atr_14"] = atr[(t - cenarios.T).seconds]
        return dados

    def plano(r, esquema):
        if esquema == analistas.IDEIA and r["simbolo"] == "BRISA":
            r.update(alvo=alvo, depende_historico=depende)
        return r

    def estudo(p, d, hora, cfg):
        dados = dict(suficiente=True, taxa_alvo_pct=20, expectativa_r=0.2, resumo="Controle")
        if hora > cenarios.T and p["simbolo"] == "BRISA":
            dados.update(ultimo_estudo)
        return dados

    with (
        patch.object(cenarios, "mercado", side_effect=retrato),
        patch.object(mesa.quantitativo, "analisar", side_effect=estudo),
    ):
        r = cenarios.simular(laboratorio=laboratorio, transformar=plano)
    grupos = [r["propostas"]]
    if laboratorio:
        grupos.append(r["etapas"]["experimento"])
    return [next(p for p in lista if p["simbolo"] == "BRISA") for lista in grupos]


class Alcance(TestCase):
    def test_perda_de_amostra_veta_ambos_os_bracos_mesmo_sem_dependencia_declarada(self):
        for p in simular(dict(suficiente=False)):
            self.assertTrue(p["quantitativo"]["suficiente"])
            self.assertFalse(p["quantitativo_final"]["suficiente"])
            self.assertFalse(p["aprovada"])
            self.assertFalse(p["risco_final"]["ok"])

    def test_ninguem_atingiu_alvo_e_expectativa_e_positiva(self):
        for depende in (True, False):
            for p in simular(dict(taxa_alvo_pct=0), depende=depende):
                self.assertFalse(p["aprovada"])
                self.assertTrue(any("Alvo extremo" in x for x in p["vetos"]))
                self.assertEqual(p["quantitativo"]["taxa_alvo_pct"], 20)
                self.assertEqual(p["quantitativo_final"]["taxa_alvo_pct"], 0)

    def test_margem_minima_sem_arredondar_e_atr_menor_na_decisao(self):
        for p in simular(dict(taxa_alvo_pct=None), alvo=103, atr={0: 0.6, 60: 0.6, 100: 0.49999}):
            self.assertFalse(p["aprovada"])
            self.assertFalse(p["risco_final"]["ok"])

    def test_dependencia_do_alvo_original_persiste_mesmo_com_expansao_do_atr(self):
        for p in simular(dict(suficiente=False), alvo=103, atr={0: 0.49999, 60: 0.6, 100: 0.6}):
            self.assertFalse(p["aprovada"])

    def test_extremo_detectado_apenas_na_revisao(self):
        for p in simular(dict(taxa_alvo_pct=0), alvo=103, atr={0: 0.6, 60: 0.4, 100: 0.6}):
            self.assertFalse(p["aprovada"])
            self.assertIn("Alvo extremo", p["risco_final"]["motivo_alcance"])

    def test_igualdade_no_limite_sem_dependencia_nao_veta(self):
        for p in simular(dict(suficiente=False), alvo=103, atr={0: 0.5, 60: 0.5, 100: 0.5}):
            self.assertTrue(p["aprovada"], p["vetos"])

    def test_extremo_confirmado_preserva_aprovacao(self):
        for p in simular(dict(taxa_alvo_pct=3)):
            self.assertTrue(p["aprovada"], p["vetos"])
            self.assertTrue(p["risco_final"]["ok"])

    def test_plano_historico_com_expectativa_negativa_sem_laboratorio(self):
        (p,) = simular(dict(expectativa_r=-0.1), alvo=103, depende=True, laboratorio=False)
        self.assertFalse(p["aprovada"])
        self.assertIn("Evidência histórica insuficiente no horizonte restante.", p["vetos"])
