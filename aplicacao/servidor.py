"""Interface de uso manual. Escuta só no loopback e não expõe arquivos da máquina."""

import gzip
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import webbrowser
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, time

from motor import BASE
from painel import renderizar
from registro_iniciador import Gravador, Registro


def diagnosticar_xp():
    """Processo efêmero. A consulta não muda o provedor de uma rodada pública."""
    try:
        resultado = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(BASE / "diagnostico7.py")],
            cwd=BASE,
            timeout=35,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        texto = resultado.stdout.decode("utf8", errors="replace").strip()
        if resultado.returncode in (0, 1, 2) and texto:
            return dict(ok=resultado.returncode == 0, mensagem=texto[:1800])
    except (subprocess.TimeoutExpired, OSError):
        pass
    return dict(
        ok=False, mensagem="O terminal não respondeu. Confira o MT5 para Windows e a conexão da XP."
    )


def amostra_demo():
    """Consulta subprocesso local de demonstração, sem tocar no processo das rodadas."""
    try:
        ret = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(BASE / "demo7.py")],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=40,
            cwd=BASE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        dados = json.loads(ret.stdout)
        if isinstance(dados, dict) and type(dados.get("ok")) is bool:
            json.dumps(dados, allow_nan=False)
            return dados
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return dict(
        ok=False,
        mensagem="Sem resposta da conta demo. Abra o MT5 no Windows, conecte-se à demonstração e tente novamente.",
    )


def ultima_gravacao():
    pasta = BASE / "historico"
    cache = pasta / "treinamento.cache"
    try:
        return (
            max((a.name for a in pasta.glob("*.json")), default=""),
            cache.stat().st_mtime_ns if cache.exists() else 0,
        )
    except OSError:
        return None


def _erro_coleta(coleta_id, amplo):
    """Verificação prévia. O executor confere de novo sob a trava da rodada."""
    if not isinstance(coleta_id, str) or not re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", coleta_id):
        return "Identificador de coleta inválido."
    import continuacao8

    try:
        origem = continuacao8.validar_coleta(coleta_id)
    except (ValueError, OSError, TypeError, RuntimeError):
        return "Coleta indisponível ou inválida. Escolha uma coleta salva no histórico."
    if not isinstance(origem, dict):
        return "Não foi possível verificar a coleta selecionada."
    if origem.get("amplo") is not amplo:
        return "O universo precisa ser o mesmo da coleta selecionada."
    if not origem.get("simbolos"):
        return "A coleta não tem ativos disponíveis para análise com dados públicos."
    return ""


