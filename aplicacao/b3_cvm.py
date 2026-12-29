"""Catálogo público da CVM para relacionar documentos ao papel exato da B3."""

import csv
import io
import re
import zipfile
from datetime import date, timedelta
from threading import Lock
from urllib.error import HTTPError

from motor import BR


# O portal declara atualização semanal. O cache curto é local ao processo e
# nunca promove uma leitura armazenada a uma nova hora de consulta.
_arquivos = {}
_trava = Lock()


def arquivo(familia, ano, agora, ler):
    url = (f"https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{familia}/DADOS/"
           f"{familia.lower()}_cia_aberta_{ano}.zip")
    chave = (url, ler)
    with _trava:
        salvo = _arquivos.get(chave)
        if salvo and timedelta(0) <= agora - salvo[1] < timedelta(minutes=30):
            return salvo
    dados = ler(url, 12_000_000)
    if not zipfile.is_zipfile(io.BytesIO(dados)):
        raise ValueError("Arquivo CVM inválido")
    with _trava:
        if chave not in _arquivos and len(_arquivos) >= 6:
            del _arquivos[next(iter(_arquivos))]
        _arquivos[chave] = (dados, agora)
    return dados, agora


def linhas(pacote, nome):
    if pacote.getinfo(nome).file_size > 75_000_000:
        raise ValueError("Tabela CVM acima do limite")
    with io.TextIOWrapper(pacote.open(nome), encoding="latin-1", newline="") as stream:
        yield from csv.DictReader(stream, delimiter=";")


def _formularios(ano, hoje, pacote):
    # Escolha a versão mais recente já entregue de cada emissor. Como DT_RECEB
    # só traz a data, um cadastro entregue no próprio dia aguarda o dia seguinte.
    recentes = {}
    for row in linhas(pacote, f"fca_cia_aberta_{ano}.csv"):
        codigo = row["CD_CVM"].lstrip("0")
        try:
            entrega = date.fromisoformat(row["DT_RECEB"]).isoformat()
            referencia = date.fromisoformat(row["DT_REFER"]).isoformat()
        except ValueError:
            continue
        if not codigo.isdigit() or entrega >= hoje or referencia > hoje:
            continue
        if not row["VERSAO"].isdigit() or not row["ID_DOC"].isdigit():
            continue
        registro = (row["DT_REFER"], int(row["VERSAO"]), row["DT_RECEB"], int(row["ID_DOC"]))
        if codigo not in recentes or registro > recentes[codigo]:
            recentes[codigo] = registro
    documentos = {str(d[-1]): codigo for codigo, d in recentes.items()}
    ativos = {
        r["ID_Documento"]: documentos[r["ID_Documento"]]
        for r in linhas(pacote, f"fca_cia_aberta_geral_{ano}.csv")
        if r["ID_Documento"] in documentos and r["Situacao_Registro_CVM"] == "Ativo"
        and r["Codigo_CVM"].lstrip("0") == documentos[r["ID_Documento"]]
    }
    por_emissor = {codigo: set() for codigo in recentes}
    for r in linhas(pacote, f"fca_cia_aberta_valor_mobiliario_{ano}.csv"):
        codigo = ativos.get(r["ID_Documento"])
        ticker = r["Codigo_Negociacao"].strip().upper()
        if (not codigo or not re.fullmatch(r"[A-Z0-9]{4}[0-9]{1,2}", ticker)
                or r["Sigla_Entidade_Administradora"] != "B3" or r["Mercado"] != "Bolsa"):
            continue
        if any(r[k] and r[k] > hoje for k in ("Data_Inicio_Negociacao", "Data_Inicio_Listagem")):
            continue
        if any(r[k] and r[k] <= hoje for k in ("Data_Fim_Negociacao", "Data_Fim_Listagem")):
            continue
        por_emissor[codigo].add(ticker + ".SA")
    return por_emissor


def codigos_fca(agora, ler):
    hoje = agora.astimezone(BR).date()
    por_emissor = {}
    # Nos primeiros meses, muitos emissores ainda só têm o FCA do ano anterior.
    anos = [hoje.year - 1, hoje.year] if hoje.month <= 5 else [hoje.year]
    for ano in anos:
        try:
            dados, _ = arquivo("FCA", ano, agora, ler)
        except HTTPError as exc:
            if exc.code == 404 and ano == hoje.year and por_emissor:
                continue
            raise
        with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
            por_emissor.update(_formularios(ano, hoje.isoformat(), pacote))
    codigos = {}
    for codigo, papeis in por_emissor.items():
        for papel in papeis:
            codigos.setdefault(papel, set()).add(codigo)
    return {papel: next(iter(ids)) for papel, ids in codigos.items() if len(ids) == 1}
