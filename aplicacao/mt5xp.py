"""Leitura local da XP durante uma rodada manual. Desligada por padrão.

MESA_MT5=1 exige um terminal XP já aberto e autenticado com ativos B3
visíveis. MESA_MT5_EXECUTAVEL seleciona a instância se houver várias.
MESA_MT5_BOOK=1 solicita apenas leitura de profundidade se habilitada.
Não há senha, envio de ordens, troca de conta ou download de executáveis.

Referências
https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py
https://www.mql5.com/pt/docs/python_metatrader5/mt5copyratesrange_py
https://www.mql5.com/pt/docs/python_metatrader5/mt5marketbookget_py
https://www.mql5.com/en/docs/constants/structures/mqltick
"""

from __future__ import annotations

from collections import Counter, deque
from contextlib import contextmanager, suppress
from copy import deepcopy
from datetime import datetime, UTC, timezone, timedelta
from functools import lru_cache
from math import isfinite
from pathlib import Path
from threading import Condition, Event, Lock, Thread
from time import time, monotonic
import json
import os
import re
import subprocess
import sys

import cotacoes as c

FONTE = "XP MT5"
ORIGEM = "XP.MT5"
URL = "https://www.xpi.com.br/plataformas/"
BRT = timezone(timedelta(hours=-3))
LIMITE = 15
_ATUAL = None
_FINAL = None
_EXCLUSIVA = Lock()


class Bloqueio(Exception):
    """Somente mensagens fixas, sem conteúdo retornado pelo provedor."""


def _terminal():
    # initialize() pode tentar abrir uma instância. Só chamá-lo com o caminho
    # explícito de um terminal de 64 bits em execução detectado no Windows.
    if os.name != "nt":
        raise Bloqueio("A integração local da XP requer Windows e MT5 de 64 bits.")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress -InputObject @(Get-Process -Name terminal64 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Path)"
    p = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", cmd],
        capture_output=True,
        encoding="utf-8-sig",
        timeout=5,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    caminhos = [
        Path(v)
        for v in json.loads(p.stdout)
        if isinstance(v, str)
        and Path(v).is_absolute()
        and Path(v).name.lower() == "terminal64.exe"
        and Path(v).is_file()
    ]
    if not caminhos:
        raise Bloqueio("Abra o MT5 da XP no Windows e entre na sua conta antes da coleta.")
    escolha = os.getenv("MESA_MT5_EXECUTAVEL")
    if escolha:
        caminhos = [v for v in caminhos if v == Path(escolha)]
    if len(caminhos) != 1:
        raise Bloqueio("Identifique um único MT5 aberto usando MESA_MT5_EXECUTAVEL.")
    return caminhos[0]


def _biblioteca():
    local = Path(__file__).resolve().parent / "dependencias"
    if local.is_dir() and str(local) not in sys.path:
        sys.path.insert(0, str(local))
    try:
        import MetaTrader5 as mt
    except (ImportError, OSError):
        raise Bloqueio("Biblioteca MetaTrader5 indisponível neste Python.") from None
    return mt


def _conta(api):
    terminal = api.terminal_info()
    if not terminal or not terminal.connected:
        raise Bloqueio("Terminal desconectado. Confira a conexão da XP.")
    a = api.account_info()
    if (
        not a
        or a.trade_mode != api.ACCOUNT_TRADE_MODE_REAL
        or a.currency != "BRL"
        or not re.search(r"\bXP(?:\b|INVEST)", a.company, re.I)
        or not re.match(r"XP(?:\b|INVEST)", a.server, re.I)
        or re.search("demo|simula|teste|contest", a.server, re.I)
    ):
        raise Bloqueio("Requer conta real XP em BRL. Simulador e contas externas são bloqueados.")
    return (a.server, a.login)


