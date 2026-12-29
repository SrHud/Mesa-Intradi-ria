"""Carteira experimental. As barras, os pareceres e os horários são fictícios."""

from copy import deepcopy
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demonstracao import agentes_demo as motor
from demonstracao import carteira_demo
from motor import PAPEIS


T = 1_800_000_010


def cenario(venda=False):
    ref = T - 10
    v5 = []
    for j in range(23):
        base = 99 + 0.05 * j
        v5.append([ref - 300 * (24 - j), base, base + 0.20, base - 0.15, base + 0.05, 200])
    v1 = []
    for j in range(24):
        base = 100.15 + (j - 19) * 0.055
        v1.append(
            [
                ref - 60 * (24 - j),
                base,
                base + 0.06,
                base - 0.01,
                base + 0.055,
                20 if j < 19 else 32,
            ]
        )
    ult = v1[-5:]
    v5.append(
        [ref - 300, ult[0][1], max(v[2] for v in ult), min(v[3] for v in ult), ult[-1][4], 160]
    )
    if venda:
        for v in v1 + v5:
            v[1:5] = [200 - v[1], 200 - v[3], 200 - v[2], 200 - v[4]]
    d = dict(
        simbolo="USDJPY",
        classe="forex",
        apto=True,
        tick_utc_s=T - 1,
        bid=v5[-1][4],
        ask=v5[-1][4] + 0.005,
        digitos=3,
        m1_utc=v1,
        m5_utc=v5,
    )
    amostra = dict(
        ok=True,
        conta_id="a" * 32,
        instrumentos=[d, dict(deepcopy(d), simbolo="USDCAD")],
        relogio=dict(estado="confirmado", offset_s=7200, confirmacoes=2),
    )
    carteira = dict(
        patrimonio=10000,
        saldo=10000,
        exposicao_pct=0,
        risco_dia_pct=0,
        risco_disponivel_pct=1,
        posicoes=[],
        agentes=[dict(id=p, fechadas=0) for p in PAPEIS],
    )
    agenda = dict(
        ok=True,
        fonte="Agenda fictícia",
        instante_s=T - 20,
        bloqueio=False,
        motivo="Sem evento na janela.",
        lado="",
    )
    noticia = dict(
        agenda, fonte="Agência fictícia", evento_s=ref - 620, motivo="Divulgação de indicador."
    )
    return amostra, dict(
        carteira=carteira,
        macro={"*": agenda},
        noticias={"USDJPY": noticia, "USDCAD": deepcopy(noticia)},
    )


def respostas(planos):
    autores = {p["autor"]: p for p in planos}
    return {
        a: dict(
            simbolo=autores.get(a, {}).get("simbolo", ""),
            lado=autores.get(a, {}).get("lado", ""),
            motivo="O pivô permanece válido.",
            votos=[
                dict(
                    autor=b,
                    simbolo=p["simbolo"],
                    lado=p["lado"],
                    decisao="aprovar",
                    motivo="Critério conferido.",
                )
                for b, p in autores.items()
                if a != b
            ],
        )
        for a in PAPEIS
    }


