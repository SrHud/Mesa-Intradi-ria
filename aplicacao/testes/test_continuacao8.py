"""Regressões da continuação pública, sempre sem rede, terminal ou sessões de IA."""

from contextlib import nullcontext
from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cenarios
import continuacao8 as c

ID = "20260102T164317111222Z"
AGORA = c.m.hora("2026-01-02T16:43:17.111222Z")
MARCA = "sentinela-privada"


def cotacao(s, **extras):
    return (
        c.cotacoes._inicial(s)
        | dict(valido=True, selecionado=True, recebido_em=c.m.iso(AGORA), preco=1)
        | extras
    )


def registro():
    cfg = c.m.parametros()
    return dict(
        id=ID,
        modo="simulacao",
        amplo=True,
        versao=c.politicas.versoes(cfg)[0],
        inicio=c.m.iso(AGORA),
        fim=c.m.iso(AGORA),
        politica=cfg,
        mercado={"AAPL": cotacao("AAPL")},
        fila6=dict(finalistas=["AAPL"]),
        diagnosticos={"macro": {"AAPL": {}}},
        contexto={},
        propostas=[],
        relatorio=[],
        avisos=[],
        mt57=dict(habilitado=False, conectado=False),
    )


class Coleta(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.raiz = Path(temp.name)
        self.origem = "20260102T164222999999Z"
        self.arquivo = self.raiz / "historico" / (self.origem + ".json")
        self.arquivo.parent.mkdir()
        dados = {
            "AAPL": cotacao("AAPL", privado=MARCA),
            "NVDA": cotacao("NVDA", divergencia=True),
            "VALE3.SA": cotacao("VALE3.SA", fonte="XP MT5", oferta7={"local": MARCA}),
            "MSFT": cotacao("MSFT", oferta6={"via": "arquivo"}),
            "TSLA": cotacao("TSLA"),
        }
        self.coleta = dict(
            id=self.origem,
            modo="coleta",
            amplo=True,
            inicio="2026-01-02T16:42:22Z",
            fim="2026-01-02T16:42:22Z",
            mercado=dados,
            propostas=[],
            fila6=dict(finalistas=["VALE3.SA", "MSFT", "AAPL", "NVDA"]),
            contexto={MARCA: 1},
        )
        self.gravar()

    def gravar(self):
        self.arquivo.write_text(json.dumps(self.coleta), encoding="utf8")

    def test_so_finalistas_publicos_de_uma_coleta_mista(self):
        meta = c.validar_coleta(self.origem, self.raiz)
        self.assertEqual(meta, dict(amplo=True, simbolos=["AAPL"], excluidos=3))
        self.assertNotIn(MARCA, str(meta))

    def test_id_adulterado_e_modo_errado(self):
        for ident in (
            None,
            [],
            self.origem + ".json",
            "../" + self.origem,
            "X" * 22,
            self.origem + "\n",
        ):
            with self.assertRaises(ValueError):
                c.validar_coleta(ident, self.raiz)
        for alteracao in (
            dict(id=ID),
            dict(modo="simulacao"),
            dict(amplo=1),
            dict(fila6={"finalistas": ["AAPL", "AAPL"]}),
        ):
            self.coleta.update(alteracao)
            self.gravar()
            with self.assertRaises(ValueError):
                c.validar_coleta(self.origem, self.raiz)

    def test_protecoes_antes_de_iniciar(self):
        with patch.object(c.m, "BASE", self.raiz), patch.object(c, "_isolado") as processo:
            with c.mesa.exclusivo(self.raiz), self.assertRaises(RuntimeError):
                c.executar_publica(self.origem, True, None)
            with self.assertRaises(ValueError):
                c.executar_publica(self.origem, False, None)
            self.coleta["fila6"]["finalistas"] = ["VALE3.SA"]
            self.gravar()
            with self.assertRaises(ValueError):
                c.executar_publica(self.origem, True, None)
            processo.assert_not_called()

    def test_gravacao_real_com_worker_simulado_e_ambiente_host_inalterado(self):
        c._copiar(c.m.BASE, self.raiz, False)
        antes = self.arquivo.read_bytes()
        eventos = []

        def simular(simbolos, amplo, laboratorio, avisar):
            self.assertEqual((simbolos, amplo, laboratorio), (["AAPL"], True, False))
            avisar(55, "etapa pública", fase="Revisão")
            return registro()

        with (
            patch.dict(os.environ, {"MESA_MT5": "1", "MESA_MT5_IA": "0"}),
            patch.object(c.m, "BASE", self.raiz),
            patch.object(c.mesa, "agora", return_value=AGORA),
            patch.object(c.mesa, "atualizar_estudos", return_value={}),
            patch.object(c.mesa, "finalizar_local", return_value=("h", "p")) as painel,
            patch.object(c, "_isolado", side_effect=simular),
        ):
            self.assertEqual(
                c.executar_publica(self.origem, True, lambda n, t: eventos.append((n, t))),
                ("h", "p"),
            )
            self.assertEqual(os.environ["MESA_MT5"], "1")
            self.assertFalse(painel.call_args.kwargs["consultar"])
        novo = (self.arquivo.parent / (ID + ".json")).read_text(encoding="utf8")
        self.assertNotIn(MARCA, novo)
        self.assertEqual(self.arquivo.read_bytes(), antes)
        self.assertIn((55, "etapa pública"), eventos)
        self.assertEqual(json.loads(novo)["origem_coleta"], self.origem)
        self.assertEqual(json.loads(novo)["continuacao8"]["revalidados"], ["AAPL"])

    def test_falha_preserva_relatorio_antigo_e_nao_publica_rodada(self):
        rel = self.raiz / "Relatorio.json"
        rel.write_text("[1]", encoding="utf8")
        with (
            patch.object(c.m, "BASE", self.raiz),
            patch.object(c.mesa, "agora", return_value=AGORA),
            patch.object(c.mesa, "atualizar_estudos", return_value={}),
            patch.object(c, "_isolado", side_effect=RuntimeError("falha")),
            self.assertRaises(RuntimeError),
        ):
            c.executar_publica(self.origem, True, lambda *a: None)
        self.assertEqual(json.loads(rel.read_text(encoding="utf8")), [1])
        self.assertEqual(list(self.arquivo.parent.glob("*.json")), [self.arquivo])


class Isolamento(unittest.TestCase):
    def test_pasta_minima_e_importacao_sem_redes(self):
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                {
                    "MESA_MT5": "1",
                    "MESA_MT5_IA": "1",
                    "APIFY_TOKEN": MARCA,
                    "MESA_ALPACA_KEY": MARCA,
                    "PYTHONPATH": MARCA,
                },
            ),
        ):
            destino = Path(tmp)
            c._copiar(c.m.BASE, destino, False)
            for item in ("dados", "historico", "Experimento.md", "demo.local", "Relatorio.json"):
                self.assertFalse((destino / item).exists())
            env = c._ambiente()
            self.assertEqual((env["MESA_MT5"], env["MESA_MT5_IA"]), ("0", "0"))
            self.assertNotIn(MARCA, str(env))
            script = "import continuacao8 as c,json;print(json.dumps(c.politicas.versoes(c.m.parametros())))"
            proc = subprocess.run(
                [sys.executable, "-B", "-s", "-E", "-X", "utf8", "-c", script],
                cwd=destino,
                env=env,
                text=True,
                capture_output=True,
                timeout=20,
                check=True,
            )
            self.assertEqual(json.loads(proc.stdout), list(c.politicas.versoes(c.m.parametros())))

    def test_ambiente_xp_nao_pode_ser_filho(self):
        with (
            patch.dict(os.environ, {"MESA_MT5": "1", "MESA_MT5_IA": "1"}),
            self.assertRaises(RuntimeError),
        ):
            c._processar(["AAPL"], True, False, None)

    def test_somente_simbolos_permitidos_apos_falha_individual(self):
        dados = {"AAPL": cotacao("AAPL"), "MSFT": cotacao("MSFT"), "NVDA": {}}
        with (
            patch.dict(os.environ, c._ambiente(), clear=True),
            patch.object(c.series5, "rodada", return_value=nullcontext()),
            patch.object(c.fluxo4, "Rodada"),
            patch.object(c, "_LotePublico"),
            patch.object(c.mesa, "preparar", return_value=(dados, AGORA, [], {}, {})),
            patch.object(c.mesa, "consolidar", return_value=dict(status_fontes={})) as consolidar,
            patch.object(c.mesa.atualidade7, "qualidade", return_value={}),
        ):
            c._processar(["AAPL", "NVDA"], True, False, lambda *a: None)
            args = consolidar.call_args.args
            self.assertEqual(args[2:4], ([], {"memorias": {}}))
            self.assertEqual(list(args[-2][0]), ["AAPL"])
            dados["AAPL"]["oferta7"] = {"local": 1}
            with self.assertRaises(RuntimeError):
                c._processar(["AAPL"], True, False, lambda *a: None)
            consolidar.assert_called_once()

    def test_recusa_ampliacao_da_lista_preco_antigo_e_alteracao_da_politica(self):
        meta = dict(simbolos=["AAPL", "NVDA"], amplo=True, excluidos=2)
        r = registro()
        c._validar_resultado(r, meta, AGORA, AGORA, False)
        self.assertIn("NVDA", r["continuacao8"]["indisponiveis"])
        for alteracao in (
            dict(modo="coleta"),
            dict(amplo=False),
            dict(versao="outra"),
            dict(mercado={"AAPL": cotacao("AAPL", oferta6={"via": "iex"})}),
            dict(mercado={"AAPL": cotacao("AAPL", recebido_em="2025-12-29T16:00:00Z")}),
            dict(mercado={"AAPL": cotacao("AAPL"), "MSFT": cotacao("MSFT")}),
            dict(diagnosticos={"macro": {"MSFT": {}}}),
            dict(propostas=[{"simbolo": "NVDA"}]),
            dict(etapas={"revisao": {"TSLA": cotacao("TSLA")}}),
            dict(etapas={"experimento": [{"simbolo": "AAPL"}]}),
        ):
            with self.subTest(alteracao=alteracao), self.assertRaises(ValueError):
                c._validar_resultado(registro() | alteracao, meta, AGORA, AGORA, False)


