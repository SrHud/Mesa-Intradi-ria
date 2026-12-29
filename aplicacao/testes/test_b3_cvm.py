"""Fontes B3 com cadastros e documentos sintéticos. Não consulta internet."""

import io
import unittest
import zipfile
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import b3_cvm
import canais4
import fontes


H = datetime(2026, 12, 29, 3, 38, tzinfo=UTC)


def pacote(arquivos):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo.encode("latin-1"))
    return b.getvalue()


class CadastroDocumentosB3(unittest.TestCase):
    def test_usa_somente_formulario_publicado_ativo_e_codigo_de_bolsa_exato(self):
        cab = "ID_DOC;CD_CVM;DT_REFER;VERSAO;DT_RECEB\n"
        cadastro = (cab + "10;002;2026-01-01;1;2026-01-10\n11;002;2026-01-01;2;2026-12-02\n"
                    + "12;002;2026-01-01;3;2026-12-29\n13;003;2026-01-01;1;2026-03-01\n"
                    + "14;004;2026-01-01;1;2026-03-02\n15;005;2026-01-01;1;\n")
        geral = ("ID_Documento;Codigo_CVM;Situacao_Registro_CVM\n10;002;Ativo\n11;002;Ativo\n"
                 + "12;002;Ativo\n13;003;Ativo\n14;004;Cancelado\n15;005;Ativo\n")
        valores = ("ID_Documento;Codigo_Negociacao;Sigla_Entidade_Administradora;Mercado;"
                   "Data_Inicio_Negociacao;Data_Fim_Negociacao;Data_Inicio_Listagem;Data_Fim_Listagem\n")
        for id_, ticker in ((10, "ANTG4"), (11, "ATUA4"), (11, "DUPL3"), (12, "FUTR3"),
                            (13, "DUPL3"), (14, "CANC3"), (15, "DATA3")):
            valores += f"{id_};{ticker};B3;Bolsa;;;;\n"
        valores += "11;FIND3;B3;Bolsa;;2026-12-01;;\n11;OTHR3;B3;Balcão;;;;\n"
        dados = pacote({"fca_cia_aberta_2026.csv": cadastro,
                        "fca_cia_aberta_geral_2026.csv": geral,
                        "fca_cia_aberta_valor_mobiliario_2026.csv": valores})
        self.assertEqual(b3_cvm.codigos_fca(H, Mock(return_value=dados)), {"ATUA4.SA": "2"})

    def test_ipe_data_sem_hora_pagamento_compartilhado_cache_e_futuro(self):
        colunas = "Codigo_CVM;Categoria;Data_Entrega;Link_Download;Assunto;Protocolo_Entrega;Nome_Companhia\n"
        url = "https://www.rad.cvm.gov.br/x"
        texto = colunas + "".join(
            f"9512;Aviso aos Acionistas;{dia};{url};Aviso de proventos;{i};Companhia A\n"
            for i, dia in enumerate(["2026-12-25", "2026-12-25", "2026-12-30"])
        )
        leitor = Mock(return_value=pacote({"ipe_cia_aberta_2026.csv": texto}))
        with patch.object(fontes, "ler", leitor):
            fontes.cvm(H, ["PETR3.SA", "PETR4.SA"])
            docs = fontes.cvm(H + timedelta(minutes=1), ["PETR3.SA", "PETR4.SA"])
        self.assertEqual(leitor.call_count, 1)
        self.assertEqual(len(docs), 4)
        self.assertEqual(len({e["id"] for e in docs}), 4)
        self.assertEqual({e["consultado_em"] for e in docs}, {fontes.iso(H)})
        for e in docs:
            self.assertEqual(e["tickers_relacionados"], ["PETR3.SA", "PETR4.SA"])
            self.assertEqual((e["precisao"], e["instante"]), ("dia", ""))
        self.assertEqual(len(fontes._recorte_cvm(docs, [])), 2)
        foco = fontes._recorte_cvm(docs, ["PETR4.SA"])
        self.assertEqual([e["simbolo"] for e in foco], ["PETR4.SA", "PETR4.SA"])

    def test_rodada_so_com_cripto_obtem_documentos_sem_promover_acao(self):
        chamadas = []
        def cvm(agora, papeis, mapa):
            chamadas.append((papeis, mapa))
            return []
        demais = {k: Mock(return_value=[]) for k in ("liquidez", "focus", "sgs", "fed", "reunioes",
                   "_fed_mensal", "_copom", "curva", "ibge", "cripto")}
        selecionados = ["BTC-USD"]
        with patch.multiple(fontes, cvm=cvm, **demais), patch.object(
                b3_cvm, "codigos_fca", return_value={"WEGE3.SA": "5410"}):
            docs, status = fontes.coletar(H, selecionados, acompanhar_b3=["WEGE3.SA", "X", "BOVA11.SA"])
        self.assertEqual(selecionados, ["BTC-USD"])
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(chamadas[0][0], ["WEGE3.SA"])
        self.assertEqual(chamadas[0][1]["WEGE3.SA"], "5410")
        self.assertIn("1/1 papéis", status["CVM · acompanhamento B3"])
        self.assertFalse(docs)

    def test_codigo_antigo_da_mesma_raiz_nao_recebe_fatos_por_aproximacao(self):
        with patch.object(fontes, "_codigo_b3", return_value="123"), patch.object(fontes, "ler", return_value=(
                b'{"codeCVM":"123","issuingCompany":"TEST","status":"A","hasQuotation":"S",'
                b'"code":"TEST44","otherCodes":[{"code":"TEST44"},{"code":"TEST53"}]}')):
            fontes._papeis_b3.cache_clear()
            self.addCleanup(fontes._papeis_b3.cache_clear)
            self.assertEqual(fontes._papeis_b3("TEST"), {"TEST44.SA": "123", "TEST53.SA": "123"})

    def test_imprensa_preserva_segundo_emissor_e_identifica_codigo_minusculo(self):
        universo = {"PETR3.SA", "PETR4.SA", "KLBN11.SA", "SBSP3.SA"}
        self.assertEqual(canais4.entidades("Petrobras (petr4) e Klabin publicam balanços", universo),
                         ["KLBN11.SA", "PETR4.SA"])
        self.assertEqual(canais4.entidades("Sabesp apresenta resultados", universo), ["SBSP3.SA"])