def criar(executar, porta=0, observar=None, *, somente_demo=False, gravador=None):
    from demonstracao import servico_demo

    def anotar(origem, mensagem, nivel="info"):
        if gravador is not None:
            gravador.anotar(origem, mensagem, nivel)

    def etapa_demo(n, texto):
        anotar("Demo MT5", f"{n}% · {texto}")

    controle_demo = servico_demo.Controle(ao_avancar=etapa_demo)
    token = secrets.token_urlsafe(32)
    trava = threading.Lock()
    estado = dict(
        ocupado=False,
        progresso=0,
        mensagem="",
        erro="",
        geracao=0,
        eventos=[],
        agentes={},
        modo="",
        inicio_ms=0,
        fase="",
        amplo=False,
        laboratorio=False,
    )

    def empacotar(h, p, geracao):
        dados = renderizar(h, p, token=token).replace("__GERACAO__", str(geracao)).encode()
        # Uma única representação fica residente entre consultas. A descompressão
        # é transitória e só atende clientes sem suporte a gzip.
        return gzip.compress(dados, compresslevel=3, mtime=0)

    if somente_demo:
        observar = None
    visto = observar() if observar else None
    inicio = ([], {"somenteDemo7": True}) if somente_demo else executar("painel")
    pagina = [empacotar(*inicio, 0)]
    del inicio
    proxima_consulta = 0.0

    def conferir_historico():
        """Outra janela pode ter gravado uma rodada. Reler sem abrir sessões de IA."""
        nonlocal visto, proxima_consulta
        if not observar:
            return
        with trava:
            agora = monotonic()
            if estado["ocupado"] or consulta_ativa.locked() or proxima_consulta > agora:
                return
            proxima_consulta = agora + 2
            atual = observar()
            if atual is None or atual == visto:
                return
            # Nenhum POST pode iniciar nesta instância durante a troca de geração.
            # Se outra instância mantiver o arquivo bloqueado, tente na próxima leitura.
            try:
                h, p = executar("painel", progresso=lambda *args: None)
                geracao = estado["geracao"] + 1
                nova = empacotar(h, p, geracao)
            except (RuntimeError, OSError, ValueError):
                return
            visto = atual
            pagina[0] = nova
            estado.update(
                geracao=geracao,
                modo="",
                erro="",
                progresso=100,
                mensagem="Histórico atualizado",
                eventos=[],
                agentes={},
            )

    def enviar_evento(item, fase):
        with trava:
            n = min(99, item["n"])
            estado.update(progresso=n, mensagem=item["t"], fase=fase)
            estado["eventos"] = [*estado["eventos"][-59:], dict(item, n=n)]
            if item["agente"]:
                estado["agentes"][item["agente"]] = dict(estado=item["estado"], mensagem=item["t"])
        # Apenas a telemetria pública de Andamento. Pareceres e dados de conta
        # não fazem parte do registro operacional.
        if item["n"] < 100:
            origem = "Agentes" if item["agente"] else "Rodada"
            if not item["agente"] and item["t"].startswith(("Cotações ·", "Fontes ·", "Séries ·")):
                origem = "Fontes"
            anotar(origem, f"{n}% · {item['t']}", "erro" if item["estado"] == "erro" else "info")

    def progresso(n, t):
        enviar_evento(
            dict(n=n, t=t, ms=int(time() * 1000) - estado["inicio_ms"], agente="", estado=""),
            estado["fase"],
        )

    progresso.evento = enviar_evento

    def tarefa(modo, amplo, laboratorio, coleta_id):
        nonlocal visto
        try:
            if coleta_id is not None:
                import continuacao8

                h, p = continuacao8.executar_publica(
                    coleta_id, amplo, progresso, laboratorio=laboratorio
                )
            else:
                h, p = executar(
                    modo, amplo, progresso=progresso, **({"laboratorio": True} if laboratorio else {})
                )
            geracao = estado["geracao"] + 1
            nova = empacotar(h, p, geracao)
            with trava:
                pagina[0] = nova
                if observar:
                    marca = observar()
                    if marca and (not h or marca[0] == h[-1].get("id", "") + ".json"):
                        visto = marca
                estado.update(
                    geracao=geracao,
                    progresso=100,
                    ocupado=False,
                    fase="Concluído",
                    mensagem="Painel atualizado",
                )
                estado["eventos"] = [
                    *estado["eventos"][-59:],
                    dict(
                        n=100,
                        t="Painel atualizado",
                        ms=int(time() * 1000) - estado["inicio_ms"],
                        agente="",
                        estado="concluido",
                    ),
                ]
            anotar("Rodada", "100% · Painel atualizado")
        except Exception as exc:
            anotar("Rodada", f"Rodada interrompida ({type(exc).__name__}). Consulte o aviso no painel.", "erro")
            print(f"Falha na rodada · {exc}", flush=True)
            with trava:
                motivo = (
                    str(exc)[:270]
                    if isinstance(exc, (ValueError, RuntimeError))
                    else "Verifique o console local e tente novamente."
                )
                estado.update(
                    erro=f"Rodada não concluída. {motivo}", ocupado=False, fase="Interrompido"
                )

    # A prévia autoriza um único pedido manual por dois minutos.
    previas = {}
    consulta_ativa = threading.Lock()

    class Local(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(8)

        def log_message(self, *args):
            return

        def permitido(self, protegido=False):
            host = f"127.0.0.1:{self.server.server_port}"
            origem = self.headers.get("Origin")
            return (
                self.headers.get("Host") == host
                and (origem is None or origem == "http://" + host)
                and self.headers.get("Sec-Fetch-Site", "none") in {"same-origin", "none"}
                and (
                    not protegido
                    or secrets.compare_digest(
                        self.headers.get("X-Mesa", "").encode("utf8"), token.encode()
                    )
                )
            )

        def enviar(self, status, conteudo=b"", tipo="application/json", compactado=False):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            if compactado:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(conteudo)))
            self.end_headers()
            try:
                self.wfile.write(conteudo)
            except (ConnectionError, TimeoutError):
                pass

        def preferencias_b3(self, gravar=False):
            if somente_demo or not self.permitido(True):
                return self.enviar(403)
            import acompanhamento_b3

            pedido = None
            try:
                if gravar:
                    n = int(self.headers.get("Content-Length", 0))
                    if not 0 < n <= 200 or self.headers.get_content_type() != "application/json":
                        return self.enviar(400)
                    pedido = json.loads(self.rfile.read(n))
                    if not isinstance(pedido, dict):
                        return self.enviar(400)
                simbolos = acompanhamento_b3.consultar(BASE / "dados" / "preferencias_b3.sqlite", pedido)
            except (ValueError, TimeoutError, TypeError):
                return self.enviar(400)
            except (OSError, sqlite3.Error):
                return self.enviar(503)
            return self.enviar(200, json.dumps({"simbolos": simbolos, "disponiveis": sorted(acompanhamento_b3.UNIVERSO)}).encode())

        def do_GET(self):
            if self.path == "/b3/acompanhadas":
                return self.preferencias_b3()
            if not self.permitido(self.path in ("/estado", "/demo-estado")):
                return self.enviar(403)
            if self.path == "/iniciador/status" and gravador is not None:
                # A verificação local não prolonga o prazo de inatividade do servidor.
                with trava:
                    demo = controle_demo.atividade()
                    consulta = consulta_ativa.locked()
                    ocupado = bool(estado["ocupado"] or consulta)
                    fase = estado["fase"]
                    porcentagem = estado["progresso"]
                    if demo["ocupado"]:
                        porcentagem, fase = demo["progresso"], "Carteira demo"
                    elif consulta:
                        porcentagem, fase = 0, "Consulta local"
                out = dict(
                    aplicacao="mesa-intradiaria-v8",
                    pid=os.getpid(),
                    porta=self.server.server_port,
                    modo=gravador.registro.modo,
                    sessao=gravador.registro.sessao,
                    ocupado=ocupado,
                    progresso=porcentagem,
                    fase=fase,
                )
                return self.enviar(200, json.dumps(out).encode())
            if self.path == "/":
                usar_gzip = "gzip" in (
                    x.strip() for x in self.headers.get("Accept-Encoding", "").lower().split(",")
                )
                comprimida = pagina[0]
                dados = comprimida if usar_gzip else gzip.decompress(comprimida)
                return self.enviar(200, dados, "text/html", usar_gzip)
            if self.path == "/exemplo":
                return self.enviar(200, (BASE / "Exemplo.html").read_bytes(), "text/html")
            if self.path == "/demo-estado":
                self.server.ultima_consulta = monotonic()
                return self.enviar(
                    200, json.dumps(controle_demo.consultar(), allow_nan=False).encode()
                )
            if self.path == "/estado":
                self.server.ultima_consulta = monotonic()
                conferir_historico()
                with trava:
                    out = json.dumps(estado).encode()
                return self.enviar(200, out)
            self.enviar(204 if self.path == "/favicon.ico" else 404)

        def apify(self):
            self.server.ultima_consulta = monotonic()
            import apify4

            def resposta(codigo, **obj):
                self.enviar(codigo, json.dumps(obj, ensure_ascii=False).encode())

            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 1 <= n <= 1024 or self.headers.get_content_type() != "application/json":
                    raise ValueError
                pedido = json.loads(self.rfile.read(n))
                if not isinstance(pedido, dict):
                    raise ValueError
                if set(pedido) == {"tipo", "simbolo"}:
                    tipo, simbolo = pedido["tipo"], pedido["simbolo"]
                    entrada = apify4.consulta(tipo, simbolo)
                    chave = secrets.token_urlsafe(24)
                    with trava:
                        previas.clear()
                        previas[chave] = (tipo, simbolo, monotonic() + 120)
                    return resposta(200, chave=chave, ator=apify4.ATORES[tipo][1], entrada=entrada)
                if (
                    set(pedido) != {"chave", "autorizar"}
                    or pedido["autorizar"] is not True
                    or not isinstance(pedido["chave"], str)
                ):
                    raise ValueError
                with trava:
                    selecao = previas.pop(pedido["chave"], None)
                    if not selecao or selecao[2] < monotonic():
                        return resposta(
                            409, erro="Prévia vencida ou já utilizada. Revise os parâmetros."
                        )
                    if estado["ocupado"] or not consulta_ativa.acquire(False):
                        return resposta(409, erro="Aguarde a consulta em andamento.")
                tipo, simbolo, _ = selecao
            except (ValueError, TypeError, KeyError, TimeoutError):
                return resposta(400, erro="Solicitação inválida.")
            try:
                anotar("Fontes", "Iniciando a consulta solicitada na Apify.")
                resultado = apify4.executar(tipo, simbolo)
            except Exception as exc:
                from conector4 import ErroConector

                motivo = (
                    str(exc)[:230]
                    if isinstance(exc, ErroConector)
                    else "Falha no processamento da consulta."
                )
                anotar("Fontes", "A consulta à Apify falhou. Veja o aviso no painel.", "erro")
                return resposta(
                    502, erro=motivo + " Confira a execução na Apify antes de tentar novamente."
                )
            finally:
                consulta_ativa.release()
            anotar("Fontes", "Consulta à Apify concluída.")
            return resposta(200, **resultado)

        def diagnostico_xp(self):
            if (
                self.headers.get("Content-Length") != "2"
                or self.headers.get_content_type() != "application/json"
            ):
                return self.enviar(400)
            try:
                if self.rfile.read(2) != b"{}":
                    return self.enviar(400)
            except (TimeoutError, OSError):
                return self.enviar(400)
            with trava:
                if estado["ocupado"] or not consulta_ativa.acquire(False):
                    return self.enviar(409)
            try:
                demo = self.path == "/demo-mt5"
                origem = "Demo MT5" if demo else "XP"
                anotar(origem, "Verificando a conexão do terminal.")
                resultado = amostra_demo() if demo else diagnosticar_xp()
                if resultado.get("ok"):
                    anotar(origem, "Verificação do terminal concluída.")
                else:
                    anotar(origem, "Conexão indisponível. Confira o diagnóstico no painel.", "aviso")
                return self.enviar(200, json.dumps(resultado).encode())
            finally:
                consulta_ativa.release()

        def iniciar_carteira(self):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 128 or self.headers.get_content_type() != "application/json":
                    return self.enviar(400)
                dados = json.loads(self.rfile.read(n))
                acao = dados.get("acao") if isinstance(dados, dict) else None
                if (
                    acao not in servico_demo.ACOES
                    or dados != {"acao": acao, "confirmar_ia": acao == "ia"}
                    or type(dados["confirmar_ia"]) is not bool
                ):
                    return self.enviar(400)
            except (ValueError, TimeoutError, OSError):
                return self.enviar(400)
            with trava:
                if estado["ocupado"] or not consulta_ativa.acquire(False):
                    return self.enviar(409)
            def finalizar_carteira():
                try:
                    if controle_demo.atividade()["erro"]:
                        anotar("Demo MT5", "Consulta interrompida. Confira o aviso na carteira.", "erro")
                    else:
                        anotar("Demo MT5", "100% · Carteira atualizada")
                finally:
                    consulta_ativa.release()

            try:
                rotulo = {
                    "ia": "Análise com IA",
                    "acompanhar": "Atualização de posições",
                    "local": "Rodada local",
                }
                anotar("Demo MT5", f"{rotulo[acao]} solicitada.")
                controle_demo.iniciar(acao, finalizar_carteira)
            except Exception:
                consulta_ativa.release()
                anotar("Demo MT5", "Falha ao iniciar a consulta da carteira.", "erro")
                return self.enviar(503)
            self.server.ultima_consulta = monotonic()
            return self.enviar(202, b"{}")

        def do_POST(self):
            if self.path == "/b3/acompanhadas":
                return self.preferencias_b3(gravar=True)
            if self.path == "/demo-carteira" and self.permitido(True):
                return self.iniciar_carteira()
            if somente_demo and self.path != "/demo-mt5":
                return self.enviar(403)
            if self.path in ("/diagnostico-xp", "/demo-mt5") and self.permitido(True):
                return self.diagnostico_xp()
            if self.path == "/apify" and self.permitido(True):
                return self.apify()
            if self.path != "/rodada" or not self.permitido(True):
                return self.enviar(403)
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 512 or self.headers.get_content_type() != "application/json":
                    return self.enviar(400)
                dados = json.loads(self.rfile.read(n))
                if not isinstance(dados, dict):
                    return self.enviar(400)
                invalido = (
                    json.dumps({"erro": "Opções inválidas para analisar a coleta."}).encode()
                    if "coleta_id" in dados
                    else b""
                )
                if not {"modo", "amplo"} <= dados.keys() <= {
                    "modo", "amplo", "laboratorio", "coleta_id"
                }:
                    return self.enviar(400, invalido)
                modo = dados["modo"]
                amplo = dados["amplo"]
                laboratorio = dados.get("laboratorio", False)
                if type(laboratorio) is not bool or (laboratorio and modo != "simulacao"):
                    return self.enviar(400, invalido)
                if (
                    modo not in ("coleta", "simulacao", "treinamento")
                    or type(amplo) is not bool
                    or (modo == "treinamento" and amplo)
                ):
                    return self.enviar(400, invalido)
            except (ValueError, TypeError, TimeoutError):
                return self.enviar(400)
            coleta_id = dados.get("coleta_id")
            if "coleta_id" in dados:
                # Evita reler uma coleta grande num clique duplicado. A reserva
                # definitiva ocorre abaixo, depois da leitura e sob a mesma trava.
                with trava:
                    em_uso = estado["ocupado"] or consulta_ativa.locked()
                if em_uso:
                    return self.enviar(409)
                erro = (
                    _erro_coleta(coleta_id, amplo)
                    if modo == "simulacao"
                    else "A análise de uma coleta exige o modo de simulação."
                )
                if erro:
                    return self.enviar(400, json.dumps({"erro": erro}, ensure_ascii=False).encode())
            with trava:
                ocupado = estado["ocupado"] or consulta_ativa.locked()
                if not ocupado:
                    estado.update(
                        ocupado=True,
                        progresso=1,
                        mensagem="Preparando a rodada",
                        erro="",
                        inicio_ms=int(time() * 1000),
                        eventos=[],
                        agentes={},
                        modo=modo,
                        fase="Preparação",
                        amplo=amplo,
                        laboratorio=laboratorio,
                    )
            if ocupado:
                return self.enviar(409)
            rotulo = {
                "coleta": "Coleta sem IA",
                "simulacao": "Simulação com agentes",
                "treinamento": "Treinamento",
            }
            anotar("Rodada", f"{rotulo[modo]} · início")
            threading.Thread(
                target=tarefa, args=(modo, amplo, laboratorio, coleta_id), daemon=True
            ).start()
            self.enviar(202, b"{}")

    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Local)
    servidor.ultima_consulta = monotonic()
    servidor.ocupado = lambda: estado["ocupado"] or consulta_ativa.locked()
    return servidor


