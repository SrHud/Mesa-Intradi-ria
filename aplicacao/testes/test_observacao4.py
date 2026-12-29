"""Estudo observacional, janelas, controles e arquivos locais."""

import copy
import gzip
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import observacao4 as obs
from quantitativo import horario

T = int(datetime(2026, 12, 28, 15, 0, tzinfo=UTC).timestamp())


def mercado(s, t):
    return {
        "simbolo": s,
        "valido": True,
        "selecionado": True,
        "instante": horario(t - 3),
        "sessao": "regular",
        "classe": "acao_us",
        "fonte": "Dados de teste",
        "moeda": "USD",
        "inicio_sessao": horario(T - 1800),
        "fim_sessao": horario(T + 21600),
    }


def rodada(t=T + 17, dados=True):
    ativo = {"mencoes": 60, "anterior": 20, "alerta": True}
    controle = {"mencoes": 15, "anterior": 20, "alerta": False}
    return {
        "id": str(t),
        "inicio": horario(t),
        "fim": horario(t),
        "versao": "4.sim",
        "modo": "coleta",
        "mercado": {s: mercado(s, t) for s in ("NVDA", "AAPL")},
        "social": {"consultado_em": horario(t - 5), "ativos": {"NVDA": ativo, "AAPL": controle}}
        if dados
        else {},
    }


def serie(sentido=1):
    return [[T + 60 * i, 100, 160, 40, 100 + i * sentido, 1] for i in range(1, 31)]


def posterior(t=T + 1900):
    b = rodada(t, False)
    b["mercado"]["NVDA"]["historico_1m"] = serie()
    b["mercado"]["AAPL"]["historico_1m"] = serie(-1)
    return b


