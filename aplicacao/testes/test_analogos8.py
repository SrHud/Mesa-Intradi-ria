"""Amostras sintéticas de velas M5, sem uso de MT5, rede ou histórico instalado."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from time import process_time
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demonstracao import analogos8 as q


T = 20000 * 86400 + 10800


def serie(n=1800, sinal=1, simbolo="USDJPY"):
    base = []
    inicial = 100 if sinal == 1 else 200
    for i in range(n):
        o = inicial + sinal * i * 0.02
        c = o + sinal * 0.02
        base.append([T + 300 * i, o, max(o, c) + 0.03, min(o, c) - 0.03, c, 60])
    t = T + 300 * n + 10
    bid = inicial + sinal * n * 0.02
    ask = bid + 0.005
    ent = ask if sinal == 1 else bid
    d = dict(
        simbolo=simbolo,
        classe="forex",
        apto=True,
        tick_utc_s=t,
        bid=bid,
        ask=ask,
        referencia_m5="bid",
        base_m5_utc=base,
        m5_utc=deepcopy(base[-24:]),
    )
    p = dict(
        simbolo=simbolo,
        lado="compra" if sinal == 1 else "venda",
        entrada=ent,
        stop=ent - sinal * 0.10,
        alvo=ent + sinal * 0.10,
        tick_utc_s=t,
        custo_bps=0,
        regime="Tendência de alta" if sinal == 1 else "Tendência de baixa",
        aprovada=False,
        exposicao_pct=0,
        votos=[dict(decisao="vetar")],
    )
    return d, p


def medir(d, p):
    a = dict(propostas=[p])
    q.medir(dict(instrumentos=[d]), a)
    return p["analogos"]


class Analogos(TestCase):
    def test_compra_venda_e_janelas_nao_sobrepostas(self):
        for sinal in (-1, 1):
            d, p = serie(sinal=sinal)
            r = medir(d, p)
            self.assertEqual(r["amostras"], (1800 - 15) // 6)
            self.assertEqual(r["dias"], 7)
            self.assertEqual(r["alvos"], r["amostras"])
            self.assertEqual(r["alvo_pct"], 100)
            self.assertGreater(r["r_medio"], 0)
            self.assertLess(r["r_medio"], 1)

    def test_sem_futuro_e_sem_interpolacao(self):
        d, p = serie()
        base = d["base_m5_utc"]
        r = medir(d, p)
        corte = T + 300 * 1800
        base.extend([[corte + 300 * i, 100, 114, 59, 101, 1000] for i in range(11)])
        self.assertEqual(medir(d, p), r)
        original = base[500]
        base.append(original)
        duplicada = medir(d, p)
        self.assertGreater(duplicada["lacunas"], 0)
        self.assertLess(duplicada["amostras"], r["amostras"])
        base.pop()
        base.pop(500)
        self.assertEqual(medir(d, p), duplicada)

    def test_regime_ou_direcao_diferentes(self):
        d, p = serie()
        self.assertEqual(medir(d, dict(p, regime="Lateral"))["amostras"], 0)
        p.update(lado="venda", entrada=d["bid"], stop=d["bid"] + 0.1, alvo=d["bid"] - 0.1)
        self.assertEqual(medir(d, p)["amostras"], 0)

    def test_serie_recente_invalida(self):
        d, p = serie()
        d["base_m5_utc"][-1][4] -= 0.01
        r = medir(d, p)
        self.assertIsNone(r["alvo_pct"])
        self.assertEqual(r["amostras"], 0)
        for invalida in ([], None, [[1, 1, 1, 1, 1, 1]], [[1]], ["ruim"]):
            r = medir(dict(d, base_m5_utc=invalida), p)
            self.assertIsNone(r["r_medio"])

    def test_ultimo_negocio_e_limite_de_spread(self):
        d, p = serie()
        d.update(referencia_m5="last", classe="acao_br")
        r = medir(d, p)
        self.assertIn("Último negócio", r["motivo"])
        self.assertGreater(r["amostras"], 30)
        d["bid"] = d["ask"] - 0.05
        self.assertEqual(medir(d, p)["amostras"], 0)
        d["referencia_m5"] = "desconhecida"
        self.assertIsNone(medir(d, p)["alvo_pct"])

    def test_trinta_amostras_nao_bastam_sem_cinco_dias(self):
        d, p = serie(600)
        r = medir(d, p)
        self.assertGreater(r["amostras"], 30)
        self.assertIsNone(r["r_medio"])
        self.assertIsNone(r["alvo_pct"])
        self.assertIn("insuficiente", r["motivo"])

    def test_primeiro_toque_conhecido_e_gaps(self):
        base = [(100, 100.1, 99.93, 100)]
        for s in (-1, 1):

            def simular(o, h, l, c):
                return q._desfecho(base + [(o, h, l, c)], s, 0.10, 1.0, 1.0, 0.05)

            evento, r = simular(100, 103, 97, 100)
            self.assertEqual((evento, r), ("ambiguas", None))
            evento, r = simular(100 - 2 * s, 103, 97, 100)
            self.assertEqual(evento, "stops")
            self.assertAlmostEqual(r, -2.15 / 1.05)
            evento, r = simular(100 + 2 * s, 103, 97, 100)
            self.assertEqual(evento, "alvos")
            self.assertAlmostEqual(r, 0.95 / 1.05)
            evento, r = simular(100, 100.4, 99.6, 100)
            self.assertEqual(evento, "tempo")
            self.assertAlmostEqual(r, -0.15 / 1.05)

    def test_excesso_de_ambiguas_oculta_estimativas(self):
        d, p = serie()
        p.update(stop=p["entrada"] - 0.034, alvo=p["entrada"] + 0.036)
        r = medir(d, p)
        self.assertGreater(r["ambiguas"], 0)
        self.assertEqual(r["ambiguas"] + r["amostras"], (1800 - 15) // 6)
        self.assertIsNone(r["alvo_pct"])
        self.assertIsNone(r["r_medio"])

    def test_custo_adicional_mantido_sem_repetir_spread(self):
        d, p = serie()
        p.update(alvo=p["entrada"] + 1, stop=p["entrada"] - 1)
        r = medir(d, p)
        self.assertEqual(r["tempo"], r["amostras"])
        # O preço histórico de entrada, usando o spread percentual da proposta,
        # gera exatamente uma largura + o complemento até o piso de 5 pb.
        frac = (d["ask"] - d["bid"]) / p["entrada"]
        precos = [(100 + j * 0.02) / (1 - frac) for j in range(18, 1800, 6)]
        esperado = sum((0.12 - 0.0005 * e) / (1 + (0.0005 - frac) * e) for e in precos) / len(
            precos
        )
        self.assertAlmostEqual(r["r_medio"], esperado, 5)
        self.assertLess(medir(d, dict(p, custo_bps=12))["r_medio"], r["r_medio"])

    def test_resultado_sem_mudar_decisao_e_cache_por_ativo(self):
        d, p = serie()
        amostra = dict(instrumentos=[d])
        analise = {k: [deepcopy(p)] for k in ("hipoteses", "propostas", "pesquisa")}
        analise["aprovadas"] = 0
        antes = deepcopy((amostra, analise))
        with (
            patch.object(q, "_preparar", wraps=q._preparar) as preparar,
            patch.object(q, "_medir", wraps=q._medir) as medir_unico,
        ):
            q.medir(amostra, analise)
            preparar.assert_called_once()
            medir_unico.assert_called_once()
        json.dumps(analise, allow_nan=False)
        for k in ("hipoteses", "propostas", "pesquisa"):
            self.assertGreater(analise[k][0].pop("analogos")["amostras"], 0)
        self.assertEqual(antes, (amostra, analise))

    def test_plano_sem_niveis_ou_fora_do_corte(self):
        d, p = serie()
        self.assertEqual(medir(d, dict(p, stop=None))["amostras"], 0)
        self.assertIsNone(medir(dict(d, apto=False), p)["r_medio"])
        for t in (d["tick_utc_s"] - 1, d["tick_utc_s"] + 16):
            q.medir(dict(instrumentos=[d]), dict(corte_s=t, propostas=[p]))
            self.assertEqual(p["analogos"]["amostras"], 0)
        q.medir(dict(instrumentos=[d, d]), dict(propostas=[p]))
        self.assertEqual(p["analogos"]["amostras"], 0)

    def test_orcamento_cpu_para_doze_ativos(self):
        pares = [serie(simbolo=f"TESTE{i}") for i in range(12)]
        amostra = dict(instrumentos=[d for d, p in pares])
        analise = dict(
            hipoteses=[dict(p, alvo=p["alvo"] - 0.005 * i) for d, p in pares for i in range(6)]
        )
        inicio = process_time()
        q.medir(amostra, analise)
        cpu = process_time() - inicio
        self.assertTrue(all(x["analogos"]["amostras"] == 297 for x in analise["hipoteses"]))
        self.assertLess(cpu, 2.0)
