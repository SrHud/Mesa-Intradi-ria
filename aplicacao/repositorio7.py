"""Integração de leitura e escrita da Mesa V7, sem lógica de aprovação ou chamadas externas."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from itertools import batched
from pathlib import Path
import shutil
import sqlite3
from time import perf_counter

from armazenamento import banco, fluxo

RESERVA = 256 * 1024**2
_ERROS = (
    ImportError,
    KeyError,
    ValueError,
    TypeError,
    OSError,
    sqlite3.Error,
    RuntimeError,
    OverflowError,
    AttributeError,
    IndexError,
)


def _iso(us):
    return (banco.EPOCA + timedelta(microseconds=us)).isoformat().replace("+00:00", "Z")


def _parquet(raiz):
    pasta = raiz / "dados" / "arquivo"
    local = Path(__file__).resolve().parent / "dependencias"
    return {
        "disponivel": bool((local / "duckdb" / "__init__.py").is_file() or find_spec("duckdb")),
        "arquivos": sum(1 for _ in pasta.glob("*/manifesto.json")),
    }


def _resumo(c):
    campos = banco.resumo(c)
    cortes = []
    for r in c.execute("SELECT * FROM resumo ORDER BY fim_us DESC,id DESC LIMIT 8"):
        corte = {
            k: r[k] for k in ("id", "versao", "modo", "leituras", "teses", "votos", "finalistas")
        }
        corte["fim"] = _iso(r["fim_us"])
        cortes.append(corte)
    calibracao = []
    for r in c.execute("""SELECT c.versao,c.corte_id AS corte,r.fim_us,c.medidas,c.acertos,
                            c.pendentes,c.lacunas,c.dias,c.leituras
                     FROM rodadas r JOIN calibracao c ON c.corte_id=r.id
                     WHERE c.agente='mesa' AND c.versao=r.versao
                     ORDER BY r.fim_us DESC,r.id DESC LIMIT 8"""):
        d = dict(r)
        d["fim"] = _iso(d.pop("fim_us"))
        calibracao.append(d)
    return dict(campos, cortes=cortes, calibracao=calibracao)


def sincronizar(raiz, prof, eventos=(), corte_id=None):
    """O único escritor da mesa é chamado após registrar a rodada, ainda sob a trava local.

    Falha de fluxo não reverte o histórico confirmado. Um lote de eventos inteiro é
    validado dentro da sua própria transação para impedir persistência parcial.
    """
    inicio = perf_counter()
    raiz = Path(raiz)
    arquivo = raiz / "dados" / "mesa.sqlite"
    avisos = []
    retorno = dict(
        estado="indisponivel",
        avisos=avisos,
        cortes=[],
        calibracao=[],
        rodadas_novas=0,
        paginas_atualizadas=0,
        tamanho_mib=None,
        livre_gib=None,
        parquet=dict(disponivel=False, arquivos=0),
        fluxo={"negocios": 0, "ofertas_l1": 0, "duplicados": 0},
    )
    try:
        livre = shutil.disk_usage(raiz).free
        retorno["livre_gib"] = round(livre / 1024**3, 2)
        retorno["parquet"] = _parquet(raiz)
        if livre < RESERVA:
            avisos.append(
                "Reserva de 256 MiB atingida. Banco apenas para consulta, gravações suspensas."
            )
        else:
            try:
                retorno.update(
                    banco.sincronizar(
                        raiz, arquivo, professor=(prof or {}).get("professor6"), corte_id=corte_id
                    )
                )
            except _ERROS:
                avisos.append(
                    "Histórico não sincronizado. Confira o banco e as séries com a auditoria local."
                )
            if eventos:
                try:
                    with banco.abrir(arquivo) as c, banco.escrita(c):
                        totais = dict(retorno["fluxo"])
                        for lote in batched(eventos, 500):
                            if shutil.disk_usage(raiz).free < RESERVA:
                                raise OSError("Margem de disco atingida.")
                            for chave, n in fluxo.gravar_lote(c, lote).items():
                                totais[chave] += n
                    retorno["fluxo"] = totais
                except _ERROS:
                    avisos.append(
                        "O lote de negócios e ofertas não foi gravado. Confira a origem e os horários."
                    )
        with banco.abrir(arquivo, leitura=True, timeout=1) as c:
            c.execute("BEGIN")
            retorno.update(_resumo(c))
        retorno["tamanho_mib"] = round(arquivo.stat().st_size / 1024**2, 2)
        retorno["estado"] = "parcial" if avisos else "ok"
    except _ERROS:
        avisos.append("Banco local indisponível. Os totais históricos não foram consultados.")
    retorno["segundos"] = round(perf_counter() - inicio, 3)
    return retorno


def memoria(raiz, versao, simbolos, corte_datetime):
    """Somente leituras prévias do próprio agente, na mesma versão, sem buscar texto de terceiros."""
    if (
        not versao
        or not simbolos
        or not isinstance(corte_datetime, datetime)
        or corte_datetime.tzinfo is None
    ):
        return {}
    try:
        antes = banco.us(corte_datetime.astimezone(UTC).isoformat())
        ativos = sorted(set(simbolos))[:64]
        if not ativos:
            return {}
        resultado = defaultdict(lambda: defaultdict(list))
        with banco.abrir(Path(raiz) / "dados" / "mesa.sqlite", leitura=True, timeout=0.5) as c:
            c.execute("BEGIN")
            escore = {}
            for a in c.execute(
                """SELECT agente,medidas,acertos,dias FROM calibracao
               WHERE versao=? AND corte_id=(
                 SELECT c.corte_id FROM calibracao c JOIN rodadas r ON c.corte_id=r.id
                 WHERE c.versao=? AND c.agente='mesa' AND r.fim_us < ?
                 ORDER BY r.fim_us DESC, r.id DESC LIMIT 1) AND agente <> 'mesa'""",
                (versao, versao, antes),
            ):
                escore[a["agente"]] = {k: a[k] for k in ("medidas", "acertos", "dias")}
            tokens = ",".join("?" for _ in ativos)
            sql = f"""WITH recentes AS (
                       SELECT m.*,row_number() OVER (
                         PARTITION BY m.agente,m.simbolo ORDER BY m.disponivel_us DESC,m.rodada_id DESC
                       ) AS posicao FROM memoria m WHERE versao=? AND disponivel_us<?
                       AND simbolo IN ({tokens}))
                     SELECT * FROM recentes WHERE posicao<=2 ORDER BY posicao"""
            for r in c.execute(sql, (versao, antes, *ativos)):
                autor = r["agente"]
                if autor not in banco.AUTORES:
                    continue
                item = {
                    k: str(r[k] or "")[:120]
                    for k in (
                        "rodada_id",
                        "direcao",
                        "motivo",
                        "confianca",
                        "observado",
                        "limite",
                        "invalida",
                        "reavaliar",
                    )
                }
                item.update(
                    versao=versao, fim=_iso(r["disponivel_us"]), disponivel_us=r["disponivel_us"]
                )
                if autor in escore:
                    item["calibracao"] = escore[autor]
                resultado[autor][r["simbolo"]].append(item)
        return {a: dict(ss) for a, ss in resultado.items()}
    except _ERROS:
        # A falta de memória nunca autoriza uma tese nem uma troca de versão.
        return {}