class Observacao(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.raiz = Path(temp.name)
        (self.raiz / "historico").mkdir()

    def revisar(self, hist, corte=T + 3600):
        return obs.revisar(hist, self.raiz, datetime.fromtimestamp(corte, UTC))

    def arquivar(self, r):
        arq = self.raiz / "historico" / (r["id"] + ".series.gz")
        campos = {s: {"historico_1m": d.pop("historico_1m")} for s, d in r["mercado"].items()}
        raw = gzip.compress(json.dumps(campos).encode())
        arq.write_bytes(raw)
        r.update(arquivo_series=arq.name, sha256_series=sha256(raw).hexdigest())
        return arq

    def test_somente_apos_observacao_e_com_controle(self):
        hist = [posterior(), rodada()]
        antes = copy.deepcopy(hist)
        rel = self.revisar(hist)
        self.assertEqual(antes, hist)
        self.assertTrue(rel["amostra_insuficiente"])
        por_s = {x["simbolo"]: x for x in rel["linhas"]}
        self.assertEqual(por_s["NVDA"]["base_em"], horario(T + 60))
        self.assertTrue(por_s["NVDA"]["alerta"])
        self.assertFalse(por_s["AAPL"]["alerta"])
        self.assertEqual(por_s["NVDA"]["retornos"], {"5": 5, "15": 15, "30": 30})
        self.assertEqual(por_s["AAPL"]["retornos"]["30"], -30)
        for x in rel["resumo"]:
            self.assertEqual([x["alertas"], x["controle"]], [1, 1])
            self.assertEqual(x["media_abs_alertas"], x["minutos"])
            self.assertEqual(x["media_abs_controle"], x["minutos"])

    def test_sem_pareamento_improprio(self):
        a = rodada()
        a["mercado"]["NVDA"]["selecionado"] = False
        a["social"]["ativos"]["AAPL"]["anterior"] = 4
        self.assertFalse(self.revisar([a, posterior()])["linhas"])
        a["social"]["ativos"]["AAPL"]["x"] = {"atual": 4, "anterior": 6}
        (item,) = self.revisar([a, posterior()])["linhas"]
        self.assertEqual(item["simbolo"], "AAPL")
        a["social"]["ativos"]["AAPL"]["alerta"] = None
        self.assertFalse(self.revisar([a, posterior()])["linhas"])

    def test_legado_futuro_ou_sem_hora_social(self):
        a = rodada()
        a["versao"] = "3.sim"
        self.assertFalse(self.revisar([a, posterior()])["linhas"])
        b = rodada()
        b["social"]["consultado_em"] = None
        self.assertFalse(self.revisar([b, posterior()])["linhas"])
        self.assertFalse(self.revisar([rodada()], T)["linhas"])
        r = self.revisar([rodada(), posterior()], T + 1200)
        self.assertTrue(all(x["media_abs_alertas"] is None for x in r["resumo"]))

    def test_preco_vencido_ou_invalido_na_observacao(self):
        a = rodada()
        a["mercado"]["AAPL"]["instante"] = horario(T - 95)
        a["mercado"]["NVDA"]["valido"] = False
        self.assertFalse(self.revisar([a, posterior()])["linhas"])

    def test_primeira_janela_sem_sobreposicao(self):
        rel = self.revisar([rodada(), rodada(T + 300), rodada(T + 1790), posterior()])
        self.assertEqual(len(rel["linhas"]), 2)
        self.assertTrue(all(e["inicio"] == horario(T + 17) for e in rel["linhas"]))
        outra = self.revisar([rodada(), rodada(T + 1810), posterior()])
        self.assertEqual(len(outra["linhas"]), 4)
        self.assertEqual(outra["resumo"][-1]["alertas"], 1)

    def test_vela_nao_fechada_lacuna_ou_duplicata(self):
        a = rodada()
        rel = self.revisar([a, posterior(T + 960)])
        self.assertEqual([j["controle"] for j in rel["resumo"]], [1, 0, 0])
        b = posterior()
        b["mercado"]["NVDA"]["historico_1m"].pop(10)
        b["mercado"]["AAPL"]["historico_1m"].append(serie(-1)[1])
        rel = self.revisar([a, b])
        self.assertEqual([j["alertas"] for j in rel["resumo"]], [1, 0, 0])
        self.assertEqual([j["controle"] for j in rel["resumo"]], [0, 0, 0])

    def test_nao_atravessa_sessao_nem_fonte(self):
        a, b = rodada(), posterior()
        b["mercado"]["NVDA"]["inicio_sessao"] = horario(T + 600)
        b["mercado"]["AAPL"]["fonte"] = "Outro"
        rel = self.revisar([a, b])
        self.assertFalse(any(x["alertas"] or x["controle"] for x in rel["resumo"]))

    def test_arquivo_verificado_e_intacto(self):
        b = posterior()
        arq = self.arquivar(b)
        raw = arq.read_bytes()
        self.assertEqual(self.revisar([rodada(), b])["resumo"][2]["alertas"], 1)
        self.assertEqual(arq.read_bytes(), raw)
        arq.write_bytes(raw + b"A")
        rel = self.revisar([rodada(), b])
        self.assertEqual(rel["resumo"][0]["alertas"], 0)
        self.assertTrue(any("Arquivo" in av for av in rel["avisos"]))

    def test_rejeita_caminho_alterado(self):
        b = posterior()
        self.arquivar(b)
        b["arquivo_series"] = "../" + b["arquivo_series"]
        self.assertEqual(self.revisar([rodada(), b])["resumo"][0]["controle"], 0)

    def test_corte_antes_do_fim_ou_barra_da_propria_rodada(self):
        a = posterior(T + 17)
        a["social"] = rodada()["social"]
        b = posterior()
        b["fim"] = horario(T + 4000)
        rel = self.revisar([a, b])
        self.assertFalse(any(x["alertas"] or x["controle"] for x in rel["resumo"]))

    def test_sem_chamada_externa_ou_abertura_de_arquivo_desnecessaria(self):
        b = posterior(T + 170)
        self.arquivar(b).unlink()
        rel = self.revisar([rodada(), b])
        self.assertFalse(any("Arquivo" in av for av in rel["avisos"]))


if __name__ == "__main__":
    unittest.main()