def _simbolo(api, s):
    nome = s.removesuffix(".SA")
    i = api.symbol_info(nome)
    if not i or i.name != nome or not i.select or not i.visible:
        raise Bloqueio("Ativo ausente ou oculto na Observação do Mercado.")
    bolsa = getattr(i, "exchange", "") or ""
    if (
        i.custom
        or i.currency_profit != "BRL"
        or i.trade_calc_mode != api.SYMBOL_CALC_MODE_EXCH_STOCKS
        or (bolsa and not re.search(r"B3|BOVESPA|BVMF|BVSP|SAO PAULO|SÃO PAULO", bolsa, re.I))
        or getattr(i, "formula", "")
    ):
        raise Bloqueio("Instrumento incompatível com o segmento à vista da B3.")
    # Algumas versões Python não expõem subscription_delay. Sempre verificar
    # os relógios reais de negócio, compra e venda, mesmo se a flag for falsa.
    if getattr(i, "subscription_delay", False):
        raise Bloqueio("Assinatura com atraso no terminal.")
    if i.trade_mode != api.SYMBOL_TRADE_MODE_FULL or getattr(i, "session_deals", 1) < 1:
        raise Bloqueio("Negociação restrita ou sem negócios na sessão.")
    return nome


@lru_cache(maxsize=160)
def _dia(dia_utc, s_etf):
    # Faixa comum conservadora dos horários de verão/inverno. Não estende
    # até 17h55 e não infere abertura a partir do relógio isoladamente.
    d = datetime.fromtimestamp(dia_utc * 86400 + 12 * 3600, BRT)
    if d.weekday() > 4:
        return (0, 0)
    ini = d.replace(hour=10, minute=5 if s_etf else 0)
    return int(ini.timestamp()), int(d.replace(hour=16, minute=55).timestamp())


