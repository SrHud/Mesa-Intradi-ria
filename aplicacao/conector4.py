"""Ponte MCP da Apify, exclusiva de ações manuais. Não inicia um turno de IA.

Não registra as respostas dos serviços. O limite de itens se aplica à cobrança
por resultado e o teto em dólares se aplica à cobrança por evento. A cobrança
de infraestrutura depende das condições do serviço.
"""

import json
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from time import monotonic, sleep

import analistas

ATORES = {
    "apify": "harshmaur/reddit-scraper",
    "apify-reddit-lite": "trudax/reddit-scraper-lite",
    "apify-news": "one_dollar_store/google-news-articles-scraper",
    "apify-calendar": "superslowsloth/investingcom-calendar",
}
_MAX_ITENS = 20
_ESTADOS = {"RUNNING", "READY", "TIMING-OUT", "ABORTING"}
_FALHAS = (
    OSError, KeyError, AttributeError, TypeError, RuntimeError, OverflowError,
    RecursionError, ValueError, subprocess.SubprocessError,
)


class ErroConector(RuntimeError):
    """A mensagem é própria da mesa. Nunca inclui parâmetros nem respostas brutas."""

    def __init__(self, mensagem, run_id=None):
        self.run_id = run_id
        super().__init__(mensagem)


def _checar(servidor, actor):
    if not isinstance(servidor, str) or servidor not in ATORES or actor != ATORES[servidor]:
        raise ErroConector("Combinação de servidor e serviço não permitida.")


def _entrada(servidor, entrada):
    if type(entrada) is not dict:
        raise ErroConector("Parâmetros inválidos.")
    # O painel controla o recorte. A ponte não aceita integrações arbitrárias
    # ou autenticação no corpo da chamada, mesmo por invocação direta.
    for nome, valor in entrada.items():
        if not isinstance(nome, str) or re.search(
            r"mcp|password|secret|token|proxy|credential|cookie|webhook|apiKey|authorization|waitSecs",
            nome, re.I,
        ):
            raise ErroConector("Parâmetro indisponível neste conector.")
        if nome in {
            "aiAnalysis", "crawlCommentsPerPost", "searchComments", "searchCommunities",
            "startUrls", "subredditUrls", "searchUsers", "includeNSFW",
        } and valor:
            raise ErroConector("Enriquecimento ou coleta adicional fora do limite da mesa.")
        if type(valor) not in (str, int, bool) and not (
            type(valor) is list and all(type(v) in (str, int) for v in valor)
        ):
            raise ErroConector("Formato de parâmetro inválido.")
    dados = dict(entrada)
    if servidor != "apify-calendar":
        campo = {"apify": "searchTerms", "apify-reddit-lite": "searches", "apify-news": "queries"}[servidor]
        termos = dados.get(campo)
        if (
            not isinstance(termos, list) or len(termos) != 1 or not isinstance(termos[0], str)
            or not termos[0].strip() or len(termos[0]) > 100 or "://" in termos[0]
        ):
            raise ErroConector("Uma busca pública por consulta.")
    principal = "maxPostsCount" if servidor == "apify" else "maxItems"
    limites = [principal]
    if servidor == "apify-reddit-lite":
        limites.append("maxPostCount")
    if servidor == "apify-news":
        limites.append("maxItemsPerQuery")
    dados.setdefault(principal, _MAX_ITENS)
    for nome in limites:
        valor = dados.setdefault(nome, dados[principal])
        minimo = 10 if servidor == "apify-news" and nome == "maxItems" else 1
        if type(valor) is not int or not minimo <= valor <= _MAX_ITENS:
            raise ErroConector("Quantidade fora do limite do serviço ou acima de 20 itens.")
    if len(json.dumps(dados)) > 12_000:
        raise ErroConector("Entrada muito grande para uma consulta da mesa.")
    return dados


def _rpc(proc, numero, metodo, params):
    msg = dict(jsonrpc="2.0", method=metodo, params=params)
    if numero is not None:
        msg["id"] = numero
    proc.stdin.write((json.dumps(msg) + "\n").encode())
    proc.stdin.flush()
    if numero is None:
        return {}
    while True:
        linha = proc.stdout.readline(8_000_001)
        if not linha or len(linha) > 8_000_000:
            raise ErroConector("Sessão MCP encerrada, sem resposta completa ou fora do prazo.")
        resp = json.loads(linha)
        if "method" in resp:
            if "id" in resp:
                # Não aceitar, ignorar ou simular uma solicitação de autorização.
                raise ErroConector("O Codex solicitou uma interação adicional. Confira o acesso MCP.")
            continue
        if resp.get("id") != numero:
            continue
        if "error" in resp or not isinstance(resp.get("result"), dict):
            raise ErroConector("Falha na comunicação com o MCP. Confira a conexão da Apify no Codex.")
        return resp["result"]


def _conteudo(resposta):
    if resposta.get("isError"):
        raise ErroConector("A Apify recusou a consulta. Confira o acesso, os filtros e o saldo.")
    obj = resposta.get("structuredContent")
    if obj is None:
        blocos = [e["text"] for e in resposta.get("content", []) if e.get("type") == "text"]
        if len(blocos) == 1:
            obj = json.loads(blocos[0])
    if not isinstance(obj, dict):
        raise ErroConector("A Apify não devolveu dados estruturados válidos.")
    return obj


