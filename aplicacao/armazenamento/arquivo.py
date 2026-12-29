"""Arquivo Parquet opcional. Nunca reduz, remove ou altera os dados da mesa."""

from contextlib import closing
import csv
from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from . import banco, frio

TABELAS = ("velas", "negocios", "ofertas_l1")
RESERVA = 256 * 1024**2


def _biblioteca():
    pacotes = banco.MESA / "dependencias"
    if pacotes.is_dir() and str(pacotes) not in sys.path:
        sys.path.insert(0, str(pacotes))
    import duckdb

    return duckdb


def _duckdb():
    return _biblioteca().connect(
        ":memory:",
        config={
            "autoinstall_known_extensions": "false",
            "autoload_known_extensions": "false",
            "threads": 2,
            "memory_limit": "256MB",
        },
    )


def _exportar_tabela(c, db, pasta, nome):
    tipos = {"REAL": "DOUBLE", "INTEGER": "BIGINT", "TEXT": "VARCHAR"}
    colunas = {
        linha["name"]: tipos[linha["type"]] for linha in c.execute(f"PRAGMA table_info({nome})")
    }
    campos = ", ".join(f'"{k}"::{v} AS "{k}"' for k, v in colunas.items())
    destino = pasta / (nome + ".parquet")
    arq = pasta / (nome + ".csv")
    n = 0
    # O CSV vive somente no diretório temporário e mantém os inteiros de 64 bits
    # como texto até a conversão explícita. Não há dependência de pandas ou Arrow.
    with arq.open("w", newline="", encoding="utf8") as f:
        saida = csv.writer(f)
        saida.writerow(colunas)
        for linha in c.execute(f"SELECT * FROM {nome}"):
            saida.writerow(linha)
            n += 1
            if n % 10000 == 0 and shutil.disk_usage(pasta).free < RESERVA:
                raise OSError("Espaço insuficiente durante a conversão.")
    if not n:
        arq.unlink()
        return {"linhas": 0}
    texto = "{" + ",".join("'" + k + "':'VARCHAR'" for k in colunas) + "}"
    db.execute(
        f"""COPY (SELECT {campos} FROM read_csv(?,header=true,delim=',',all_varchar=true,
               auto_detect=false,columns={texto})) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)""",
        [str(arq), str(destino)],
    )
    arq.unlink()
    tempo = "abertura_s" if nome == "velas" else "fonte_us"
    consulta = f"SELECT count(*),min({tempo}),max({tempo}) FROM "
    original = tuple(c.execute(consulta + nome).fetchone())
    exportado = db.execute(consulta + "read_parquet(?)", [str(destino)]).fetchone()
    if original != exportado or original[0] != n:
        raise ValueError("A contagem ou o intervalo de datas diverge da origem.")
    return dict(
        linhas=n,
        arquivo=destino.name,
        bytes=destino.stat().st_size,
        sha256=banco.assinatura(destino),
        campo_tempo=tempo,
        de=original[1],
        ate=original[2],
    )


def _estatistica(db, arq):
    """Atividade e amplitude dos períodos de cada ativo e fonte, excluindo conflitos."""
    return [
        dict(
            zip(
                (
                    "simbolo",
                    "origem",
                    "passo_s",
                    "velas",
                    "amplitude_mediana_pct",
                    "amplitude_p95_pct",
                ),
                linha,
                strict=True,
            )
        )
        for linha in db.execute(
            """SELECT simbolo,origem,passo_s,count(*) AS n,
        round(median(100*(h-l)/o),6),round(quantile_cont(100*(h-l)/o,0.95),6)
        FROM read_parquet(?) WHERE conflito=0 AND o>0
        GROUP BY simbolo,origem,passo_s ORDER BY n DESC,simbolo,origem,passo_s""",
            [str(arq)],
        ).fetchall()
    ]


def exportar(raiz=banco.MESA):
    raiz = Path(raiz)
    origem = raiz / "dados" / "mesa.sqlite"
    return frio.gravar(
        raiz,
        "arquivo",
        lambda alvo: _exportar(origem, alvo),
        RESERVA + 2 * origem.stat().st_size,
        erros=(OSError, _biblioteca().IOException),
    )


def _exportar(origem, alvo):
    with closing(_duckdb()) as db, banco.abrir(origem, leitura=True) as c:
        with tempfile.TemporaryDirectory(prefix="preparo-", dir=alvo) as tmp:
            pasta = Path(tmp) / "retrato"
            pasta.mkdir()
            c.execute("BEGIN")
            agora = datetime.now(UTC)
            blocos = {t: _exportar_tabela(c, db, pasta, t) for t in TABELAS}
            c.rollback()
            if not any(t["linhas"] for t in blocos.values()):
                raise ValueError("Sem velas, negócios ou ofertas para exportar.")
            amostras = (
                _estatistica(db, pasta / "velas.parquet") if blocos["velas"]["linhas"] else []
            )
            manifesto = dict(
                esquema=banco.ESQUEMA,
                inicio=agora.isoformat(),
                tabelas=blocos,
                estatistica=amostras,
                metodo="Amplitude percentual de cada vela válida em relação à abertura. "
                "Mediana e percentil 95 por ativo, origem e intervalo. Sem previsão de resultado.",
            )
            (pasta / "manifesto.json").write_text(
                json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf8"
            )
            # Fechar os leitores antes de publicar o diretório no Windows.
            db.close()
            final = alvo / agora.strftime("%Y%m%d-%H%M%S-%fZ")
            pasta.rename(final)
    return final


def main():
    try:
        pasta = exportar()
        resumo = json.loads((pasta / "manifesto.json").read_bytes())
        print("Arquivo concluído e conferido em", pasta)
        for tabela, medida in resumo["tabelas"].items():
            print(tabela, medida["linhas"], "linhas")
        print(resumo["metodo"])
        for item in resumo["estatistica"][:6]:
            print(
                item["simbolo"],
                item["passo_s"],
                "s ·",
                item["velas"],
                "velas ·",
                item["amplitude_mediana_pct"],
                "% mediana ·",
                item["amplitude_p95_pct"],
                "% p95",
            )
        return 0
    except ImportError:
        print("O módulo local DuckDB está indisponível. O SQLite permanece acessível.")
    except (ValueError, sqlite3.Error, OSError, RuntimeError) as exc:
        print("Exportação interrompida.", exc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
