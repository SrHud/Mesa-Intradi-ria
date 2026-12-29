"""Reprodução offline da resposta sem corpo na série diária da meta Selic."""

import json
from datetime import UTC, datetime
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

import fontes

H = datetime(2026, 12, 29, 2, 50, tzinfo=UTC)  # Ainda é 28/12 no Brasil.


def falha(codigo):
    exc = HTTPError("https://api.bcb.gov.br", codigo, "SGS", {}, None)
    exc.close()  # Imita o encerramento feito pelo cliente fontes.ler.
    return exc


def dados(*linhas):
    return json.dumps([dict(data=d, valor=v) for d, v in linhas]).encode()


class MetaSelic(TestCase):
    def test_corte_local_e_reconsulta_na_mesma_serie(self):
        bruto = dados(("29/12/2026", 10), ("28/12/2026", "13.75"), ("01/09/2026", 14))
        with patch.object(fontes, "ler", side_effect=[falha(304), bruto]) as ler:
            (doc,) = fontes.sgs(H, 432)
        self.assertEqual(ler.call_count, 2)
        self.assertEqual(doc["referencia"], "2026-12-28")
        self.assertIn("13.75", doc["titulo"])
        self.assertIn("14 em 2026-09-01", doc["titulo"])
        self.assertIn("304", doc["consulta_alternativa"])
        self.assertIn("dataInicial=30/08/2026", ler.call_args_list[0].args[0])
        self.assertIn("dataInicial=31/08/2026", doc["url"])
        self.assertEqual(doc["url"], ler.call_args.args[0])
        for chamada in ler.call_args_list:
            self.assertIn("api.bcb.gov.br/dados/serie/bcdata.sgs.432/", chamada.args[0])
            self.assertIn("dataFinal=28/12/2026", chamada.args[0])

    def test_sem_repeticao_quando_bcb_ja_respondeu(self):
        with patch.object(fontes, "ler", return_value=dados(("28/12/2026", "10.00"))) as ler:
            (doc,) = fontes.sgs(H, 432)
        self.assertNotIn("consulta_alternativa", doc)
        ler.assert_called_once()

    def test_sem_fuga_de_limite_ou_mudanca_do_ipca(self):
        for serie, erro in [(432, 429), (432, 403), (433, 304)]:
            with (
                self.subTest(serie=serie, erro=erro),
                patch.object(fontes, "ler", side_effect=falha(erro)) as ler,
            ):
                with self.assertRaises(HTTPError):
                    fontes.sgs(H, serie)
                ler.assert_called_once()

    def test_sem_estimativa_quando_so_ha_datas_antigas_ou_futuras(self):
        bruto = dados(("01/01/2027", "12.25"), ("19/12/2026", "12.75"))
        with patch.object(fontes, "ler", side_effect=[falha(304), bruto]):
            self.assertEqual(fontes.sgs(H, 432), [])

    def test_rejeita_numero_invalido_e_metas_conflitantes(self):
        for v in [True, "inf", "NaN", 12.25]:
            bruto = dados(("28/12/2026", "12.5"), ("28/12/2026", v))
            with self.subTest(valor=v), patch.object(fontes, "ler", return_value=bruto):
                with self.assertRaises(ValueError):
                    fontes.sgs(H, 432)

    def test_aviso_ao_painel_se_a_segunda_resposta_tambem_for_304(self):
        # Isola todas as tarefas de rede e mantém o coletor real para os status.
        def ler(url):
            if "sgs.432/" in url:
                raise falha(304)
            return b"[]"

        outras = {
            k: (lambda _agora: [])
            for k in (
                "liquidez",
                "focus",
                "fed",
                "reunioes",
                "_fed_mensal",
                "_copom",
                "curva",
                "ibge",
                "cripto",
            )
        }
        with patch.multiple(fontes, ler=ler, **outras):
            docs, status = fontes.coletar(H, [])
        self.assertIn("304 sem dados", status["Selic"])
        self.assertFalse(docs)
