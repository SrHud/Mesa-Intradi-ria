"""Destino opcional de cópias e exportações. Nunca redireciona os bancos de trabalho."""

from importlib.util import find_spec
import logging
import os
from pathlib import Path
import shutil
import sqlite3

CHAVE = "MESA_ARQUIVO_FRIO"
RESERVA = 256 * 1024**2
LOCAIS = {"copias": Path("copias"), "arquivo": Path("dados") / "arquivo"}
_LOG = logging.getLogger(__name__)
_AVISO = "O arquivo externo está indisponível. A mesa usa a pasta local de reserva."


def raiz_do_banco(arquivo):
    pasta = Path(arquivo).parent
    return pasta.parent if pasta.name == "dados" else pasta


def _pasta_externa():
    texto = os.getenv(CHAVE, "").strip()
    if not texto:
        return None
    pasta = Path(texto)
    if not pasta.is_absolute() or pasta.drive.startswith("\\\\"):
        raise ValueError(f"Use uma pasta absoluta de um disco local em {CHAVE}.")
    return pasta


def _preparar(pasta, minimo):
    pasta.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(pasta).free < minimo:
        raise OSError("O destino não tem espaço para a operação e a margem de segurança.")


def gravar(raiz, tipo, operacao, minimo, *, erros=(OSError, sqlite3.OperationalError)):
    """Publica diretamente no destino. Falha de gravação permite nova tentativa no SSD.

    A função recebida cria o temporário na mesma pasta e só devolve o caminho
    depois de validar a cópia. Erros de integridade devem interromper a operação.
    """
    local = Path(raiz) / LOCAIS[tipo]
    try:
        destino = _pasta_externa()
    except ValueError as exc:
        _LOG.warning("%s Usando o destino local.", exc)
        destino = None
    if destino is not None and destino / tipo != local:
        try:
            pasta = destino / tipo
            _preparar(pasta, minimo)
            return operacao(pasta)
        except erros as exc:
            _LOG.warning(
                "Falha no destino de %s (%s). Nova tentativa na pasta local de reserva.",
                CHAVE,
                type(exc).__name__,
            )
    _preparar(local, minimo)
    return operacao(local)


def _livre(pasta):
    # O painel apenas consulta. Permitir uma pasta nova se o volume já existe.
    for p in (pasta, *pasta.parents):
        try:
            p.stat()
        except FileNotFoundError:
            continue
        if not p.is_dir():
            raise NotADirectoryError
        return shutil.disk_usage(p).free
    raise FileNotFoundError


def _contar(pasta, tipo):
    try:
        itens = list(pasta.iterdir())
    except FileNotFoundError:
        return 0
    if tipo == "copias":
        return sum(1 for p in itens if p.match("mesa-*.sqlite") and p.is_file())
    return sum(
        1 for p in itens if not p.name.startswith("preparo-") and (p / "manifesto.json").is_file()
    )


def indicadores(raiz):
    """Preserva o caminho privado e informa apenas o estado e os totais ao painel."""
    raiz = Path(raiz)
    local = Path(__file__).resolve().parents[1] / "dependencias" / "duckdb" / "__init__.py"
    externo = bool(os.getenv(CHAVE, "").strip())
    info = dict(
        disponivel=bool(local.is_file() or find_spec("duckdb")),
        arquivos=0,
        copias=0,
        externo=externo,
        acessivel=True,
        livre_gib=None,
        aviso="",
    )
    if externo:
        try:
            pasta = _pasta_externa()
            livre = _livre(pasta)
            if livre < RESERVA:
                raise OSError("Reserva atingida.")
            info.update(
                arquivos=_contar(pasta / "arquivo", "arquivo"),
                copias=_contar(pasta / "copias", "copias"),
                livre_gib=round(livre / 1024**3, 2),
            )
            return info
        except (OSError, ValueError):
            info.update(acessivel=False, aviso=_AVISO)
    try:
        info.update(
            arquivos=_contar(raiz / LOCAIS["arquivo"], "arquivo"),
            copias=_contar(raiz / LOCAIS["copias"], "copias"),
            livre_gib=round(_livre(raiz) / 1024**3, 2),
        )
    except (OSError, ValueError):
        info.update(
            acessivel=False, aviso="Não foi possível consultar o destino das cópias locais."
        )
    return info
