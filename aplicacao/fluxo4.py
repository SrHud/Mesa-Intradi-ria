"""Cotações públicas e verificações secundárias durante uma rodada manual.

O último negócio da Coinbase no canal ticker é intercambiável com /ticker.
As demais fontes são comparadores independentes. Não substituem o preço,
o relógio ou as velas da origem principal.

https://docs.cdp.coinbase.com/exchange/websocket-feed/channels
https://docs.kraken.com/exchange/api-reference/spot-websocket-v2/trade
https://docs.alpaca.markets/us/reference/stocksnapshots-1
https://twelvedata.com/docs
"""

import json
import os
import re
import shutil
import subprocess
from collections import deque
from contextvars import ContextVar
from datetime import UTC, datetime
from http.client import HTTPException
from threading import Lock, Thread
from time import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener

import cotacoes as c
import ofertas6

_ATUAL = ContextVar("mesa_fluxo", default=None)
_CB = "Coinbase"
_KR = "Kraken"
_DOC = "https://docs.cdp.coinbase.com/exchange/websocket-feed/channels#ticker-channel"
_ALPACA = "Alpaca IEX"
_TWELVE = "Twelve Data"
_FX = {"EURUSD=X": "EUR/USD", "GBPUSD=X": "GBP/USD", "BRL=X": "USD/BRL"}
_FALHAS = (
    ValueError,
    TypeError,
    ArithmeticError,
    AttributeError,
    KeyError,
    IndexError,
    OSError,
    RecursionError,
    HTTPException,
)

# O filho não recebe chaves. Envia somente a última observação por par e
# origem em cada lote de 150 ms, mais a contagem de eventos recebidos.
_NODE = r"""
'use strict';
const pairs = JSON.parse(process.argv[1]);
if (typeof WebSocket!=='function') process.exit(1);
const sources=[
 ['Coinbase','wss://ws-feed.exchange.coinbase.com',
  {type:'subscribe',product_ids:pairs,channels:['ticker']}],
 ['Kraken','wss://ws.kraken.com/v2',
  {method:'subscribe',params:{channel:'trade',symbol:pairs.map(x=>x.replace('-','/')),snapshot:false}}]
];
const last = new Map();
function connect([name,url,sub],attempt=0){
 const ws=new WebSocket(url);
 ws.onopen=()=>ws.send(JSON.stringify(sub));
 ws.onerror=()=>ws.close();
 ws.onclose=()=>{
  if(attempt<2)setTimeout(()=>connect([name,url,sub],attempt+1),1500*(attempt+1))
 };
 function put(s,t,p,b=null,a=null) {
  if(!pairs.includes(s)||typeof t!=='string'||t.length>48)return;
  const id=name+s, older=last.get(id), n=(older?.n||0)+1;
  if(older && Date.parse(t)<Date.parse(older.t)) {older.n=n;return}
  last.set(id,{name,s,t,p,b,a,n,at:Date.now()});
 }
 ws.onmessage=e=>{
  if(typeof e.data!=='string'||e.data.length>1000000)return;
  try{
   const m=JSON.parse(e.data);
   if(name==='Coinbase'&&m.type==='ticker')put(m.product_id,m.time,m.price,m.best_bid,m.best_ask);
   if(name==='Kraken'&&m.channel==='trade'&&m.type==='update')
    for(const d of m.data)put(d.symbol.replace('/','-'),d.timestamp,d.price);
  }catch{}
 };
}
sources.forEach(entry=>connect(entry));
setInterval(()=>{
 if(process.stdout.writableNeedDrain)return;
 for(const v of last.values()){
  const line=JSON.stringify(v);
  if(line.length<800)process.stdout.write(line+'\n')
 }
 last.clear()
},150);
process.stdin.on('end',()=>process.exit(0));process.stdin.resume();
process.stdout.on('error',()=>process.exit(0));
setTimeout(()=>process.exit(0),30*60*1000);
"""


