"""Histórico operacional do iniciador, separado das carteiras e do histórico financeiro."""

import json
import os
import queue
import sqlite3
import threading
import uuid
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path


MODOS = {"publico", "demo", "xp"}
LIMITE = 2000  # por modo, somando todas as sessões


def pasta_padrao():
    configurada = os.getenv("MESA_LOG_DIR")
    return Path(configurada) if configurada else Path(__file__).resolve().parent / "dados" / "iniciador"


class Registro:
    def __init__(self, modo, pasta=None, sessao=None):
        if modo not in MODOS:
            raise ValueError("Modo de inicialização inválido.")
        self.modo = modo
        self.pasta = Path(pasta) if pasta is not None else pasta_padrao()
        self.banco = self.pasta / f"eventos-{modo}.sqlite"
        self.sessao = sessao or uuid.uuid4().hex
        self._sessao_explicita = sessao is not None

    def _linha(self, origem, mensagem, nivel):
        return (
            datetime.now().astimezone().isoformat(timespec="microseconds"),
            str(origem)[:48],
            " ".join(str(mensagem).split())[:400],
            nivel if nivel in {"info", "aviso", "erro"} else "info",
            self.sessao,
        )

    def _gravar(self, linhas):
        self.pasta.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.banco, timeout=1)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS eventos "
                "(id INTEGER PRIMARY KEY, hora TEXT, origem TEXT, mensagem TEXT, nivel TEXT, sessao TEXT)"
            )
            db.executemany(
                "INSERT INTO eventos (hora,origem,mensagem,nivel,sessao) VALUES (?,?,?,?,?)",
                linhas,
            )
            db.execute("DELETE FROM eventos WHERE id <= (SELECT max(id) FROM eventos) - ?", (LIMITE,))
        self._sessao_explicita = True

    def anotar(self, origem, mensagem, nivel="info"):
        """Escrita síncrona, adequada para mensagens do iniciador e ferramentas locais."""
        self._gravar([self._linha(origem, mensagem, nivel)])

    def ler(self, anteriores=False):
        """Sem sessão explícita, um leitor novo acompanha a sessão da última gravação."""
        if not self.banco.is_file():
            return []
        url = self.banco.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(url, uri=True, timeout=0.5)) as db:
            db.row_factory = sqlite3.Row
            # Um leitor pode chegar entre a criação do arquivo e o primeiro commit.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='eventos'").fetchone():
                return []
            filtro, parametros = "", ()
            if not anteriores:
                if self._sessao_explicita:
                    filtro, parametros = "WHERE sessao=?", (self.sessao,)
                else:
                    filtro = "WHERE sessao=(SELECT sessao FROM eventos ORDER BY id DESC LIMIT 1)"
            linhas = db.execute(
                f"SELECT hora,origem,mensagem,nivel,sessao FROM eventos {filtro} ORDER BY id",
                parametros,
            )
            return [dict(linha) for linha in linhas]

    def publicar_instancia(self, porta, raiz):
        identificacao = dict(
            pid=os.getpid(), modo=self.modo, porta=porta, raiz=str(Path(raiz).resolve()), sessao=self.sessao
        )
        pasta = self.pasta / "instancias"
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / f"{self.modo}-{os.getpid()}.json"
        temporario = arquivo.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            temporario.write_text(json.dumps(identificacao, ensure_ascii=False), encoding="utf-8")
            temporario.replace(arquivo)
        finally:
            temporario.unlink(missing_ok=True)
        return arquivo


class Gravador:
    """Recebe telemetria já resumida. Lentidão ou falha do disco não bloqueia a rodada."""

    def __init__(self, registro):
        self.registro = registro
        self._fila = queue.Queue(maxsize=512)
        self._sair = threading.Event()
        self._thread = threading.Thread(target=self._gravar, daemon=True, name="Mesa-log")
        self._thread.start()

    def anotar(self, origem, mensagem, nivel="info"):
        with suppress(queue.Full):
            self._fila.put_nowait(self.registro._linha(origem, mensagem, nivel))

    def _gravar(self):
        while not self._sair.is_set() or not self._fila.empty():
            try:
                lote = [self._fila.get(timeout=0.15)]
            except queue.Empty:
                continue
            with suppress(queue.Empty):
                while len(lote) < 128:
                    lote.append(self._fila.get_nowait())
            with suppress(OSError, sqlite3.Error):
                self.registro._gravar(lote)

    def encerrar(self):
        self._sair.set()
        self._thread.join(timeout=2)
