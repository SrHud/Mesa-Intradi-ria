"""Descoberta e abertura dos servidores da Mesa a partir do iniciador local."""

import errno
import http.client
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from registro_iniciador import pasta_padrao

BASE = Path(__file__).resolve().parent
MODOS = {"publico": "Mesa pública", "demo": "Carteira demo", "xp": "XP · Só leitura"}
LIMITE_INICIO = 60
OUTRA_ABERTURA = 75


def _indisponivel(modo, detalhe):
    return {"modo": modo, "online": False, "url": "", "detalhe": detalhe}


def _pid_encerrado(pid):
    """Descarta órfãos sem gastar um timeout de rede para cada reinício interrompido."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        abrir = kernel.OpenProcess
        abrir.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        abrir.restype = wintypes.HANDLE
        handle = abrir(0x00100000, False, pid)  # SYNCHRONIZE basta para consultar o estado.
        if not handle:
            return ctypes.get_last_error() == 87  # ERROR_INVALID_PARAMETER: PID inexistente.
        try:
            kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            return kernel.WaitForSingleObject(handle, 0) == 0  # processo finalizado
        finally:
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


def _consultar(arquivo, modo):
    """O arquivo aponta a porta. O próprio servidor precisa confirmar sua identidade."""
    with arquivo.open("rb") as fonte:
        declarado = json.loads(fonte.read(4097))
    if not isinstance(declarado, dict):
        return None
    raiz = declarado.get("raiz")
    porta = declarado.get("porta")
    pid = declarado.get("pid")
    sessao = declarado.get("sessao")
    if (
        not isinstance(raiz, str) or Path(raiz) != BASE or declarado.get("modo") != modo
        or type(pid) is not int or not 0 < pid <= 2**31 - 1 or arquivo.name != f"{modo}-{pid}.json"
        or type(porta) is not int or not 0 < porta < 65536
        or not isinstance(sessao, str) or not sessao
    ):
        return None
    if _pid_encerrado(pid):
        return None
    conexao = http.client.HTTPConnection("127.0.0.1", porta, timeout=0.6)
    try:
        conexao.request("GET", "/iniciador/status")
        resposta = conexao.getresponse()
        if resposta.status != 200:
            return None
        saude = json.loads(resposta.read(4097))
    finally:
        conexao.close()
    if (
        not isinstance(saude, dict) or saude.get("aplicacao") != "mesa-intradiaria-v8"
        or any(saude.get(k) != declarado[k] for k in ("pid", "modo", "porta", "sessao"))
        or type(saude.get("ocupado")) is not bool
    ):
        return None
    return {
        "modo": modo, "online": True, "url": f"http://127.0.0.1:{porta}/",
        "detalhe": f"Disponível na porta {porta}", "pid": pid, "sessao": sessao,
        "ocupado": saude["ocupado"], "fase": saude.get("fase", ""),
        "progresso": saude.get("progresso", 0),
    }


def verificar(modo):
    """Consulta somente instâncias registradas pela mesma instalação."""
    if modo not in MODOS:
        raise ValueError("Modo do iniciador desconhecido.")
    try:
        arquivos = list((pasta_padrao() / "instancias").glob(f"{modo}-*.json"))
    except OSError:
        return _indisponivel(modo, "Falha ao consultar a pasta de registros.")
    candidatos = []
    for arquivo in arquivos:
        try:
            candidatos.append((arquivo.stat().st_mtime_ns, arquivo))
        except OSError:
            continue
    for _, arquivo in sorted(candidatos, reverse=True):
        try:
            estado = _consultar(arquivo, modo)
            if estado:
                return estado
        except (OSError, ValueError, http.client.HTTPException, RecursionError):
            continue
    return _indisponivel(modo, "Aguardando abertura")


@contextmanager
def _reservar(modo):
    """O filho mantém a trava durante a vida do servidor, mesmo se a janela fechar."""
    pasta = pasta_padrao() / "instancias"
    pasta.mkdir(parents=True, exist_ok=True)
    with (pasta / f"{modo}.lock").open("a+b") as arq:
        arq.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(arq.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(arq, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            reservado = False
        else:
            reservado = True
        yield reservado


def _servir(modo):
    with _reservar(modo) as reservado:
        if not reservado:
            return OUTRA_ABERTURA
        if verificar(modo)["online"]:
            return 0
        from servidor import iniciar

        if modo == "demo":
            iniciar(None, abrir=False, somente_demo=True)
        else:
            from mesa import executar
            iniciar(executar, abrir=False)
    return 0


def abrir_servico(modo):
    estado = verificar(modo)
    if estado["online"]:
        return estado
    ambiente = os.environ.copy()
    # discos.cmd já configurou o arquivo frio no processo da janela.
    ambiente.update(MESA_MT5="1" if modo == "xp" else "0", MESA_MT5_IA="0")
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    try:
        filho = subprocess.Popen(
            [str(python), "-B", "-X", "utf8", str(BASE / "servicos_iniciador.py"), modo],
            cwd=BASE, env=ambiente, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return _indisponivel(modo, "Não foi possível abrir o Python da instalação.")
    limite = time.monotonic() + LIMITE_INICIO
    while time.monotonic() < limite:
        estado = verificar(modo)
        if estado["online"]:
            return estado
        codigo = filho.poll()
        if codigo == OUTRA_ABERTURA:
            # Outra janela já estava iniciando o modo. Se aquela partida também
            # terminou, libere o botão de nova tentativa sem esperar o prazo todo.
            try:
                with _reservar(modo) as livre:
                    if livre:
                        return _indisponivel(modo, "A outra abertura encerrou. Confira os registros e tente novamente.")
            except OSError:
                return _indisponivel(modo, "Falha de acesso à pasta de registros.")
        if codigo not in (None, 0, OUTRA_ABERTURA):
            mensagens = {
                2: "Falta um módulo da aplicação. Confira as dependências da instalação.",
                3: "Falha de acesso aos arquivos locais. Confira a pasta da Mesa e os registros.",
                4: "O painel não pôde ser preparado. Confira se há uma rodada em andamento.",
            }
            return _indisponivel(modo, mensagens.get(codigo, f"O servidor encerrou na abertura (código {codigo})."))
        time.sleep(0.2)
    return _indisponivel(modo, "O servidor ainda não confirmou a abertura. Use Verificar serviços.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in MODOS:
        sys.exit(1)
    try:
        sys.exit(_servir(sys.argv[1]))
    except ImportError:
        sys.exit(2)
    except OSError:
        sys.exit(3)
    except RuntimeError:
        sys.exit(4)