@contextmanager
def _sessao(servidor):
    proc = subprocess.Popen(
        [analistas.localizar(), "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=analistas.ambiente(),
        creationflags=analistas.FLAGS,
    )
    prazo = Timer(155, proc.kill)
    prazo.daemon = True
    prazo.start()
    try:
        _rpc(proc, 1, "initialize", dict(
            clientInfo=dict(name="mesa_apify", title="Mesa intradiária", version="4.0")
        ))
        _rpc(proc, None, "initialized", {})
        pasta = str(Path(__file__).resolve().parent)
        sessao = _rpc(proc, 2, "thread/start", dict(
            ephemeral=True, sandbox="read-only", cwd=pasta,
        ))["thread"]["id"]
        estado = _rpc(proc, 3, "mcpServerStatus/list", dict(
            detail="toolsAndAuthOnly", serverName=servidor, threadId=sessao,
        ))
        registro = next((s for s in estado["data"] if s["name"] == servidor), {})
        if registro.get("authStatus") not in ("oAuth", "bearerToken"):
            raise ErroConector(f"Conecte o servidor {servidor} da Apify ao Codex.")
        ferramentas = registro.get("tools", {})
        seq = 3

        def chamar(nome, argumentos):
            nonlocal seq
            if nome not in {"call-actor", "get-actor-run", "get-dataset-items", "fetch-actor-details"}:
                raise ErroConector("Ferramenta fora do escopo da mesa.")
            if nome not in ferramentas:
                raise ErroConector("Servidor sem a ferramenta MCP necessária.")
            if nome == "call-actor":
                esquema = ferramentas[nome]["inputSchema"]["properties"]
                opcoes = esquema.get("callOptions", {}).get("properties", {})
                if not {"maxItems", "maxTotalChargeUsd", "timeout"} <= opcoes.keys():
                    raise ErroConector("Esta versão da Apify não oferece os limites da mesa.")
            seq += 1
            return _conteudo(_rpc(proc, seq, "mcpServer/tool/call", dict(
                threadId=sessao, server=servidor, tool=nome, arguments=argumentos,
            )))

        yield chamar
    finally:
        prazo.cancel()
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=4)
        finally:
            proc.stdin.close()
            proc.stdout.close()


def verificar(servidor, actor):
    """Consulta somente a identidade do serviço, sem iniciar uma execução."""
    _checar(servidor, actor)
    try:
        with _sessao(servidor) as chamar:
            resp = chamar("fetch-actor-details", dict(actor=actor, output={"metadata": True}))
            if resp["actorInfo"]["fullName"] != actor:
                raise ErroConector("Identidade do serviço divergente.")
            return True
    except ErroConector:
        raise
    except _FALHAS:
        raise ErroConector("Não foi possível verificar o conector da Apify.") from None


def _aguardar(chamar, registro, run_id, actor):
    prazo = monotonic() + 82
    for consulta in range(4):
        if registro["runId"] != run_id or registro.get("actorName", actor) != actor:
            raise ErroConector("O serviço mudou a identificação da execução.")
        estado = registro["status"]
        if estado == "SUCCEEDED":
            return
        if estado not in _ESTADOS:
            raise ErroConector("O serviço terminou sem sucesso.")
        espera = min(40, int(prazo - monotonic()))
        if consulta == 3 or espera < 1:
            break
        sleep(0.4)
        registro = chamar("get-actor-run", dict(runId=run_id, waitSecs=espera))
    raise ErroConector("Execução ainda sem confirmação de término.")


def executar(servidor: str, actor: str, entrada: dict) -> tuple[list[dict], str]:
    """Dispara uma única vez. Em caso de dúvida, só orientar a consulta ao Console."""
    _checar(servidor, actor)
    dados = _entrada(servidor, entrada)
    iniciado, run_id = False, None
    try:
        with _sessao(servidor) as chamar:
            iniciado = True
            # Nunca repetir esta operação, nem em caso de resposta perdida.
            registro = chamar("call-actor", dict(
                actor=actor, input=dados, waitSecs=40,
                callOptions=dict(timeout=100, maxItems=_MAX_ITENS, maxTotalChargeUsd=0.10),
            ))
            if not re.fullmatch(r"[A-Za-z0-9]{1,17}", registro["runId"]):
                raise ErroConector("Resposta sem identificação válida de execução.")
            run_id = registro["runId"]
            _aguardar(chamar, registro, run_id, actor)
            pagina = chamar("get-dataset-items", dict(runId=run_id, clean=True, limit=_MAX_ITENS))
            itens = pagina["items"]
            if (
                not isinstance(itens, list)
                or len(itens) > _MAX_ITENS
                or not all(isinstance(item, dict) for item in itens)
                or pagina.get("offset", 0) != 0
                or pagina.get("itemCount", len(itens)) != len(itens)
            ):
                raise ErroConector("A página de resultados é inválida ou incompleta.")
            return itens, run_id
    except _FALHAS as exc:
        aviso = str(exc) if isinstance(exc, ErroConector) else "Falha ao ler a resposta do conector."
        if iniciado:
            aviso += " Verifique a execução no Console da Apify antes de repetir."
        raise ErroConector(aviso, run_id) from None