def _janela(s, ts):
    return _dia(int(ts) // 86400, s == "BOVA11.SA")


def _utc(ts):
    return datetime.fromtimestamp(ts, UTC)


def _positivo(x):
    if isinstance(x, bool):
        return False
    y = float(x)
    return isfinite(y) and 0 < y < 90_000_000_000 and round(y, 8) == y


def _taxas(api, s, nome, passo, agora, desde):
    periodo = api.TIMEFRAME_M1 if passo == 60 else api.TIMEFRAME_M5
    linhas = api.copy_rates_range(nome, periodo, _utc(desde), _utc(agora))
    if linhas is None or not len(linhas) or len(linhas) > 12000:
        raise Bloqueio("Sem histórico de velas no terminal.")
    taxas = []
    for x in linhas:
        t = int(x["time"])
        if t < desde:
            continue
        a, b = _janela(s, t)
        if not a <= t < b:
            continue
        valores = [float(x[k]) for k in ("open", "high", "low", "close", "real_volume")]
        o, h, l, f, v = valores
        if (
            t > agora
            or t % passo
            or (taxas and t <= taxas[-1][0])
            or not all(_positivo(y) for y in (o, h, l, f))
            or not l <= min(o, f) <= max(o, f) <= h
            or not isfinite(v)
            or v < 0
        ):
            raise Bloqueio("Vela inconsistente no terminal.")
        if v > 0:
            taxas.append([t, *valores])
    return taxas


def _negocios(api, s, nome, inicio, agora, relogio):
    linhas = api.copy_ticks_range(
        nome, _utc(max(inicio, int(agora) - 18)), _utc(agora + 1), api.COPY_TICKS_ALL
    )
    recebido = relogio()
    if linhas is None or not len(linhas) or len(linhas) > 50_000:
        raise Bloqueio("Fluxo de ticks indisponível ou acima do limite.")
    ultimo = 0
    bid = ask = preco = 0
    b = a = negocio = 0
    eventos = []
    ordem = 0
    for linha in linhas:
        t = int(linha["time_msc"])
        if t < int(inicio * 1000) or t < int((agora - 19) * 1000):
            continue
        if t > recebido * 1000 or t < ultimo:
            raise Bloqueio("Relógio do tick futuro ou fora de ordem.")
        if ultimo != t:
            ordem = 0
        ultimo = t
        flags = int(linha["flags"])
        if flags & api.TICK_FLAG_BID:
            bid = float(linha["bid"])
            b = t
        if flags & api.TICK_FLAG_ASK:
            ask = float(linha["ask"])
            a = t
        if flags & (
            api.TICK_FLAG_LAST | api.TICK_FLAG_VOLUME | api.TICK_FLAG_BUY | api.TICK_FLAG_SELL
        ):
            preco = float(linha["last"])
            volume = float(linha["volume_real"]) or float(linha["volume"])
            if not _positivo(preco) or not _positivo(volume):
                raise Bloqueio("Último negócio sem preço ou quantidade válida.")
            negocio = t
            ordem += 1
            eventos.append(
                dict(
                    tipo="negocio",
                    origem=ORIGEM,
                    simbolo=s,
                    moeda="BRL",
                    id_evento=f"{t}:{ordem}",
                    fonte_us=t * 1000,
                    recebido_us=int(recebido * 1_000_000),
                    preco=preco,
                    quantidade=volume,
                )
            )
    if not negocio or recebido - negocio / 1000 > LIMITE:
        raise Bloqueio("Último negócio ausente ou com mais de 15 segundos.")
    if (
        not all(_positivo(y) for y in (bid, ask))
        or not bid < ask
        or not bid <= preco <= ask
        or ask - bid > preco * 0.005
    ):
        raise Bloqueio("Ofertas ausentes, cruzadas, distantes ou incompatíveis com o negócio.")
    if recebido - min(b, a) / 1000 > LIMITE:
        raise Bloqueio("Uma das ofertas não foi renovada nos últimos 15 segundos.")
    # Um tick de negócio pode carregar ofertas antigas. Atribuir a marca de
    # cada lado exclusivamente ao evento que alterou esse lado.
    if (bid, ask) != (float(linhas[-1]["bid"]), float(linhas[-1]["ask"])):
        raise Bloqueio("Divergência entre ofertas do terminal e o histórico de ticks.")
    oferta = dict(
        fonte=FONTE,
        simbolo=s,
        moeda="BRL",
        instante=c._iso(max(a, b) / 1000),
        bid=bid,
        ask=ask,
        bid_em=c._iso(b / 1000),
        ask_em=c._iso(a / 1000),
        qtd_bid=None,
        qtd_ask=None,
    )
    return negocio / 1000, preco, oferta, recebido, eventos


def _quantidades(api, nome, oferta):
    livro = api.market_book_get(nome)
    if not livro:
        return False
    for lado, tipo, chave in [("bid", api.BOOK_TYPE_BUY, max), ("ask", api.BOOK_TYPE_SELL, min)]:
        linhas = [x for x in livro if x.type == tipo]
        if not linhas or chave(x.price for x in linhas) != oferta[lado]:
            return False
        qtd = sum(
            float(getattr(x, "volume_dbl", 0) or x.volume)
            for x in linhas
            if x.price == oferta[lado]
        )
        if not _positivo(qtd):
            return False
        oferta["qtd_" + lado] = qtd
    return True


def valida(d, agora):
    """Em todas as etapas, conferir de novo identidade e idade dos três relógios."""
    if d.get("fonte") != FONTE and d.get("via") != "MT5" and "oferta7" not in d:
        return True
    try:
        o = d["oferta7"]
        if (
            d["fonte"] != FONTE
            or d["via"] != "MT5"
            or d["classe"] != "acao_br"
            or d["moeda"] != o["moeda"]
            or d["moeda"] != "BRL"
            or d["simbolo"] != o["simbolo"]
            or o["fonte"] != FONTE
            or not all(_positivo(d[k]) for k in ("bid", "ask", "preco"))
            or (o["bid"], o["ask"]) != (d["bid"], d["ask"])
            or not d["bid"] < d["ask"]
            or not d["bid"] <= d["preco"] <= d["ask"]
            or d["ask"] - d["bid"] > 0.005 * d["preco"]
            or d["oferta_em"] != o["instante"]
            or agora.tzinfo is None
        ):
            return False
        a, b = _janela(d["simbolo"], agora.timestamp())
        for ts in (d["instante"], o["bid_em"], o["ask_em"], o["instante"]):
            t = datetime.fromisoformat(ts)
            if (
                t.tzinfo is None
                or not a <= t.timestamp() < b
                or not 0 <= (agora - t).total_seconds() <= LIMITE
            ):
                return False
        return agora.timestamp() < b and o["instante"] == max(
            (o["ask_em"], o["bid_em"]), key=datetime.fromisoformat
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False


def _base(s, motivo):
    d = c._inicial(s)
    d.update(fonte=FONTE, via="MT5", url=URL, url_candles=URL, erro=motivo)
    if d["somente_referencia"]:
        d["erro_referencia"] = motivo
    return d


class _Ponte:
    def __init__(self, simbolos, api, relogio):
        self.api = api
        self.relogio = relogio
        self.ligado = api is not None or os.getenv("MESA_MT5") == "1"
        self.livro = os.getenv("MESA_MT5_BOOK") == "1"
        self.parar = Event()
        self.cond = Condition()
        self.conectado = False
        self.falha = ""
        self.worker = None
        self.cache = {}
        self.barras = {}
        self.carteira = set()
        self.marca = {}
        self.pedidos = {}
        self.fila = deque(maxlen=25000)
        self.total = 0
        self.descartados = 0
        self.recebido = None
        for s in simbolos or ():
            if s in c._ATIVOS and c._ATIVOS[s][0] == "acao_br":
                self.pedidos[s] = 0

    def _velas(self, s, nome, agora):
        recorte = {}
        antiga = self.barras.get(s, {})
        for passo, dias in ((60, 7), (300, 32)):
            base = antiga.get(passo, [])
            # Reusar apenas fechamentos confirmados pela presença da vela corrente.
            borda = int(agora) // passo * passo
            desde = int(agora) - dias * 86400
            if base and base[-1][0] == borda and passo == 60:
                recorte[passo] = base
                continue
            corte = (
                max(desde, borda - 2 * passo)
                if base and base[-1][0] >= borda - 2 * passo
                else desde
            )
            recebidas = _taxas(self.api, s, nome, passo, agora, corte)
            recorte[passo] = [x for x in base if desde <= x[0] < corte] + recebidas
            if (
                len(recorte[passo]) < 5
                or recorte[passo][-1][0] != borda
                or recorte[passo][-2][0] != borda - passo
            ):
                raise Bloqueio("Última vela de 1 ou 5 minutos indisponível.")
        # Comparar o último intervalo completo em ambas as resoluções.
        # Nenhum minuto ausente é substituído por interpolação.
        t, *cinco = recorte[300][-2]
        minutos = [x for x in recorte[60][-10:] if t <= x[0] < t + 300]
        if len(minutos) != 5:
            raise Bloqueio("Lacuna de um minuto na última vela de cinco minutos.")
        agregado = [
            minutos[0][1],
            max(x[2] for x in minutos),
            min(x[3] for x in minutos),
            minutos[-1][4],
            sum(x[5] for x in minutos),
        ]
        if agregado != cinco:
            raise Bloqueio("Divergência de preços ou volume entre as velas M1 e M5.")
        return recorte

    def _coletar(self, s):
        ts = self.relogio()
        ini, fim = _janela(s, ts)
        if not ini <= ts < fim:
            raise Bloqueio("Fora da janela conservadora da B3.")
        api = self.api
        nome = _simbolo(api, s)
        if self.livro and nome not in self.carteira:
            with suppress(Exception):
                if api.market_book_add(nome):
                    self.carteira.add(nome)
        barras = self._velas(s, nome, ts)
        negocio, preco, o, recebido, eventos = _negocios(
            api, s, nome, ini, self.relogio(), self.relogio
        )
        if not ini <= negocio < fim or int(negocio // 300) != int(recebido // 300):
            raise Bloqueio("Aguardando negócio posterior à virada da vela.")
        if nome in self.carteira:
            completo = False
            with suppress(Exception):
                completo = _quantidades(api, nome, o)
            if completo:
                o["livro_recebido_em"] = c._iso(self.relogio())
                evento_us = round(datetime.fromisoformat(o["instante"]).timestamp() * 1_000_000)
                eventos.append(
                    dict(
                        tipo="oferta",
                        origem=ORIGEM,
                        simbolo=s,
                        moeda="BRL",
                        id_evento=f"{evento_us}:{o['bid']}:{o['ask']}:{o['qtd_bid']}:{o['qtd_ask']}",
                        fonte_us=evento_us,
                        recebido_us=int(self.relogio() * 1_000_000),
                        bid=o["bid"],
                        ask=o["ask"],
                        qtd_bid=o["qtd_bid"],
                        qtd_ask=o["qtd_ask"],
                    )
                )
            else:
                o.update(qtd_bid=None, qtd_ask=None)
        d = _base(s, "")
        d.update(
            preco=preco,
            instante=c._iso(negocio),
            recebido_em=c._iso(recebido),
            bid=o["bid"],
            ask=o["ask"],
            oferta7=o,
            oferta_em=o["instante"],
            inicio_sessao=c._iso(ini),
            fim_sessao=c._iso(fim),
            sessao="regular",
            aviso="Terminal XP local. Janela conservadora. A API não informa leilões extraordinários.",
        )
        if self.livro and o["qtd_bid"] is None:
            d["aviso"] += " Quantidades do livro indisponíveis."
        c._resumir(d, negocio, ini, barras[300])
        if not d["erro"] and not d["parcial_5m"]:
            raise Bloqueio("Vela corrente incompatível com o último negócio.")
        if not valida(d, _utc(self.relogio())):
            raise Bloqueio("Cotação ou oferta XP vencida ou inconsistente.")
        if d["somente_referencia"]:
            d["erro_referencia"] = d["erro"]
            d["erro"] = d["erro"] or "Referência de mercado. Não elegível a operação."
        return d, barras, eventos

    def _arquivar(self, s, eventos):
        # O MT5 repete os mesmos ticks em janelas sobrepostas. Idênticos na
        # mesma marca têm ordinal próprio, derivado da ordem recebida.
        vistos = self.marca.setdefault(s, {})
        lote = {}
        for x in eventos:
            chave = (x["tipo"], x["id_evento"])
            assinatura = (x["fonte_us"], x.get("preco"), x.get("quantidade"))
            conhecida = vistos.get(chave, lote.get(chave))
            if conhecida is not None:
                if conhecida != assinatura:
                    raise Bloqueio("O MT5 retornou conteúdos diferentes para o mesmo negócio.")
                continue
            lote[chave] = assinatura
        for x in eventos:
            chave = (x["tipo"], x["id_evento"])
            if chave not in lote:
                continue
            vistos[chave] = lote.pop(chave)
            if len(self.fila) == self.fila.maxlen:
                self.descartados += 1
            self.fila.append(x)
            self.total += 1
        corte = (self.relogio() - 25) * 1_000_000
        self.marca[s] = {k: v for k, v in vistos.items() if v[0] >= corte}

    def _proximo(self):
        with self.cond:
            while not self.parar.is_set():
                if self.pedidos:
                    s = min(self.pedidos, key=self.pedidos.get)
                    espera = self.pedidos[s] - monotonic()
                    if espera <= 0:
                        return s
                    self.cond.wait(min(espera, 1))
                else:
                    self.cond.wait(1)
        return None

    def _rodar(self):
        anexado = False
        try:
            if self.api is None:
                self.api = _biblioteca()
                caminho = _terminal()
                if not self.api.initialize(str(caminho), timeout=5000):
                    raise Bloqueio("O MT5 local não respondeu à conexão.")
            anexado = True
            identidade = _conta(self.api)
            with self.cond:
                self.conectado = True
                self.cond.notify_all()
            while (s := self._proximo()) is not None:
                if _conta(self.api) != identidade:
                    raise Bloqueio("Conta alterada durante a rodada.")
                try:
                    d, barras, eventos = self._coletar(s)
                except Bloqueio as e:
                    d, barras, eventos = _base(s, str(e)), {}, []
                except Exception:
                    d, barras, eventos = (
                        _base(s, "Resposta do terminal indisponível ou incompatível."),
                        {},
                        [],
                    )
                if _conta(self.api) != identidade:
                    raise Bloqueio("Conta alterada durante a rodada.")
                with self.cond:
                    if self.parar.is_set():
                        break
                    if barras:
                        self.barras[s] = barras
                    self._arquivar(s, eventos)
                    self.cache[s] = d
                    self.recebido = c._iso(self.relogio())
                    self.pedidos[s] = monotonic() + (
                        3 if d.get("erro_referencia", d["erro"]) else 1
                    )
                    self.cond.notify_all()
        except Bloqueio as e:
            self.falha = str(e)
        except Exception:
            self.falha = "Não foi possível consultar o terminal local da XP."
        finally:
            with self.cond:
                self.conectado = False
                self.cond.notify_all()
            if anexado:
                for nome in self.carteira:
                    with suppress(Exception):
                        self.api.market_book_release(nome)
                with suppress(Exception):
                    self.api.shutdown()

    def iniciar(self):
        if self.ligado:
            self.worker = Thread(target=self._rodar, daemon=True, name="Mesa-XP-leitura")
            self.worker.start()

    def fechar(self):
        self.parar.set()
        with self.cond:
            self.cond.notify_all()
        if self.worker:
            self.worker.join(6)

    def ler(self, s):
        with self.cond:
            self.pedidos.setdefault(s, 0)
            self.cond.notify_all()
            self.cond.wait_for(
                lambda: s in self.cache or self.falha or self.parar.is_set(), timeout=8
            )
            if not self.conectado or s not in self.cache:
                return _base(s, self.falha or "Terminal ou série ainda sem resposta.")
            d = deepcopy(self.cache[s])
            if not d.get("erro_referencia", d["erro"]) and not valida(d, _utc(self.relogio())):
                return _base(s, "Leitura XP expirada. Aguardando nova cotação.")
            return d

    def resumo(self):
        with self.cond:
            motivos = Counter()
            validos = 0
            for d in self.cache.values():
                motivo = d.get("erro_referencia", d["erro"])
                if not motivo and not valida(d, _utc(self.relogio())):
                    motivo = "Leitura XP vencida."
                if motivo:
                    motivos[motivo] += 1
                elif not d.get("somente_referencia") and not self.falha:
                    validos += 1
            status = self.falha or (
                "Leitura XP ativa"
                if self.conectado
                else "Desligado"
                if not self.ligado
                else "Leitura encerrada"
                if self.parar.is_set()
                else "Conectando ao terminal"
            )
            return dict(
                habilitado=self.ligado,
                conectado=self.conectado,
                status=status,
                simbolos=len(self.pedidos),
                validos=validos,
                atualizado_em=self.recebido,
                eventos=self.total,
                descartados=self.descartados,
                motivos=dict(motivos),
                livro=self.livro,
                livros_ativos=len(self.carteira),
            )


@contextmanager
def sessao(simbolos=None, *, api=None, relogio=time):
    """Um escritor do cache por rodada. Workers da mesa podem consultar em paralelo."""
    global _ATUAL, _FINAL
    if not _EXCLUSIVA.acquire(blocking=False):
        raise RuntimeError("Uma sessão MT5 já está em uso.")
    try:
        if _FINAL and _FINAL.worker and _FINAL.worker.is_alive():
            raise RuntimeError("A consulta MT5 anterior ainda está encerrando.")
        _ATUAL = _Ponte(simbolos, api, relogio)
        _FINAL = None
        try:
            _ATUAL.iniciar()
            yield _ATUAL
        finally:
            _ATUAL.fechar()
            _FINAL = _ATUAL
            _ATUAL = None
            # Evita manter históricos do terminal fora da sessão manual.
            _FINAL.barras.clear()
            _FINAL.marca.clear()
    finally:
        _EXCLUSIVA.release()


def ativo():
    p = _ATUAL
    return p is not None and p.ligado


def retrato(simbolo):
    p = _ATUAL
    if not p or not p.ligado or c._ATIVOS.get(simbolo, ("",))[0] != "acao_br":
        return None
    return p.ler(simbolo)


def series(simbolo, corte):
    p = _ATUAL
    if not p or not p.ligado:
        return {60: [], 300: [], 86400: []}, {}
    with p.cond:
        base = p.barras.get(simbolo, {}) if p.conectado else {}
        corte = min(corte, p.relogio())
        dados = {
            k: [x.copy() for x in base.get(k, ())[:-1] if x[0] + k <= corte]
            for k in (60, 300, 86400)
        }
    dias = dict(_janela(simbolo, x[0]) for x in dados[300])
    return dados, dias


def historico(simbolo, passo, inicio, fim):
    if passo not in (60, 300):
        return []
    p = _ATUAL
    if not p or not p.ligado:
        return []
    p.ler(simbolo)
    return [x for x in series(simbolo, min(fim, p.relogio()))[0][passo] if x[0] >= inicio]


def estado():
    p = _ATUAL or _FINAL
    return (p or _Ponte(None, None, time)).resumo()


def drenar():
    p = _ATUAL or _FINAL
    if not p:
        return []
    with p.cond:
        eventos = list(p.fila)
        p.fila.clear()
        return eventos