def _tempo(iso):
    try:
        t = datetime.fromisoformat(iso)
        if t.tzinfo:
            return t.timestamp()
    except _FALHAS:
        pass
    return None


class Rodada:
    """Janela temporária. O primeiro lote de cotações inicia o fluxo."""

    def __init__(self, simbolos):
        self.simbolos = sorted(
            {s for s in simbolos if s in c._ATIVOS and c._ATIVOS[s][0] == "cripto"}
        )
        self._trava = Lock()
        self._series = {}
        self._p = self._thread = self._token = None
        self._iniciado = False
        self._fechado = False
        self._estado = "Aguardando a coleta"
        self._mensagens = {_CB: 0, _KR: 0}
        self._fontes = {}
        self._fx = set()
        self._tentativas = set()
        self._releituras = self._usados = self._comparacoes = 0
        self._adiantamento = 0

    def __enter__(self):
        if self._token is not None or self._fechado:
            raise RuntimeError("Use um novo fluxo para cada rodada.")
        self._token = _ATUAL.set(self)
        return self

    def __exit__(self, *args):
        _ATUAL.reset(self._token)
        self._token = None
        self._fechado = True
        if self._p:
            _encerrar(self._p, self._thread)
        with self._trava:
            self._series.clear()

    def iniciar(self):
        with self._trava:
            if self._iniciado or self._fechado:
                return
            self._iniciado = True
            if not self.simbolos or os.getenv("MESA_FLUXO") == "0":
                self._estado = "Somente REST"
                return
            node = shutil.which("node")
            if not node:
                self._estado = "Node indisponível · usando REST"
                return
            env = {
                k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP") if k in os.environ
            }
            try:
                self._p = subprocess.Popen(
                    [node, "-e", _NODE, json.dumps(self.simbolos)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self._thread = Thread(target=self._ler, name="Cotações V4", daemon=True)
                self._thread.start()
                self._estado = "Conectando"
            except (OSError, subprocess.SubprocessError, RuntimeError):
                self._estado = "Transmissão indisponível · usando REST"

    def _ler(self):
        try:
            for linha in self._p.stdout:
                if self._fechado:
                    break
                if len(linha) < 1024:
                    try:
                        self._registrar(json.loads(linha))
                    except _FALHAS:
                        continue
        except (OSError, ValueError):
            pass
        finally:
            if not self._fechado:
                with self._trava:
                    self._estado = "Transmissão interrompida · usando REST"
                    self._series.clear()

    def _registrar(self, dado):
        nome, s = dado["name"], dado["s"]
        if nome not in self._mensagens or s not in self.simbolos:
            return
        t = _tempo(dado["t"])
        recebido = c._positivo(dado["at"]) / 1000
        agora = time()
        if t is None or not 0 <= agora - recebido <= 15 or not -3 <= recebido - t <= 15:
            return
        registro = {"ts": t, "recebido": recebido, "preco": c._positivo(dado["p"])}
        if nome == _CB:
            bid, ask = c._positivo(dado["b"]), c._positivo(dado["a"])
            if bid > ask:
                return
            registro.update(bid=bid, ask=ask)
        n = dado["n"]
        if type(n) is not int or not 0 < n <= 1_000_000:
            return
        with self._trava:
            fila = self._series.setdefault((nome, s), deque(maxlen=128))
            if self._fechado or (fila and t < fila[-1]["ts"]):
                return
            fila.append(registro)
            self._mensagens[nome] += n
            self._adiantamento = max(self._adiantamento, t - recebido)
            self._estado = "Transmissão recebida"

    def ultimo(self, nome, s, agora):
        with self._trava:
            if self._fechado:
                return None
            for item in reversed(self._series.get((nome, s), ())):
                if 0 <= agora - item["ts"] <= 15 and 0 <= agora - item["recebido"] <= 15:
                    return item.copy()
        return None

    def resumo(self):
        with self._trava:
            fontes = self._fontes.copy()
            for nome, n in self._mensagens.items():
                ativos = sum(1 for origem, _ in self._series if origem == nome)
                fontes[nome + " · transmissão"] = (
                    f"{n} atualizações · {ativos} pares" if n else "Sem atualização válida"
                )
            return {
                "estado": self._estado,
                "fontes": fontes,
                "mensagens": self._mensagens.copy(),
                "websocket": self._usados,
                "releituras": self._releituras,
                "comparacoes": self._comparacoes,
                "adiantamento_max_s": round(self._adiantamento, 3),
            }


def _encerrar(p, thread):
    try:
        if p.stdin:
            p.stdin.close()
        p.wait(timeout=0.8)
    except (OSError, subprocess.TimeoutExpired):
        try:
            p.kill()
            p.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if thread and thread.is_alive():
        thread.join(timeout=1)
    if p.stdout:
        p.stdout.close()


def iniciar(simbolos):
    fluxo = _ATUAL.get()
    if fluxo and any(s in fluxo.simbolos for s in simbolos):
        fluxo.iniciar()


def aplicar_fluxo(d, agora):
    """Atualiza livro e negócio juntos e só dentro da mesma vela já calculada."""
    fluxo = _ATUAL.get()
    if not fluxo or d.get("classe") != "cripto":
        return False
    x = fluxo.ultimo(_CB, d["simbolo"], agora)
    if not x or x["ts"] <= (_tempo(d.get("instante")) or 0):
        return False
    fim = _tempo(d.get("fim_5m"))
    if fim and not fim <= x["ts"] < fim + 300:
        return False
    if fim and d.get("parcial_5m"):
        # Uma máxima/mínima já observada na mesma vela continua sendo prova
        # de possível toque. Guarde o seu próprio corte, sem fabricar OHLC.
        d.setdefault("parcial_5m_em", d.get("instante"))
    d.update(
        via="WebSocket",
        url=_DOC,
        instante=c._iso(x["ts"]),
        recebido_em=c._iso(x["recebido"]),
        preco=x["preco"],
        bid=x["bid"],
        ask=x["ask"],
    )
    with fluxo._trava:
        fluxo._usados += 1
    return True


def _recuperavel(d, t):
    """Ao virar a vela, nunca simule que a série anterior já contém o novo fechamento."""
    ts = _tempo(d.get("instante"))
    fim = _tempo(d.get("fim_5m"))
    if not ts or not 0 <= t - ts <= 120 or d.get("sessao") not in ("continua", "regular"):
        return False
    if d.get("classe") == "commodity" or d.get("divergencia"):
        return False
    erro = d.get("erro_referencia", d.get("erro"))
    if erro:
        return "Menos de quatro velas" in erro and not fim and t % 300 <= 60
    return bool(fim and 300 <= t - fim < 420)


def reler(bruto, agora):
    """Uma tentativa dirigida na virada. Usar antes do cálculo e do enriquecimento."""
    t = agora.timestamp()
    candidatos = [s for s, d in bruto.items() if s in c._ATIVOS and _recuperavel(d, t)]
    # O limite evita repetir a coleta inteira perto da abertura das bolsas.
    candidatos.sort(key=lambda s: (s not in c.REFERENCIAS, -bruto[s].get("score", 0)))
    fluxo = _ATUAL.get()
    janela = int(t // 300)
    if fluxo:
        candidatos = [s for s in candidatos if (s, janela) not in fluxo._tentativas]
    # Limite estreito na abertura. Para velas comprovadamente vencidas, recarregue o lote afetado.
    expiradas = [s for s in candidatos if bruto[s].get("fim_5m")]
    nomes = list(dict.fromkeys([*expiradas, *candidatos[:24]]))[:300]
    if not nomes:
        return bruto
    if fluxo:
        with fluxo._trava:
            fluxo._releituras += len(nomes)
            fluxo._tentativas.update((s, janela) for s in nomes)
    revisado = bruto.copy()
    for s, novo in c.coletar(nomes).items():
        antes = bruto[s]
        ts = _tempo(novo.get("instante"))
        if ts and ts < _tempo(antes["instante"]):
            novo["erro"] = "O horário da nova cotação retrocedeu."
            if s in c.REFERENCIAS:
                novo["erro_referencia"] = novo["erro"]
        novo["releitura"] = {"instante": antes.get("instante"), "fim_5m": antes.get("fim_5m")}
        revisado[s] = novo
    return revisado


def _comparar(d, nome, x, t):
    ts = _tempo(d.get("instante"))
    if not ts or not d.get("preco"):
        return False
    if not 0 <= t - x["ts"] <= 15 or not 0 <= t - ts <= 15 or abs(x["ts"] - ts) > 15:
        return False
    dif = round(100 * (x["preco"] / d["preco"] - 1), 5)
    d["comparacao"] = {
        "fonte": nome,
        "preco": x["preco"],
        "instante": c._iso(x["ts"]),
        "recebido_em": c._iso(x["recebido"]),
        "diferenca_pct": dif,
        "estado": "Negócios contemporâneos" if nome == _KR else "Negócio IEX · cobertura parcial",
    }
    return True


def _leitura(url, headers):
    # Chaves somente nos headers. Nenhum token em URL, painel, histórico ou subprocessos.
    req = Request(url, headers={**headers, "Accept": "application/json"})
    with build_opener(c._SemRedirecionamento).open(req, timeout=4) as resposta:
        raw = resposta.read(750_001)
        if len(raw) > 750_000:
            raise ValueError
        return json.loads(raw)


def _alpaca(dados, nomes):
    chave = os.getenv("APCA_API_KEY_ID")
    segredo = os.getenv("APCA_API_SECRET_KEY")
    if not chave or not segredo:
        return "Chaves não configuradas"
    ids = [s for s in nomes if dados[s]["classe"] == "acao_us" and re.fullmatch("[A-Z]{1,5}", s)]
    if not ids:
        return "Sem símbolo elegível no lote"
    url = "https://data.alpaca.markets/v2/stocks/snapshots?" + urlencode(
        {"symbols": ",".join(ids), "feed": "iex"}
    )
    obj = _leitura(url, {"APCA-API-KEY-ID": chave, "APCA-API-SECRET-KEY": segredo})
    t = time()
    agora = datetime.fromtimestamp(t, UTC)
    ok = 0
    duplas = 0
    for s in ids:
        try:
            duplas += ofertas6.iex(dados[s], s, obj[s].get("latestQuote"), agora)
            trade = obj[s]["latestTrade"]
            ts = _tempo(trade["t"])
            if ts and trade["x"] == "V":
                ok += _comparar(
                    dados[s],
                    _ALPACA,
                    {"preco": c._positivo(trade["p"]), "ts": ts, "recebido": t},
                    t,
                )
        except _FALHAS:
            continue
    return f"{ok}/{len(ids)} negócios comparáveis · {duplas} ofertas duplas · cobertura IEX"


def _twelve(dados, nomes, fluxo):
    chave = os.getenv("TWELVE_DATA_API_KEY")
    if not chave:
        return "Chave não configurada"
    ok = 0
    ids = [s for s in nomes if s in _FX]
    if not ids:
        return "Sem par elegível no lote"
    for s in ids:
        if s in fluxo._fx:
            continue
        # No máximo uma chamada por par/rodada. Nunca reutilizar a vela para
        # justificar o preço de uma etapa posterior.
        fluxo._fx.add(s)
        url = "https://api.twelvedata.com/time_series?" + urlencode(
            {"symbol": _FX[s], "interval": "1min", "outputsize": 3, "timezone": "UTC"}
        )
        obj = _leitura(url, {"Authorization": "apikey " + chave})
        t = time()
        try:
            meta = obj["meta"]
            if meta["symbol"] != _FX[s] or meta["interval"] != "1min":
                continue
            for item in obj["values"][:3]:
                abertura = datetime.strptime(item["datetime"], "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=UTC
                )
                fim = abertura.timestamp() + 60
                if not 0 <= t - fim <= 90 or abertura.second:
                    continue
                dados[s]["comparacao"] = {
                    "fonte": _TWELVE,
                    "preco": c._positivo(item["close"]),
                    "instante": c._iso(fim),
                    "recebido_em": c._iso(t),
                    "diferenca_pct": None,
                    "estado": "Fechamento indicativo de 1 min · sem comparação de negócios",
                }
                ok += 1
                break
        except _FALHAS:
            continue
    return f"{ok}/{len(ids)} fechamentos de 1 min na primeira consulta"


def _virada(dados, nomes, agora, detalhar):
    """Se a última vela mudou durante o enriquecimento, refaça o recorte afetado."""
    pendentes = {s: dados[s] for s in nomes if _recuperavel(dados[s], agora.timestamp())}
    if not pendentes:
        return False
    import radar

    lote = reler(pendentes, agora)
    novos = {s: nova for s, nova in lote.items() if nova is not pendentes[s]}
    if not novos:
        return False
    # Use as referências para a comparação sem modificar as linhas originais.
    conjunto = {s: d.copy() for s, d in dados.items() if s not in novos}
    radar.medir_mercado({**conjunto, **novos})
    if detalhar:
        detalhes = radar.enriquecer(novos, list(novos))
        for s, d in detalhes.items():
            novos[s].update(d)
    for s, novo in novos.items():
        for campo in ("sentimento_extra", "social"):
            if campo in dados[s]:
                novo[campo] = dados[s][campo]
        dados[s] = novo
    return True


def atualizar_finalistas(dados, opcoes, agora, detalhar=True):
    """In-place. Usar antes de checar novamente a idade e a estrutura do recorte."""
    fluxo = _ATUAL.get()
    if fluxo is None:
        return
    nomes = [
        s
        for s in dict.fromkeys(opcoes)
        if s in dados
        and s in c._ATIVOS
        and not dados[s].get("erro")
        and not dados[s].get("divergencia")
        and dados[s].get("valido") is not False
    ]
    if _virada(dados, nomes, agora, detalhar):
        agora = datetime.now(UTC)
        nomes = [s for s in nomes if not dados[s].get("erro") and not dados[s].get("divergencia")]
    for s in nomes:
        d = dados[s]
        if d.get("classe") != "cripto":
            continue
        t = agora.timestamp()
        fim = _tempo(d.get("fim_5m"))
        if not fim or not 0 <= t - fim < 300:
            continue
        aplicar_fluxo(d, t)
        d.pop("comparacao", None)
        segunda = fluxo.ultimo(_KR, s, t)
        if segunda and _comparar(d, _KR, segunda, t):
            fluxo._comparacoes += 1
    if os.getenv("MESA_ALPACA") == "1" and any(dados[s]["classe"] == "acao_us" for s in nomes):
        try:
            fluxo._fontes[_ALPACA] = _alpaca(dados, nomes)
        except _FALHAS:
            fluxo._fontes[_ALPACA] = "Consulta indisponível"
    if os.getenv("MESA_TWELVE") == "1" and any(s in _FX and s not in fluxo._fx for s in nomes):
        try:
            fluxo._fontes[_TWELVE] = _twelve(dados, nomes, fluxo)
        except _FALHAS:
            fluxo._fontes[_TWELVE] = "Consulta indisponível"
    locais = ofertas6.locais(dados, nomes, datetime.fromtimestamp(time(), UTC))
    if locais is not None:
        fluxo._fontes["Ofertas locais"] = f"{locais} ofertas duplas aceitas"
