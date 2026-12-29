"""Regressões do ciclo completo da V8, sem terminal, rede, saldo real ou IA externa."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import painel
import motor
import politicas
from demonstracao import servico_demo as servico
from test_agentes_demo import cenario, respostas, T


class RodadaV8(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.arquivo = Path(temp.name) / "demo.sqlite"
        self.amostra, self.contexto = cenario()
        self.amostra.update(consulta_utc="2027-01-15T08:00:10Z", mensagem="Fictício")
        self.segunda = deepcopy(self.amostra)
        self.segunda["consulta_utc"] = "2027-01-15T08:00:12Z"
        for d in self.segunda["instrumentos"]:
            d.update(
                ancora=[T - 1, d["bid"], d["ask"]],
                desde_s=T - 1,
                ticks=[[T + 1, d["bid"], d["ask"]]],
                tick_utc_s=T + 1,
                completo=True,
            )

    def ciclo(self, revisar=None):
        def padrao(amostra, previa, contexto, publicar):
            return respostas(previa["propostas"])

        leituras = [
            (self.amostra, self.contexto, T),
            (self.segunda, deepcopy(self.contexto), T + 2),
        ]
        with (
            patch.object(servico, "_ler_com_contexto", side_effect=leituras),
            patch.object(servico, "time", return_value=T + 2),
            patch.object(servico.pareceres_demo, "avaliar", side_effect=revisar or padrao) as ia,
        ):
            resultado = servico.executar("ia", lambda *args: None, self.arquivo)
            self.assertNotIn(self.amostra["conta_id"], json.dumps(resultado))
            self.sessoes = ia.call_count
            self.carteira = resultado["carteira"]
        return self.carteira["ultima_analise"]

    def test_sem_evidencia_preserva_pesquisa_e_dispensa_ia(self):
        self.contexto["noticias"] = {}
        a = self.ciclo()
        self.assertEqual(self.sessoes, 0)
        self.assertIn("ia_dispensada", a)
        self.assertEqual((a["modo"], a["aprovadas"]), ("local", 0))
        self.assertGreater(self.carteira["pesquisa"]["abertas"], 0)
        self.assertFalse(self.carteira["posicoes"])
        self.assertEqual(self.carteira["exposicao_pct"], 0)

    def test_plano_valido_revisado_e_persistido(self):
        a = self.ciclo()
        self.assertEqual(self.sessoes, 1)
        self.assertEqual((a["versao_demo"], a["modo"], a["aprovadas"]), ("8", "ia", 1))
        self.assertEqual((len(a["agentes"]), len(a["propostas"]), a["votos"]), (10, 6, 30))
        self.assertEqual(len(self.carteira["posicoes"]), 1)
        with patch.object(servico.carteira_demo, "time", return_value=T + 3):
            registro = servico.Controle(self.arquivo).consultar()["carteira"]
        self.assertEqual(registro["rodadas"], 1)
        self.assertEqual(registro["ultima_analise"]["funil"], a["funil"])
        self.assertNotIn("conta_id", registro)

    def test_preco_retorna_mas_tocou_stop_no_intervalo(self):
        for d in self.segunda["instrumentos"]:
            d["ticks"].insert(0, [T, 75.0, 75.005])
        a = self.ciclo()
        self.assertEqual(a["aprovadas"], 0)
        self.assertFalse(self.carteira["posicoes"])
        self.assertTrue(all("atingiu" in p["motivo"] for p in a["propostas"]))

    def test_lacuna_invalida_todos_os_votos(self):
        for d in self.segunda["instrumentos"]:
            d["completo"] = False
        a = self.ciclo()
        self.assertEqual((a["aprovadas"], self.carteira["pesquisa"]["abertas"]), (0, 0))
        self.assertTrue(all("trajetória" in p["motivo"] for p in a["propostas"]))

    def test_relogio_mudou_durante_os_pareceres(self):
        self.segunda["relogio"]["offset_s"] = 3600
        a = self.ciclo()
        self.assertEqual((a["funil"]["aprovadas"], a["funil"]["pesquisa"]), (0, 0))

    def test_recorte_dos_pareceres_e_da_tela(self):
        for d in self.amostra["instrumentos"]:
            d.update(base_m5_utc=d["m5_utc"] * 75, ticks=[[T, 17, 18]], senha="RESTRITO")
        self.contexto["carteira"]["segredo"] = "RESTRITO"
        a = servico.agentes_demo.analisar(self.amostra, self.contexto, T)
        pacote = servico.pareceres_demo.pacote(self.amostra, a, self.contexto)
        self.assertEqual(len(pacote["mercados"][0]["m5"]), 24)
        for dado in (pacote, servico._foto(self.amostra)):
            for sigilo in ("RESTRITO", "conta_id", "base_m5_utc", '"ticks"', "patrimonio"):
                self.assertNotIn(sigilo, json.dumps(dado))


class PainelV8(TestCase):
    def test_coleta_reutiliza_o_mesmo_conjunto_de_scripts(self):
        primeiro = painel.renderizar([], token="teste")
        with patch.object(Path, "read_text", side_effect=AssertionError("Releitura após coleta")):
            segundo = painel.renderizar([], token="teste")
        for html in (primeiro, segundo):
            for funcao in ("cobertura8", "pesquisa8", "fluxo8"):
                self.assertEqual(html.count("function " + funcao + "("), 1)
                self.assertLess(
                    html.index("function " + funcao + "("), html.index("abrir(rodadas.length-1)")
                )
            self.assertIn("reabrir8", html)
        self.assertTrue(politicas.versoes(motor.parametros())[0].startswith("8."))

    def test_estudo_de_custo_precisa_corresponder_a_rodada_e_as_series(self):
        ident = "20261228T190603752788Z"
        rodada = dict(id=ident, modo="simulacao", versao="8.teste", sha256_series="abc")
        with TemporaryDirectory() as temp:
            raiz = Path(temp)
            pasta = raiz / "dados" / "pesquisa_publica"
            pasta.mkdir(parents=True)
            arquivo = pasta / (ident + ".json")
            self.assertIsNone(painel._pesquisa_publica(raiz, rodada))
            arquivo.write_text("{arquivo incompleto", encoding="utf8")
            self.assertIsNone(painel._pesquisa_publica(raiz, rodada))
            estudo = dict(rodada, historico=[])
            arquivo.write_text(json.dumps(estudo), encoding="utf8")
            self.assertEqual(painel._pesquisa_publica(raiz, rodada), estudo)
            for mudanca in (
                dict(versao="antiga"),
                dict(modo="coleta"),
                dict(sha256_series="outro"),
            ):
                self.assertIsNone(painel._pesquisa_publica(raiz, rodada | mudanca))