class Risco(unittest.TestCase):
    def test_5_de_5_nao_superam_reservas_do_dia(self):
        for perda, aprovacoes in ((None, 1), (1, 0)):
            r = cenarios.simular(laboratorio=True)
            r["politica"] = c.m.parametros()
            self.assertEqual(len(r["relatorio"]), 1)
            p = r["relatorio"][0]
            hist = (
                []
                if perda is None
                else [
                    dict(
                        modo="simulacao",
                        fim=r["inicio"],
                        relatorio=[dict(simbolo="VALE3.SA", perda_pct=perda, validade=r["fim"])],
                    )
                ]
            )
            c._controle_local(r, hist, c.m.hora(r["fim"]))
            self.assertEqual(len(r["relatorio"]), aprovacoes)
            if perda:
                self.assertIn("Orçamento de risco do dia excedido.", p["vetos"])

    def test_tempo_decorrido_ou_veto_impedem_liberacao(self):
        for veto, atraso in ((False, 150), (True, 0)):
            r = cenarios.simular(veto=veto)
            r["politica"] = c.m.parametros()
            c._controle_local(r, [], c.m.hora(r["fim"]) + timedelta(seconds=atraso))
            self.assertEqual(r["relatorio"], [])


if __name__ == "__main__":
    unittest.main()
