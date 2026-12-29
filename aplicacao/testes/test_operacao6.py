"""Testes locais de seleção, estudos condicionais e medições após a contestação."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
import unittest
from unittest.mock import patch

import motor as m
import operacao6 as o

BASE = datetime(2026, 12, 28, 15, 0, tzinfo=UTC)
CFG = dict(m.parametros(), candidatos=12, candidatos_max6=20, custos6={})


def hora(seg):
    return BASE + timedelta(seconds=seg)


def marca(seg):
    return m.iso(hora(seg))


def cotacao(seg=190, **extras):
    velas = [
        [int(BASE.timestamp()) + i * 60, 100, 100.10, 99.9, 100.05, 40] for i in range(seg // 60)
    ]
    d = dict(
        simbolo="AAPL",
        valido=True,
        classe="acao_us",
        fonte="Bolsa",
        moeda="USD",
        preco=100,
        bid=99.99,
        ask=100,
        atr_14=0.8,
        selecionado=True,
        agenda6=[],
        instante=marca(seg),
        fim_5m=marca(seg // 300 * 300),
        historico_1m=velas,
        parcial_5m=[100, 100.1, 99.9, 100],
        volume_relativo=1.2,
    )
    return {**d, **extras}


def tese(**extras):
    p = dict(
        id="X",
        autor="scout",
        simbolo="AAPL",
        versao="6.teste",
        vetos=[],
        tipo_entrada="condicional",
        lado="compra",
        entrada=100,
        stop=99,
        alvo=104,
        custo_bps=10,
        exposicao_pct=1,
        tese="Estudo com gatilho futuro",
        regra=dict(modo="toque", periodo="", volume_min=None, prazo_min=None),
        limites_execucao=CFG.copy(),
        validade=marca(1500),
    )
    return {**p, **extras}


def reter(p):
    reg = {}
    o.reter([p], reg, {"AAPL": cotacao(9)}, BASE, CFG, hora(10))
    return reg["esperas6"][0]


def verificar(x, d):
    return o._avaliar_espera(x, d, hora(190), CFG)["estado"]


class Estudo(unittest.TestCase):
    def test_separa_condicional_da_votacao_e_preserva_imediata(self):
        p = tese()
        x = reter(p)
        self.assertEqual(x["estado"], o.ABERTOS[1])
        self.assertEqual((x["criado_em"], x["validade"]), (marca(10), marca(1500)))
        self.assertEqual((p["simbolo"], p["estudo6"]), ("", x["id"]))
        self.assertNotIn("limites_execucao", p)
        imediata = tese(tipo_entrada="imediata")
        copia = deepcopy(imediata)
        reg = {}
        o.reter([imediata], reg, {}, BASE, CFG, hora(10))
        self.assertEqual(imediata, copia)
        self.assertFalse(reg.get("esperas6"))

    def test_nao_reabilita_veto_custo_ou_regra_invalida(self):
        for p in [
            tese(vetos=["Sem evidência"]),
            tese(custo_bps=1),
            tese(regra={}),
            tese(validade=marca(9)),
            tese(stop=101),
        ]:
            with self.subTest(p=p):
                self.assertEqual(reter(p)["estado"], o.INVALIDA)
                self.assertTrue(p["vetos"])
                self.assertFalse(p["simbolo"])

    def test_revisita_apenas_ultimo_retrato_sem_mutar_historico(self):
        x = reter(tese())
        hist = [dict(esperas6=[dict(x, id="antigo")]), dict(esperas6=[x])]
        copia = deepcopy(hist)
        self.assertEqual(o.acompanhar(hist, hora(190)), ["AAPL"])
        atual = o.revisitar(hist, {"AAPL": cotacao()}, hora(190), CFG)
        self.assertEqual([(z["id"], z["estado"]) for z in atual], [("X", o.PRONTO)])
        self.assertEqual(hist, copia)
        self.assertFalse(atual[0].get("aprovada"))
        self.assertEqual(o.revisitar([], {}, hora(190), CFG), [])

    def test_expira_no_limite_sem_estender_prazo(self):
        x = reter(tese())
        hist = [dict(esperas6=[x])]
        self.assertEqual(o.acompanhar(hist, hora(1500)), [])
        fim = o.revisitar(hist, {}, hora(1500), CFG)
        self.assertEqual(fim[0]["estado"], o.INVALIDA)
        self.assertEqual(fim[0]["validade"], x["validade"])
        self.assertEqual(o.revisitar([dict(esperas6=fim)], {}, hora(1501), CFG), [])
        self.assertNotEqual(verificar(dict(x, validade=marca(309)), cotacao()), o.PRONTO)
        self.assertEqual(verificar(dict(x, validade=marca(311)), cotacao()), o.PRONTO)

    def test_prontidao_exige_nova_validacao_a_cada_rodada(self):
        x = reter(tese())
        atual = o.revisitar([dict(esperas6=[x])], {"AAPL": cotacao()}, hora(190), CFG)
        self.assertEqual(atual[0]["estado"], o.PRONTO)
        hist = [dict(esperas6=atual)]
        self.assertEqual(o.acompanhar(hist, hora(195)), ["AAPL"])
        for dados in [{}, {"AAPL": cotacao(195, agenda6=["Evento inesperado"])}]:
            nova = o.revisitar(hist, dados, hora(195), CFG)
            self.assertEqual(len(nova), 1)
            self.assertNotEqual(nova[0]["estado"], o.PRONTO)
            self.assertEqual(nova[0]["validade"], x["validade"])

    def test_exige_agenda_verificada_selecao_e_cotacao_atual(self):
        x = reter(tese())
        sem_agenda = cotacao()
        del sem_agenda["agenda6"]
        for d in [
            sem_agenda,
            cotacao(agenda6=["Janela Fed"]),
            cotacao(selecionado=False),
            cotacao(191),
            cotacao(90),
            cotacao(ask=None),
            cotacao(valido=False),
            cotacao(fonte="Outra"),
            cotacao(moeda="BRL"),
            cotacao(historico_1m=[]),
        ]:
            with self.subTest(d=d):
                self.assertNotEqual(verificar(x, d), o.PRONTO)

    def test_extremos_do_minuto_e_da_vela_parcial_invalidam(self):
        x = reter(tese())
        for indice, valor in [(1, 104), (2, 99)]:
            with self.subTest(indice=indice):
                d = cotacao()
                d["historico_1m"][1][indice + 1] = valor
                self.assertEqual(verificar(x, d), o.INVALIDA)
                parcial = cotacao()
                parcial["parcial_5m"][indice] = valor
                self.assertNotEqual(verificar(x, parcial), o.PRONTO)

    def test_reteste_exige_volume_e_toque_em_minutos_distintos(self):
        regra = dict(modo="reteste_acima", periodo="1m", volume_min=30, prazo_min=12)
        x = reter(tese(regra=regra))
        self.assertEqual(x["estado"], o.ABERTOS[0])
        self.assertEqual(x["validade"], marca(730))
        self.assertEqual(verificar(x, cotacao()), o.PRONTO)
        d = cotacao()
        d["historico_1m"][1][-1] = 20
        self.assertEqual(verificar(x, d), o.ABERTOS[1])
        d["historico_1m"][2][-1] = 20
        self.assertEqual(verificar(x, d), o.ABERTOS[0])


class Selecao(unittest.TestCase):
    def escolher(self, prontas, indicativas=0):
        mercado = {}
        itens = []
        for i in range(25):
            s = f"AT{i:02d}"
            item = dict(simbolo=s, estado=o.PRONTO if i < prontas else "Em formação")
            d = cotacao(
                simbolo=s, leitura=dict(posicao_final=i + 1), tempos={"5m": True}, estrategia6=item
            )
            if i >= 25 - indicativas:
                d.update(classe="forex", bid=None, ask=None)
            mercado[s] = d
            itens.append(item)
        fila = dict(itens=itens)
        with (
            patch.object(o.cobertura4, "lacunas", return_value=[]),
            patch.object(o.fontes, "vetos", return_value=[]),
        ):
            final = o.enriquecer(mercado, fila, CFG, hora(190), [], {})
        self.assertEqual(list(final), fila["finalistas"])
        self.assertEqual(len(final), sum(x["finalista"] for x in itens))
        self.assertTrue(all(d["selecionado"] for d in final.values()))
        self.assertEqual(sum(fila["resumo"].values()), len(itens))
        return final

    def test_pre_selecao_divide_capacidade_entre_mercados_e_respeita_elegibilidade(self):
        import mesa

        mercado = {
            s: cotacao(simbolo=s, classe=classe, score=100-i)
            for i, (s, classe) in enumerate([
                ("A", "acao_us"), ("B", "acao_us"), ("C", "acao_us"), ("D", "acao_us"),
                ("E", "acao_us"), ("P", "acao_br"), ("Q", "acao_br"), ("R", "acao_br"),
            ])
        }
        mercado["BLOQUEADO"] = cotacao(valido=False, score=999, classe="acao_br")
        self.assertEqual(mesa.candidatos(mercado, 4), ["A", "P", "B", "Q"])
        # O estudo já acompanhado permanece prioritário dentro da sua praça.
        self.assertEqual(mesa.candidatos(mercado, 4, ["Q"]), ["Q", "A", "P", "B"])

    def test_finalistas_intercalam_so_quando_qualidade_e_estrutura_sao_equivalentes(self):
        simbolos = ["A", "B", "C", "D", "P", "Q"]
        cfg = dict(CFG, candidatos=4, candidatos_max6=4)
        for prontas, esperado in ((0, ["A", "P", "B", "Q"]), (4, ["A", "B", "C", "D"])):
            with self.subTest(prontas=prontas):
                mercado = {
                    s: cotacao(
                        simbolo=s, classe="acao_us" if i < 4 else "acao_br",
                        tempos={"5m": True}, leitura={"posicao_final": i + 1},
                        estrategia6={"estado": o.PRONTO if i < prontas else "Em formação"},
                    )
                    for i, s in enumerate(simbolos)
                }
                with patch.object(o.cobertura4, "lacunas", return_value=[]), patch.object(
                    o.fontes, "vetos", return_value=[]
                ):
                    final = o.enriquecer(mercado, {}, cfg, hora(190), [], {})
                self.assertEqual(list(final), esperado)

    def test_capacidade_base_acrescimos_e_teto(self):
        for prontas, n in [(0, 12), (3, 15), (22, 20)]:
            with self.subTest(prontas=prontas):
                self.assertEqual(len(self.escolher(prontas)), n)

    def test_classe_indicativa_presente_sem_confundir_com_oferta(self):
        final = self.escolher(3, 5)
        self.assertEqual(len(final), 16)
        self.assertTrue(any(d["classe"] == "forex" and not o.dupla(d) for d in final.values()))
        cheio = self.escolher(20, 5)
        self.assertEqual(len(cheio), 20)
        self.assertTrue(all(o.dupla(d) for d in cheio.values()))

    def test_agenda_bloqueada_rebaixa_estado_sem_perder_motivo(self):
        x = dict(simbolo="AAPL", estado=o.PRONTO, pronto=True)
        d = cotacao(leitura=dict(posicao_final=1), tempos={"5m": True}, estrategia6=x)
        fila = dict(itens=[x])
        with (
            patch.object(o.cobertura4, "lacunas", return_value=["Sem agenda"]),
            patch.object(o.fontes, "vetos", return_value=["Sem agenda"]),
        ):
            o.enriquecer({"AAPL": d}, fila, CFG, hora(190), [], {})
        self.assertEqual(x["agenda6"], ["Sem agenda"])
        self.assertFalse(x["pronto"])
        self.assertNotEqual(x["estado"], o.PRONTO)
        self.assertEqual(x["motivo"], "Sem agenda")


class Contraprova(unittest.TestCase):
    def preparar(self):
        criterio = dict(
            variavel="volume_relativo", sentido="abaixo_ou_igual", limite=1, prazo_min=10
        )
        p = tese(contestacao=dict(criterio=criterio, fixado_em=marca(345)))
        o.conferir(p, {"AAPL": cotacao(370)}, hora(370), hora(299), "revisão")
        self.assertFalse(p["vetos"])
        self.assertTrue(p["contestacao"]["medicoes"][0].get("pendente"))
        return p

    def test_pendencia_so_resolvida_com_fechamento_apos_o_criterio(self):
        p = self.preparar()
        o.conferir(p, {"AAPL": cotacao(605)}, hora(605), hora(299), "decisão")
        self.assertFalse(p["vetos"])
        self.assertEqual(p["contestacao"]["medicoes"][-1]["instante"], marca(600))

    def test_fechamento_anterior_ou_adverso_veta_na_decisao(self):
        for seg, volume in [(390, 1.2), (605, 1)]:
            with self.subTest(seg=seg):
                p = self.preparar()
                d = cotacao(seg, volume_relativo=volume)
                o.conferir(p, {"AAPL": d}, hora(seg), hora(299), "decisão")
                self.assertTrue(p["vetos"])


if __name__ == "__main__":
    unittest.main()