def iniciar(executar, abrir=True, *, somente_demo=False, porta=0):
    modo = "demo" if somente_demo else "xp" if os.getenv("MESA_MT5") == "1" else "publico"
    registro = Registro(modo)
    gravador = Gravador(registro)
    gravador.anotar("Servidor", "Preparando o painel local.")
    arquivo = None
    try:
        with criar(
            executar, porta=porta, observar=ultima_gravacao,
            somente_demo=somente_demo, gravador=gravador,
        ) as servidor:
            endereco = f"http://127.0.0.1:{servidor.server_port}/"
            try:
                arquivo = registro.publicar_instancia(servidor.server_port, BASE)
            except OSError:
                gravador.anotar("Servidor", "Falha ao publicar o endereço no iniciador.", "aviso")
            gravador.anotar("Servidor", f"Painel disponível na porta {servidor.server_port}.")
            print(
                ("\nMESA V8   /   Carteira MT5 demo\n" if somente_demo else "\nMESA V8   /   Simulação local\n")
                + endereco + "\nDeixe esta janela aberta. Encerre com Ctrl+C após a rodada."
            )
            if abrir:
                webbrowser.open(endereco, new=2)
            servidor.timeout = 1
            while servidor.ocupado() or monotonic() - servidor.ultima_consulta < 7200:
                servidor.handle_request()
    except Exception as exc:
        gravador.anotar("Servidor", f"Falha no servidor local ({type(exc).__name__}).", "erro")
        raise
    finally:
        if arquivo:
            with suppress(OSError):
                arquivo.unlink(missing_ok=True)
        gravador.anotar("Servidor", "Servidor encerrado.")
        gravador.encerrar()