class MandatosDemo(unittest.TestCase):
    def setUp(self):
        self.a, self.c = cenario()

    def rodar(self):
        return motor.analisar(self.a, self.c, T)

    def test_seis_autores_trinta_avaliacoes(self):
        a, c = deepcopy(self.a), deepcopy(self.c)
        r = self.rodar()
        self.assertEqual((self.a, self.c), (a, c))
        self.assertEqual((len(r["agentes"]), len(r["propostas"]), r["votos"]), (10, 6, 30))
        self.assertEqual(r["aprovadas"], 1)
        self.assertEqual({p["autor"] for p in r["propostas"]}, set(PAPEIS))
        for p in r["propostas"]:
            self.assertEqual({v["agente"] for v in p["votos"]}, set(PAPEIS) - {p["autor"]})
            self.assertEqual(len(p["auxiliares"]), 4)
            self.assertGreaterEqual(p["rr"], 2)
            self.assertGreaterEqual(p["spread_bps"] + p["custo_bps"], 5)
            self.assertTrue(p["stop"] < p["entrada"] < p["alvo"])
            self.assertLessEqual(p["estresse_pct"], 0.5)
            self.assertLessEqual(p["perda_pct"], 0.25)
            self.assertEqual(p["validade_s"], p["tick_utc_s"] + 1800)
            self.assertTrue(all(v["motivo"] for v in p["votos"] + p["auxiliares"]))
        self.assertNotIn(self.a["conta_id"], json.dumps(r, allow_nan=False))

    def test_venda(self):
        self.a, self.c = cenario(True)
        p = self.rodar()["propostas"][0]
        self.assertTrue(p["aprovada"])
        self.assertEqual(p["entrada"], self.a["instrumentos"][0]["bid"])
        self.assertTrue(p["stop"] > p["entrada"] > p["alvo"])

    def test_veto_nao_pode_ser_contornado_por_duplicata(self):
        self.c["ia"] = respostas(self.rodar()["propostas"])
        self.assertEqual(self.rodar()["aprovadas"], 1)
        self.c["ia"]["risco"]["votos"][0].update(decisao="vetar")
        r = self.rodar()
        self.assertEqual(r["aprovadas"], 0)
        self.assertEqual(r["propostas"][0]["aprovacoes"], 4)
        self.assertEqual(r["propostas"][0]["votos"][-1]["ia"], "vetar")

    def test_falta_ia_autor_divergente_voto_repetido(self):
        respostas_ok = respostas(self.rodar()["propostas"])
        self.c["ia"] = {}
        self.assertFalse(self.rodar()["aprovadas"])
        self.c["ia"] = deepcopy(respostas_ok)
        self.c["ia"]["scout"]["lado"] = "venda"
        self.assertFalse(self.rodar()["propostas"][0]["aprovada"])
        self.c["ia"] = respostas_ok
        votos = respostas_ok["risco"]["votos"]
        votos.append(votos[0])
        self.assertFalse(self.rodar()["aprovadas"])

    def test_ia_nao_libera_bloqueios_de_agenda(self):
        self.c["ia"] = respostas(self.rodar()["propostas"])
        self.c["macro"]["*"]["bloqueio"] = True
        r = self.rodar()
        self.assertTrue(r["propostas"])
        self.assertFalse(r["aprovadas"])
        self.assertTrue(any(v["local"] == "vetar" for v in r["propostas"][0]["votos"]))

    def test_noticias_sem_horario_publicacao_futura_ou_consulta_vencida(self):
        for dados in (
            dict(evento_s=None),
            dict(evento_s=T + 1),
            dict(evento_s=T - 7201),
            dict(instante_s=T - 301),
            dict(fonte=""),
            dict(lado="venda"),
        ):
            self.a, self.c = cenario()
            for notícia in self.c["noticias"].values():
                notícia.update(dados)
            self.assertFalse(self.rodar()["aprovadas"], dados)

    def test_relogio_tick_e_ohlc(self):
        for alteracao in (
            "relogio",
            "conta",
            "futuro",
            "velho",
            "divergencia",
            "lacuna",
            "duplicata",
            "bid",
        ):
            self.a, self.c = cenario()
            if alteracao == "relogio":
                self.a["relogio"]["confirmacoes"] = 1
            if alteracao == "conta":
                self.a["conta_id"] = None
            for d in self.a["instrumentos"]:
                if alteracao == "futuro":
                    d["tick_utc_s"] = T + 0.02
                if alteracao == "velho":
                    d["tick_utc_s"] = T - 16
                if alteracao == "divergencia":
                    d["m5_utc"][-1][2] += 1
                if alteracao == "lacuna":
                    d["m1_utc"].pop(-2)
                if alteracao == "duplicata":
                    d["m5_utc"].append(d["m5_utc"][-1])
                if alteracao == "bid":
                    d["bid"] = None
            self.assertFalse(self.rodar()["propostas"], alteracao)

    def test_triagem_sem_tese_todos_os_mandatos(self):
        for d in self.a["instrumentos"]:
            d["ask"] = d["bid"] + 0.3
        r = self.rodar()
        self.assertEqual(r["avaliados"], 2)
        self.assertEqual((len(r["propostas"]), r["votos"]), (0, 0))
        self.assertEqual(len(r["agentes"]), 10)
        for p in r["agentes"]:
            self.assertGreater(p["leituras"], 0)
            self.assertEqual(p["votos"], 0)
            self.assertTrue(p["diagnosticos"][0]["motivo"])
            if p["papel"] == "Auxiliar":
                self.assertEqual(p["estado"], "Triagem concluída")
                self.assertEqual(p["diagnosticos"][0]["etapa"], "triagem")

    def test_limites_e_carteira(self):
        for k, v in [
            ("exposicao_pct", 10),
            ("risco_dia_pct", 1),
            ("risco_disponivel_pct", 0),
            ("posicoes", [{"simbolo": "USDJPY"}]),
            ("posicoes", [{"lacuna": True}]),
        ]:
            self.a, self.c = cenario()
            self.c["carteira"][k] = v
            self.assertFalse(self.rodar()["aprovadas"], k)
        self.c["carteira"] = {}
        self.assertFalse(self.rodar()["aprovadas"])

    def test_custos_reduzem_rr(self):
        for d in self.a["instrumentos"]:
            d["classe"] = "acao_br"
            d["m5_utc"][-14][2] = d["bid"] + 0.65
            d["ask"] = d["bid"] + 0.09
        r = self.rodar()
        self.assertTrue(r["propostas"])
        self.assertTrue(all(p["rr"] < 2 for p in r["propostas"]))
        self.assertEqual(r["aprovadas"], 0)

    def test_integracao_sqlite_temporario(self):
        with TemporaryDirectory() as pasta:
            bd = Path(pasta) / "mesa.sqlite3"
            self.c["carteira"] = carteira_demo.resumo(bd, self.a["conta_id"], T)
            r = carteira_demo.registrar(bd, self.a, self.rodar(), T)
            self.assertEqual(r["abertas"], 1)
            self.assertEqual(r["propostas"], 6)
            self.assertEqual(r["votos"], 30)
