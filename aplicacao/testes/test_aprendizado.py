"""Carteira fantasma, memória e laboratório em dados locais sintéticos."""

import json
import sys
import unittest
from copy import deepcopy
from datetime import UTC
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aprendizado as a
from quantitativo import horario

T = 1_784_717_400


def tese(t=T, autor="scout", sim=5, **campos):
    avaliadores = [k for k in a.AGENTES if k != autor]
    votos = [
        dict(agente=k, decisao="aprovar" if i < sim else "vetar", motivo="Teste de divergência")
        for i, k in enumerate(avaliadores)
    ]
    return dict(
        dict(
            id=autor,
            autor=autor,
            simbolo="TESTE",
            padrao="rompimento",
            regime="lateral",
            tipo_entrada="imediata",
            lado="compra",
            entrada=100,
            stop=99,
            alvo=103,
            custo_bps=20,
            validade=horario(t + 300),
            aprovada=sim == 5,
            vetos=[],
            votos=votos,
        ),
        **campos,
    )


def rodada(t=T, propostas=None, lab=None):
    return dict(
        id=str(t),
        fim=horario(t),
        modo="simulacao",
        versao="A1",
        propostas=propostas if propostas is not None else [tese(t)],
        mercado=dict(TESTE=dict(simbolo="TESTE", classe="acao_br", valido=True)),
        lab=lab if lab is not None else dict(versao="B1", aprovadas=[]),
    )


def velas(t=T):
    primeiro = (t + 59) // 60 * 60
    return [[primeiro + 60 * i, 100.1, 103.2 if i == 1 else 100.3, 100.05, 100.2, 10] for i in range(5)]


