"""Coordenação da carteira de pesquisa. Só usa o terminal pelo leitor de demonstração."""

import json
import os
import secrets
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from time import time

from demonstracao import agentes_demo, analogos8
from demonstracao import carteira_demo
from demonstracao import contexto_demo
from demonstracao import pareceres_demo

BASE = Path(__file__).resolve().parents[1]
ARQUIVO = BASE / "dados" / "demo.sqlite"
ACOES = ("acompanhar", "local", "ia")


class Interrompida(Exception):
    """Mensagem pré-definida sem dados de acesso."""


@contextmanager
def exclusao(arquivo):
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with arquivo.with_suffix(".lock").open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Interrompida(
                "Há outra consulta da carteira em curso. Aguarde o fim da rodada."
            ) from None
        yield


def _chave(arquivo):
    path = arquivo.with_suffix(".local")
    if not path.exists():
        if arquivo.exists() and arquivo.stat().st_size:
            raise Interrompida("Falta demo.local. Restaure a chave da carteira junto do banco.")
        with path.open("x", encoding="ascii") as f:
            f.write(secrets.token_hex(32))
    chave = path.read_text(encoding="ascii")
    if len(chave) != 64 or any(c not in "abcdef0123456789" for c in chave):
        raise Interrompida("Identificação da carteira inválida. Restaure o arquivo demo.local.")
    return chave


