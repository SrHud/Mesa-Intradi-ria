"""Verificações determinísticas da V5. Nunca acessam a rede ou o banco do usuário."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cotacoes as c
import radar
import series5 as s5
import quantitativo as q

T = 1798416000
S = "BTC-USD"


def vela(t, v=100):
    return [t, v, v + 1, v - 1, v, 20]


def lote():
    r = c._inicial(S)
    r.update(preco=100, instante=c._iso(T), valido=True)
    return {S: r}


def detalhes():
    return {
        S: dict(
            historico_1m=[vela(T - 60), vela(T - 180)],
            historico_5m=[vela(T - k * 300) for k in range(42, 0, -1)],
            divergencia=False,
            tempos={},
            fontes_radar=[],
            avisos_radar=[],
        )
    }


class BancoV5(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(s5, "time", return_value=T + 1))
        self.enterContext(patch.object(radar, "time", return_value=T + 1))
        self.enterContext(
            patch.dict(
                os.environ, {"MESA_SERIES5": "1", "MESA_1M_PEDIDOS": "0", "MESA_1M_SEGUNDOS": "6"}
            )
        )
        self.enterContext(
            patch.object(s5, "build_opener", side_effect=AssertionError("Não consultar rede"))
        )
        self.enterContext(patch.object(c, "_ler", side_effect=AssertionError("Não consultar rede")))

    def test_isolamento_identidade_tempo(self):
        with s5.rodada(self.pasta) as banco:
            valores = [
                vela(T - 60),
                vela(T),
                vela(T - 59),
                vela(T + 60),
                vela(T - 180, -2),
                [T - 120, 10, 20, 9, 10, float("nan")],
            ]
            self.assertEqual(banco.mesclar(S, 60, valores, T, T), (1, 0))
            self.assertEqual(banco.ler(S, 60, T - 1), {})
            self.assertEqual(banco.ler(S, 300, T), {})
            self.assertEqual(banco.ler("EURUSD=X", 60, T), {})
            with self.assertRaises(ValueError):
                banco.mesclar("https://suspeito", 60, valores, T, T)
        with s5.rodada(self.pasta) as outro:
            self.assertEqual(outro.ler(S, 60, T), {T - 60: vela(T - 60)})
            self.assertEqual(outro.mesclar(S, 60, valores, T, T), (0, 0))

    def test_revisao_de_preco_nao_cria_certeza(self):
        with s5.rodada(self.pasta) as banco:
            b = vela(T - 180)
            banco.mesclar(S, 60, [b], T - 60, T - 60)
            self.assertEqual(banco.mesclar(S, 60, [vela(T - 180, 110)], T, T), (0, 1))
            self.assertEqual(banco.ler(S, 60, T)[T - 180], None)
        with s5.rodada(self.pasta):
            d = detalhes()
            s5.completar(lote(), d, {})
            self.assertEqual(d[S]["cobertura_1m"]["conflitos"], 1)
            self.assertEqual(d[S]["historico_1m"], [vela(T - 60)])

    def test_lacuna_sem_interpolacao(self):
        with s5.rodada(self.pasta):
            d = detalhes()
            s5.completar(lote(), d, {})
            resumo = d[S]["cobertura_1m"]
            self.assertEqual((resumo["barras"], resumo["recentes"]), (2, 1))
            self.assertEqual(resumo["lacunas"], 208)
            self.assertEqual(resumo["analogos"], 3)
            self.assertEqual(resumo["cobertura_pct"], 0)
            self.assertEqual(d[S]["tempos"]["1m"]["n"], 1)

    def test_pagina_corrompida(self):
        with s5.rodada(self.pasta) as banco:
            banco.mesclar(S, 60, [vela(T - 180)], T, T)
            with banco.db:
                banco.db.execute("UPDATE paginas SET conteudo = ?", (b"[]",))
        with s5.rodada(self.pasta) as banco:
            self.assertFalse(banco.ler(S, 60, T))
            self.assertTrue(banco.danificados)
            d = detalhes()
            s5.completar(lote(), d, {})
            self.assertIn("página inválida", d[S]["cobertura_1m"]["aviso"])

    def test_memoria_inativa(self):
        with patch.dict(os.environ, {"MESA_SERIES5": "0"}), s5.rodada(self.pasta):
            d = detalhes()
            s5.completar(lote(), d, {})
            self.assertNotIn("cobertura_1m", d[S])
            self.assertFalse(list(self.pasta.iterdir()))

    def test_limite_nao_renovado_em_revisao(self):
        with patch.dict(os.environ, {"MESA_1M_PEDIDOS": "1"}), s5.rodada(self.pasta):

            def buscar(pedido, prazo):
                _, a, b = pedido
                return [vela(t) for t in range(a, b, 60)], "url", False

            with patch.object(s5, "_buscar", side_effect=buscar) as mock:
                d = detalhes()
                s5.completar(lote(), d, {})
                cobertura = d[S]["cobertura_1m"]
                self.assertEqual(cobertura["pedidos"], 1)
                self.assertEqual(cobertura["completos"], 3)
                s5.completar(lote(), detalhes(), {})
                mock.assert_called_once()

    def test_paginas_incompletas_ou_recentissimas_nao_substituem_rede(self):
        with s5.rodada(self.pasta) as banco:
            inicio = T - 2 * 86400
            fim = inicio + 86400
            pedido = (300, inicio, fim, radar._coinbase(S, 300, inicio, fim))
            banco.mesclar(
                S, 300, [vela(t) for t in range(inicio + 300, fim, 300)], T - 300, T - 300
            )
            self.assertFalse(s5.paginas(S, [pedido], T))
            banco.mesclar(S, 300, [vela(inicio)], T, T)
            self.assertEqual(len(s5.paginas(S, [pedido], T)[pedido[3]]), 288)
            self.assertFalse(s5.paginas(S, [pedido], T - 1))
            self.assertFalse(s5.paginas("ETH-USD", [pedido], T))
            self.assertFalse(s5.paginas(S, [(60, T - 1800, T, "agora")], T))

    def test_importacao_verifica_hash_origem_intervalo(self):
        origem = self.pasta / "historico"
        origem.mkdir()
        serie = origem / "r.series.gz"
        dados = {
            S: dict(
                historico_1m=[vela(T - 180), vela(T - 120), vela(T - 60)],
                fontes_radar=[
                    radar._coinbase(S, 60, T - 180, T - 120),
                    radar._coinbase("ETH-USD", 60, T - 120, T),
                ],
            )
        }
        serie.write_bytes(gzip.compress(json.dumps(dados).encode()))
        registro = dict(
            id="r",
            versao="4.11",
            modo="coleta",
            fim=c._iso(T),
            arquivo_series=serie.name,
            sha256_series="errado",
            mercado=lote(),
        )
        arq = origem / "r.json"
        arq.write_text(json.dumps(registro))
        destino = self.pasta / "destino"
        self.assertEqual(s5.importar(self.pasta, destino)["recusadas"], 1)
        registro["sha256_series"] = sha256(serie.read_bytes()).hexdigest()
        arq.write_text(json.dumps(registro))
        self.assertEqual(s5.importar(self.pasta, destino)["novas"], 1)
        self.assertEqual(s5.importar(self.pasta, destino)["novas"], 0)
        with s5.rodada(destino) as banco:
            self.assertEqual(banco.ler(S, 60, T), {T - 180: vela(T - 180)})

    def test_analogos_sem_acesso_ao_futuro(self):
        dados = detalhes()[S]
        casos = s5.analogos(dados["historico_5m"], T)
        self.assertEqual(len(casos), 3)
        self.assertEqual(casos, s5.analogos([*dados["historico_5m"], vela(T, 9999)], T))
        self.assertLessEqual(casos[-1] + 1800, T - 1800)
        d = {**lote()[S], **dados}
        d["historico_1m"] = [vela(casos[0] + j * 60) for j in range(30)] + [vela(casos[1])]
        p = {
            "simbolo": S,
            "entrada": 100,
            "alvo": 102,
            "stop": 98,
            "lado": "compra",
            "tipo_entrada": "condicional",
            "custo_bps": 40,
            "regra": {"modo": "acima", "periodo": "1m", "prazo_min": 10, "volume_min": None},
        }
        x = q.analisar(p, d, T, {})
        self.assertEqual(x["periodo_execucao"], "1m")
        self.assertEqual((x["comparaveis"], x["com_inicio"], x["completos"]), (3, 2, 1))
        self.assertEqual(x["cobertura_integral_pct"], 33.33)
        self.assertFalse(x["suficiente"])

    def test_paginas_dentro_dos_limites(self):
        for ativo, limite in [(S, 300 * 60), ("EURUSD=X", 7 * 86400)]:
            idas = list(s5._paginas_alvo(ativo, T, set(), [T - 10800, T - 3000]))
            self.assertTrue(idas)
            for _, a, b in idas:
                self.assertTrue(0 < b - a <= limite and b <= T)
            self.assertFalse(
                list(s5._paginas_alvo(ativo, T, set(range(T - 3600, T, 60)), [T - 3000]))
            )

    def test_ohlc_incoerente_com_5m_exclui_bloco(self):
        with s5.rodada(self.pasta):
            d = detalhes()
            d[S]["historico_1m"] = [vela(T - k * 60, 99 if k == 5 else 100) for k in range(1, 11)]
            s5.completar(lote(), d, {})
            resumo = d[S]["cobertura_1m"]
            self.assertEqual(resumo["discordantes_5m"], 5)
            self.assertEqual(resumo["conflitos"], 5)
            self.assertEqual(resumo["recentes"], 0)
            self.assertEqual(
                [b[0] for b in d[S]["historico_1m"]], list(range(T - 600, T - 300, 60))
            )

    def test_duplicata_em_pagina_nao_e_importada(self):
        with s5.rodada(self.pasta) as banco:
            self.assertEqual(banco.mesclar(S, 60, [vela(T - 60), vela(T - 60, 88)], T, T), (0, 1))
            self.assertIsNone(banco.ler(S, 60, T)[T - 60])

    def test_progresso_em_rodada_sem_respostas(self):
        passos = []
        with (
            s5.rodada(self.pasta),
            patch.object(radar, "_consulta", return_value=None),
            patch.object(radar, "_dia_anterior", return_value=None),
        ):
            r = radar.enriquecer(lote(), [S], lambda *args: passos.append(args))
        self.assertEqual(r[S]["cobertura_1m"]["barras"], 0)
        self.assertEqual(passos[-1][0], passos[-1][1])
        self.assertEqual(len({p[1] for p in passos}), 1)
        self.assertTrue(all(a[0] <= b[0] for a, b in zip(passos, passos[1:], strict=False)))