class CarteiraFantasma(unittest.TestCase):
    def test_nao_consultar_antes_da_expiracao_e_nao_vazar_resultado_persistido(self):
        hist = [rodada()]
        ler = Mock(return_value=velas())
        antes = a.revisar(hist, ler, T + 299)
        ler.assert_not_called()
        self.assertEqual(antes["estados"], {"pendente": 1})
        self.assertEqual(a.revisar(hist, ler, T + 300)["estados"], {"alvo": 1})
        self.assertEqual(a.revisar(hist, ler, T + 1), antes)
        self.assertEqual(a.revisar(hist, ler, T - 1)["total"], 0)
        ler.assert_called_once()

    def test_ordem_imediata_e_horario_da_consulta(self):
        r = rodada(T + 14)
        ler = Mock(return_value=velas(T + 14))
        a.revisar([r], ler, T + 400)
        simbolo, inicio, fim = ler.call_args.args
        self.assertEqual(simbolo, "TESTE")
        self.assertEqual(inicio.tzinfo, UTC)
        self.assertEqual((inicio.timestamp(), fim.timestamp()), (T + 60, T + 300))
        e = r["estudos"][0]
        self.assertEqual(e["preco_entrada"], 100.1)
        self.assertEqual(e["preco_saida"], 103)
        self.assertEqual((e["estado"], e["minutos"]), ("alvo", 2))
        self.assertLess(e["r"], 2.3333)

    def test_cache_idempotente_e_rejeita_outro_plano(self):
        r = rodada()
        ler = Mock(return_value=velas())
        primeiro = a.revisar([r], ler, T + 500)
        copia = json.loads(json.dumps(r, allow_nan=False))
        self.assertEqual(a.revisar([copia], ler, T + 600), primeiro)
        ler.assert_called_once()
        copia["propostas"][0]["alvo"] = 104
        a.revisar([copia], ler, T + 600)
        self.assertEqual(copia["estudos"][0]["estado"], "prazo")
        self.assertEqual(ler.call_count, 2)

    def test_rejeitadas_e_aprovadas_compartilham_dados_sem_se_misturar(self):
        ps = [tese(autor=k, sim=i) for i, k in enumerate(a.AGENTES)]
        r = rodada(propostas=ps)
        original = deepcopy(ps)
        ler = Mock(return_value=velas())
        prof = a.revisar([r], ler, T + 500)
        self.assertEqual([g["total"] for g in prof["grupos"]], [1, 1, 1, 3])
        self.assertEqual(len(r["estudos"]), 6)
        self.assertEqual(sum(e["principal"] for e in r["estudos"]), 1)
        self.assertEqual(prof["conclusivos"], 6)
        self.assertEqual(r["propostas"], original)
        ler.assert_called_once()

    def test_condicional_sem_toque_e_sem_lucro_ficticio(self):
        r = rodada(propostas=[tese(tipo_entrada="condicional")])
        prof = a.revisar([r], lambda *_: velas(), T + 600)
        e = r["estudos"][0]
        self.assertEqual(e["estado"], "sem_entrada")
        self.assertIsNone(e["r"])
        self.assertIsNone(prof["grupos"][0]["expectativa_r"])
        self.assertEqual(prof["cobertura_pct"], 100)

    def test_condicional_entrada_e_saida_mesma_vela(self):
        r = rodada(propostas=[tese(tipo_entrada="condicional")])
        serie = velas()
        serie[1][3] = 99.5
        prof = a.revisar([r], lambda *_: serie, T + 600)
        self.assertEqual(prof["estados"], {"ambiguo": 1})
        self.assertEqual(prof["laboratorio"][0]["sem_cobertura"], 1)
        self.assertIsNone(prof["laboratorio"][0]["delta_r"])

    def test_buraco_antes_do_alvo_ou_erro_na_fonte(self):
        r = rodada()
        for ler in (lambda *_: velas()[1:], Mock(side_effect=OSError("sem rede"))):
            self.assertEqual(a.revisar([r], ler, T + 600)["estados"], {"lacuna": 1})
        self.assertEqual(a.revisar([r], lambda *_: velas(), T + 600)["estados"], {"alvo": 1})

    def test_coleta_manual_e_linhas_futuras_excluidas(self):
        r = rodada()
        co = dict(
            id="coleta",
            fim=horario(T + 600),
            modo="coleta",
            mercado=dict(TESTE=dict(historico_1m=velas(), instante=horario(T + 400))),
        )
        ler = Mock(return_value=[])
        self.assertEqual(a.revisar([r, co], ler, T + 450)["conclusivos"], 0)
        self.assertEqual(a.revisar([co, r, r], ler, T + 700)["conclusivos"], 1)
        ler.assert_called_once()

    def test_sem_contaminar_historico_com_demonstracao(self):
        r = rodada()
        r["modo"] = "demonstracao"
        self.assertEqual(a.revisar([r], agora=T + 500)["total"], 0)
        self.assertNotIn("estudos", r)

    def test_grupos_e_versoes_separados(self):
        r1, r2, r3 = rodada(), rodada(T + 900), rodada(T + 1800)
        r2["lab"]["aprovadas"] = ["scout"]
        r3["lab"]["versao"] = "B2"

        def ler(s, i, f):
            return velas(int(i.timestamp()))

        prof = a.revisar([r3, r2, r1], ler, T + 2400)
        um, dois = prof["laboratorio"]
        self.assertEqual(um["rodadas"], 2)
        self.assertEqual(um["pares"], 2)
        self.assertEqual(um["divergencias"], 1)
        self.assertEqual(um["experimental_r"], dois["principal_r"])
        self.assertAlmostEqual(um["delta_r"], -dois["principal_r"], places=4)
        self.assertEqual(dois["rodadas"], 1)

    def test_memoria_em_tres_camadas_sem_premiar_veto(self):
        # Mesmo intervalo de quatro horas em Brasília para todas as teses.
        hist = [rodada(T + 3600 + dia * 86400 + j * 420) for dia in range(5) for j in range(6)]

        def perder(s, i, f):
            linhas = velas(int(i.timestamp()))
            linhas[0][3] = 98
            return linhas

        corte = T + 3600 + 4 * 86400 + 3000
        m = a.revisar(hist[:-1], perder, corte)["memorias"]
        self.assertEqual(m["scout"]["longo"], [])
        m = a.revisar(hist, perder, corte)["memorias"]
        self.assertTrue(m["scout"]["curto"])
        self.assertTrue(m["scout"]["longo"])
        self.assertTrue(m["scout"]["erros"])
        self.assertEqual(m["scout"]["propostas"], 30)
        self.assertEqual(m["scout"]["votos"], 0)
        self.assertEqual(m["risco"]["votos"], 30)
        self.assertNotEqual(m["risco"]["recomendacao"], m["scout"]["recomendacao"])

    def test_separa_dados_da_decisao_de_merito(self):
        r = rodada(propostas=[tese(sim=4), tese(autor="risco", sim=4, vetos=["Sem evidência válida."])])
        m = a.revisar([r], lambda *_: velas(), T + 500)
        self.assertEqual(m["grupos"][1]["categorias"], {"Mérito": 1, "Dados": 1})
        self.assertEqual(m["memorias"]["scout"]["longo"], [])

    def test_janela_expirada_e_malformada(self):
        for troca in [dict(validade=horario(T)), dict(validade=None), dict(stop=500)]:
            r = rodada(propostas=[tese(**troca)])
            self.assertEqual(a.revisar([r], agora=T + 500)["estados"], {"invalido": 1})
