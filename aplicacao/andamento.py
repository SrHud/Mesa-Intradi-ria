"""Progresso ponderado por etapa e trabalho concluído, sem simular atividade."""

from collections import deque
from threading import RLock
from time import perf_counter

NOMES = dict(
    scout="Escoute",
    macro="Macro",
    noticias="Notícias",
    tecnico="Técnico",
    sentimento="Sentimento",
    risco="Risco",
    auditor="Auditor",
    advogado="Advogado",
    professor="Professor",
    quantitativo="Quantitativo",
)


class Andamento:
    def __init__(self, informar=None):
        self.inicio = perf_counter()
        self.eventos = deque(maxlen=180)
        self.tempos = {}
        self.n = 0
        self.informar = informar
        self.trava = RLock()
        self.fase = "Preparação"

    def __call__(self, n, texto, agente="", estado="", fase=""):
        with self.trava:
            self.n = max(self.n, min(100, int(n)))
            if fase:
                self.fase = fase
            ms = int((perf_counter() - self.inicio) * 1000)
            item = dict(n=self.n, t=str(texto)[:220], ms=ms, agente=agente, estado=estado)
            self.eventos.append(item)
            self.tempos.setdefault(str(self.n), ms / 1000)
            if self.informar:
                if hasattr(self.informar, "evento"):
                    self.informar.evento(item, self.fase)
                else:
                    self.informar(self.n, item["t"])
            else:
                print(f"{self.n:3}%  {item['t']}", flush=True)


def fracao(avisar, inicio, fim, prefixo):
    """Avisa quando muda o percentual ou termina um lote. Limita o volume da telemetria."""
    ultimo = -1

    def emitir(i, total, rotulo):
        nonlocal ultimo
        if total <= 0:
            return
        n = inicio + min(i, total) * (fim - inicio) // total
        if n > ultimo or i == total:
            ultimo = n
            avisar(n, f"{prefixo} · {i}/{total} · {str(rotulo)[:80]}")

    return emitir


def paralelo(avisar, inicio, fim, total):
    """Soma retornos reais. Uma sessão que falhou conta como encerrada e é sinalizada."""
    concluidos = 0
    ativos = {}
    trava = RLock()

    def evento(k, etapa, estado, politica=""):
        nonlocal concluidos
        with trava:
            simultaneos = ativos.setdefault(k, set())
            chave = (etapa, politica)
            if estado == "ativo":
                simultaneos.add(chave)
            else:
                simultaneos.discard(chave)
                concluidos += 1
            progresso = inicio + (fim - inicio) * min(concluidos, total) // max(1, total)
            rotulo = {"ativo": "em análise", "concluido": "concluído", "erro": "sem resposta válida"}[
                estado
            ]
            texto = f"{NOMES.get(k, k)} · {etapa}{politica} · {rotulo}"
            if simultaneos and estado == "concluido":
                estado = "ativo"
            avisar(progresso, texto, k, estado)

    return evento