def capturar(arquivo, marcas=None):
    env = os.environ.copy()
    env["MESA_DEMO_CHAVE"] = _chave(arquivo)
    desde = carteira_demo.desde(arquivo) if arquivo.exists() else {}
    for simbolo, ts in (marcas or {}).items():
        desde[simbolo] = min(ts, desde.get(simbolo, ts))
    try:
        ret = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(BASE / "demo7.py"), "--carteira"],
            input=json.dumps(desde, allow_nan=False).encode(),
            capture_output=True,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            cwd=BASE,
            env=env,
            check=True,
        )
        a = json.loads(ret.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Interrompida(
            "O terminal não respondeu a tempo. Confira o MT5 e a conexão da conta demo."
        ) from None
    if not a.get("ok"):
        raise Interrompida(a.get("mensagem") or "Sem cotação de demonstração.")
    if not a.get("conta_id"):
        raise Interrompida("Não foi possível identificar a carteira de demonstração.")
    return a


def _foto(a):
    # Descarta identificador da sessão e sequências de ticks antes de fornecer o retrato à interface.
    return dict(
        consulta_utc=a["consulta_utc"],
        relogio=a["relogio"],
        b3=a.get("b3", False),
        ok=True,
        mensagem=a["mensagem"],
        ausentes=a.get("ausentes", []),
        motivos_ausentes=a.get("motivos_ausentes", {}),
        instrumentos=[
            {k: v for k, v in d.items() if k in {
                "simbolo", "classe", "bid", "ask", "spread_pontos", "digitos", "tick_s",
                "tick_utc_s", "desvio_s", "velas1", "velas5", "mudanca", "apto", "motivo",
                "atividade_horaria", "motivo_ticks", "diagnostico_ticks",
            }}
            for d in a["instrumentos"]
        ],
    )


def _indice(p):
    return (p["autor"], p["simbolo"], p["lado"], p.get("estrategia"))


def _bloquear(p, motivo):
    p["aprovada"] = False
    p.setdefault("bloqueios", []).append(motivo)
    p["motivo"] = motivo


def _revalidar(previa, final, pareceres, quando, agora):
    """Os votos são condicionais ao mesmo plano. Uma nova configuração fica para outra rodada."""
    iniciais = {_indice(p): p for p in previa["propostas"]}
    vistos = set()
    for p in final["propostas"]:
        k = _indice(p)
        q = iniciais.get(k)
        vistos.add(k)
        if q is None:
            _bloquear(p, "A hipótese nasceu depois dos pareceres. Requer nova rodada.")
            continue
        if len(pareceres) != 6 or not q.get("aprovada"):
            _bloquear(p, "Sem aprovação completa na análise inicial ou nos seis pareceres.")
        elif (
            agora >= q["validade_s"]
            or agora < quando
            or agora - quando > 300
            or abs(p["entrada"] - q["entrada"])
            > min(q["entrada"] * 0.0015, abs(q["entrada"] - q["stop"]) * 0.10)
            or any(p[c] != q[c] for c in ("stop", "alvo"))
        ):
            _bloquear(p, "Preço, níveis ou prazo mudaram além do plano avaliado pela IA.")
        else:
            p["validade_s"] = min(q["validade_s"], p["validade_s"])
    for k, p in iniciais.items():
        if k not in vistos:
            _bloquear(p, "O plano perdeu confirmação no segundo retrato.")
            final.setdefault("retiradas", []).append(p)
    for x in final["agentes"]:
        x["aprovadas"] = sum(
            bool(p.get("aprovada")) and x["id"] == p["autor"] for p in final["propostas"]
        )
    final["aprovadas"] = sum(bool(p["aprovada"]) for p in final["propostas"])
    final["pareceres_ia"] = pareceres
    final["inicio_ia_s"] = quando


def _gravar(arquivo, amostra, analise):
    carteira = carteira_demo.registrar(arquivo, amostra, analise, agora_s=time())
    carteira.pop("conta_id", None)
    return dict(amostra=_foto(amostra), carteira=carteira)


def _trajetos(previa, antes, depois, agora):
    """Confere o intervalo entre a leitura original e a revisão dos seis pareceres."""
    antigas = {x["simbolo"]: x for x in antes["instrumentos"]}
    novas = {x["simbolo"]: x for x in depois["instrumentos"]}
    impedimentos = {}
    for plano in previa["propostas"]:
        s = plano["simbolo"]
        inicio, fim = antigas.get(s, {}), novas.get(s, {})
        ticks = None
        if inicio.get("apto") and plano["tick_utc_s"] == inicio.get("tick_utc_s"):
            ancora = dict(marca_s=inicio["tick_utc_s"], bid=inicio["bid"], ask=inicio["ask"])
            ticks = carteira_demo._trajeto(ancora, fim, agora)
        if not ticks:
            impedimentos[_indice(plano)] = "Sem trajetória íntegra de ofertas durante a revisão."
            continue
        compra = plano["lado"] == "compra"
        lo, hi = sorted((plano["stop"], plano["alvo"]))
        if any(not lo < linha[1 if compra else 2] < hi for linha in ticks):
            impedimentos[_indice(plano)] = "O preço atingiu o stop ou o alvo durante a revisão."
    return impedimentos


def _ler_com_contexto(arquivo, publicar, etapa, marcas=None):
    lotes = contexto_demo.consultar()
    publicar(etapa, "Conferindo o relógio e os intervalos do MT5")
    a = capturar(arquivo, marcas) if marcas else capturar(arquivo)
    if a.get("b3"):
        publicar(etapa + 1, "Conferindo CVM, calendário brasileiro e noticiário")
        lotes = contexto_demo.com_brasil(lotes)
        # Dados públicos mais demorados não envelhecem a cotação usada pelo motor.
        nova = capturar(arquivo, marcas) if marcas else capturar(arquivo)
        if nova["conta_id"] != a["conta_id"]:
            raise Interrompida("A conta demo mudou durante a consulta das fontes brasileiras.")
        a = nova
    agora = time()
    ctx = contexto_demo.montar(a, lotes, agora)
    ctx["social"] = contexto_demo.social_local(a, agora)
    return a, ctx, agora


def _finalizar(analise, a, ctx):
    analise["versao_demo"] = "8"
    analise["fontes_demo"] = {k: ctx.get(k, {}) for k in ("macro", "noticias", "social")}
    analise["corte_s"] = time()
    analise["relogio"] = a["relogio"]
    analise["motivos_ausentes"] = a.get("motivos_ausentes", {})
    analise["aprovadas"] = sum(bool(p["aprovada"]) for p in analise["propostas"])
    for agente in analise["agentes"]:
        agente["aprovadas"] = sum(
            p["autor"] == agente["id"] and bool(p["aprovada"]) for p in analise["propostas"]
        )
        if agente["estado"] == "Tese aprovada" and not agente["aprovadas"]:
            agente["estado"] = "Tese rejeitada"
            rejeitada = next(p for p in analise["propostas"] if p["autor"] == agente["id"])
            agente["motivo"] = rejeitada["motivo"]
    if "funil" in analise:
        analise["funil"]["aprovadas"] = analise["aprovadas"]


def executar(acao, publicar, arquivo=ARQUIVO):
    if acao not in ACOES:
        raise ValueError("Ação de demonstração inválida.")
    with exclusao(arquivo):
        if acao == "acompanhar":
            publicar(15, "Consultando os ticks da conta demo")
            a = capturar(arquivo)
            publicar(85, "Conferindo stops, alvos e vencimentos das duas carteiras")
            return _gravar(arquivo, a, None)
        publicar(7, "Observação · calendário e notícias públicas")
        a, ctx, inicio = _ler_com_contexto(arquivo, publicar, 15)
        ctx["carteira"] = carteira_demo.resumo(arquivo, a["conta_id"])
        publicar(24, "Investigação · hipóteses dos dez mandatos")
        analise = agentes_demo.analisar(a, ctx, agora_s=inicio)
        analogos8.medir(a, analise)
        publicar(29, "Proposição · conferindo níveis, custos e evidências")
        if acao == "ia":
            if a["relogio"].get("estado") != "confirmado" or not any(
                x["apto"] for x in a["instrumentos"]
            ):
                raise Interrompida(
                    "A calibração não liberou preços frescos. Nenhuma sessão de IA iniciada."
                )
            if not any(p.get("aprovada") for p in analise["propostas"]):
                # Uma revisão externa nunca reverte um veto do motor local.
                analise["ia_dispensada"] = (
                    "Sem plano aprovado pela triagem local. Nenhuma sessão de IA foi iniciada."
                )
                publicar(80, analise["ia_dispensada"])
            else:
                publicar(30, "Deliberação · seis pareceres independentes")
                try:
                    pareceres = pareceres_demo.avaliar(a, analise, ctx, publicar)
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    raise Interrompida(
                        "Não foi possível concluir as sessões do Codex. Confira a autenticação e a cota."
                    ) from None
                publicar(80, "Atualizando as fontes depois dos pareceres")
                marcas = {p["simbolo"]: p["tick_utc_s"] for p in analise["propostas"]}
                nova, ctx2, agora = _ler_com_contexto(arquivo, publicar, 82, marcas)
                if nova["conta_id"] != a["conta_id"]:
                    raise Interrompida("A conta demo mudou. Rodada interrompida antes das entradas.")
                ctx2.update(carteira=ctx["carteira"], ia=pareceres)
                final = agentes_demo.analisar(nova, ctx2, agora_s=agora, planos=analise["propostas"])
                analogos8.medir(nova, final)
                _revalidar(analise, final, pareceres, inicio, agora)
                lacunas = _trajetos(analise, a, nova, agora)
                # A carteira de pesquisa também dispensa os planos sem trajetória segura.
                final["pesquisa"] = [p for p in final.get("pesquisa", [])
                                     if _indice(p) not in lacunas]
                if nova["relogio"].get("offset_s") != a["relogio"].get("offset_s"):
                    final["pesquisa"] = []
                if "funil" in final:
                    final["funil"]["pesquisa"] = len(final["pesquisa"])
                for p in final["propostas"]:
                    if a["relogio"].get("offset_s") != nova["relogio"].get("offset_s") or (
                        nova["relogio"].get("estado") != "confirmado"
                    ):
                        _bloquear(p, "O relógio não se manteve estável na revisão.")
                    elif (erro := lacunas.get(_indice(p))):
                        _bloquear(p, erro)
                final["leitura_inicial"] = dict(
                    ativos=analise["ativos"],
                    avaliados=analise["avaliados"],
                    relogio=a["relogio"],
                    consulta_utc=a["consulta_utc"],
                    propostas=len(analise["propostas"]),
                )
                a, analise, ctx = nova, final, ctx2
        publicar(92, "Registrando decisões e separando a carteira de pesquisa")
        _finalizar(analise, a, ctx)
        return _gravar(arquivo, a, analise)


class Controle:
    def __init__(self, arquivo=ARQUIVO, ao_avancar=None):
        self.arquivo = arquivo
        self.ao_avancar = ao_avancar
        self.trava = threading.Lock()
        self.estado = {"ocupado": False, "n": 0, "mensagem": "", "versao": 0}

    def publicar(self, n, mensagem):
        with self.trava:
            self.estado.update(n=n, mensagem=mensagem)
        if self.ao_avancar:
            self.ao_avancar(n, mensagem)

    def atividade(self):
        """Retrato operacional curto, sem consultar SQLite ou copiar dados de carteira."""
        with self.trava:
            return dict(
                ocupado=self.estado["ocupado"],
                progresso=self.estado["n"],
                erro=bool(self.estado.get("erro")),
            )

    def iniciar(self, acao, liberar):
        with self.trava:
            self.estado.update(n=1, mensagem="Abrindo a carteira demo", erro="", ocupado=True)

        def tarefa():
            try:
                dados = executar(acao, self.publicar, self.arquivo)
                with self.trava:
                    self.estado.update(n=100, mensagem="Carteira atualizada", **dados)
            except Exception as e:
                with self.trava:
                    self.estado.update(
                        erro=str(e)
                        if isinstance(e, Interrompida)
                        else "Falha ao conferir a carteira. Verifique o espaço em disco e a instalação.",
                        mensagem="Consulta interrompida",
                    )
            finally:
                with self.trava:
                    self.estado.update(ocupado=False, versao=self.estado["versao"] + 1)
                liberar()

        threading.Thread(target=tarefa, name="Mesa-carteira-demo", daemon=True).start()

    def consultar(self):
        with self.trava:
            estado = dict(self.estado)
        # O painel completo e o inicializador isolado podem estar abertos em paralelo.
        # Ao consultar o estado, leia novamente o resumo da última conta salva no SQLite.
        if not estado["ocupado"] and self.arquivo.exists():
            try:
                ultimo = carteira_demo.resumo(self.arquivo)
                ultimo.pop("conta_id", None)
                anterior = estado.get("carteira") or {}
                if anterior.get("rodadas") == ultimo.get("rodadas"):
                    ultimo["avisos"] = anterior.get("avisos", [])
                estado["carteira"] = ultimo
            except Exception:
                estado["erro"] = "Não foi possível consultar o SQLite da demo."
        return estado
