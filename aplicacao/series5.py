"""Banco de velas encerradas da V5. Leituras só durante rodadas manuais.

Isola fornecedor, praça, símbolo e período. Uma lacuna permanece ausente.
O SQLite nunca fornece a última cotação, o livro ou um preço de execução.
"""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import gzip
import json
import math
import os
import io
import zlib
from pathlib import Path
import sqlite3
from time import time, monotonic
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException

import cotacoes as c
import quantitativo as q

_ATUAL = ContextVar("arquivo_series5", default=None)
_DIA = 86400
_ERROS = (
    sqlite3.Error,
    ValueError,
    OSError,
    TypeError,
    KeyError,
    OverflowError,
    AttributeError,
    IndexError,
    RecursionError,
)


def _normalizar(linha, passo, corte):
    if not isinstance(linha, (list, tuple)) or len(linha) != 6:
        return None
    t, o, h, l, f, v = linha
    if type(t) != int or not 0 < t <= corte - passo or t % passo:
        return None
    if not all(q.positivo(x) for x in (o, h, l, f)) or not l <= min(o, f) <= max(o, f) <= h:
        return None
    if v is not None and not (type(v) in (int, float) and 0 <= v < 1e24 and math.isfinite(v)):
        return None
    return list(linha)


def _origem(s):
    if s not in c._ATIVOS or s in c.REFERENCIAS:
        raise ValueError("Símbolo fora do universo")
    d = c._inicial(s)
    import mt5xp

    if d["classe"] == "acao_br" and mt5xp.ativo():
        d["fonte"] = "XP MT5"
    return "|".join((s, d["classe"], d["moeda"], d["instrumento"], d["fonte"]))


def _chave(origem, dia, passo, bruto):
    return sha256(f"{origem}|{dia}|{passo}|".encode() + bruto).digest()


def _limite(nome, padrao, alto):
    try:
        return min(alto, max(0, int(os.environ.get(nome, padrao))))
    except ValueError:
        return padrao


class Banco:
    def __init__(self, raiz):
        pasta = Path(raiz) / "dados"
        pasta.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(pasta / "series5.sqlite", timeout=1)
        try:
            with self.db:
                self.db.execute("""CREATE TABLE IF NOT EXISTS paginas(
                    origem TEXT, dia INTEGER, passo INTEGER, conteudo BLOB, hash BLOB,
                    PRIMARY KEY(origem,dia,passo)) WITHOUT ROWID""")
                self.db.execute("DELETE FROM paginas WHERE dia < ?", (int(time()) - 36 * _DIA,))
        except Exception:
            self.db.close()
            raise
        self.restantes = _limite("MESA_1M_PEDIDOS", 12, 60)
        self.segundos = _limite("MESA_1M_SEGUNDOS", 6, 25)
        self.esgotados = set()
        self.danificados = set()
        self.lidos = {}

    def ler(self, s, passo, corte):
        # A mesma rodada pode reler um símbolo após a virada de uma vela.
        # A hora de fechamento e o primeiro conhecimento limitam leituras persistidas.
        origem = _origem(s)
        if (s, passo) not in self.lidos:
            mapa = {}
            rows = self.db.execute(
                "SELECT dia,conteudo,hash FROM paginas WHERE origem=? AND passo=?", (origem, passo)
            )
            for dia, bruto, digest in rows:
                try:
                    if len(bruto) > 500000 or _chave(origem, dia, passo, bruto) != digest:
                        raise ValueError
                    seq = json.loads(bruto)
                    parte = {}
                    for t, visto, vela in seq:
                        if not (
                            type(t) == type(visto) == int
                            and dia <= t < dia + _DIA
                            and not t % passo
                            and t not in parte
                            and t + passo <= visto
                        ):
                            raise ValueError
                        if vela is not None and (
                            not _normalizar(vela, passo, visto) or vela[0] != t
                        ):
                            raise ValueError
                        parte[t] = (visto, vela)
                    mapa.update(parte)
                except _ERROS:
                    self.danificados.add((s, passo, dia))
            self.lidos[s, passo] = mapa
        return {
            t: v
            for t, (visto, v) in self.lidos[s, passo].items()
            if corte - 35 * _DIA <= t <= corte - passo and visto <= corte
        }

    def mesclar(self, s, passo, linhas, corte, visto):
        if passo not in (60, 300) or corte > visto or visto > int(time()) + 1:
            raise ValueError("Recorte inválido")
        origem = _origem(s)
        if (s, passo) not in self.lidos:
            self.ler(s, passo, corte)
        mapa = self.lidos[s, passo]
        sujos = set()
        conflitos = 0
        adicionados = set()
        for row in linhas:
            b = _normalizar(row, passo, corte)
            if not b or b[0] < visto - 35 * _DIA:
                continue
            t = b[0]
            if t in mapa:
                _, barra = mapa[t]
                if barra is None or barra == b:
                    continue
                # Revisão ou duplicata conflitante. Nenhuma versão é promovida.
                conflitos += 1
                adicionados.discard(t)
                b = None
            else:
                adicionados.add(t)
            sujos.add(t // _DIA * _DIA)
            mapa[t] = (visto, b)
        if sujos:
            with self.db:
                for dia in sorted(sujos):
                    seq = [[t, *mapa[t]] for t in range(dia, dia + _DIA, passo) if t in mapa]
                    bruto = json.dumps(seq, separators=(",", ":"), allow_nan=False).encode()
                    self.db.execute(
                        "INSERT OR REPLACE INTO paginas VALUES (?,?,?,?,?)",
                        (origem, dia, passo, bruto, _chave(origem, dia, passo, bruto)),
                    )
        return len(adicionados), conflitos


@contextmanager
def rodada(raiz):
    """Fora deste contexto não há persistência nem buscas de lacunas."""
    banco = None
    if os.getenv("MESA_SERIES5") != "0":
        try:
            banco = Banco(raiz)
        except _ERROS:
            banco = False
    tok = _ATUAL.set(banco)
    try:
        yield banco
    finally:
        _ATUAL.reset(tok)
        if banco:
            banco.db.close()


def importar(origem, destino):
    """Importação local idempotente. Nenhum relatório antigo é reescrito."""
    from radar import _coinbase, _yahoo

    pasta = Path(origem) / "historico"
    banco = Banco(destino)
    ativos = set()
    resumo = dict(rodadas=0, ativos=0, novas=0, conflitos=0, recusadas=0)
    agora = int(time())
    try:
        for arq in sorted(pasta.glob("*.json")):
            try:
                if arq.is_symlink() or arq.stat().st_size > 16_000_000:
                    raise ValueError
                r = json.loads(arq.read_bytes())
                fim = int(q.instante(r["fim"]))
                if not (
                    agora - 35 * _DIA <= fim <= agora
                    and str(r["versao"]).startswith("4.")
                    and r["id"] == arq.stem
                    and r["modo"] in ("coleta", "simulacao")
                ):
                    raise ValueError
                serie = arq.with_suffix(".series.gz")
                if (
                    serie.name != r["arquivo_series"]
                    or serie.is_symlink()
                    or serie.stat().st_size > 40_000_000
                ):
                    raise ValueError
                bruto = serie.read_bytes()
                if sha256(bruto).hexdigest() != r["sha256_series"]:
                    raise ValueError

                with gzip.GzipFile(fileobj=io.BytesIO(bruto)) as g:
                    conteudo = g.read(120_000_001)
                if len(conteudo) > 120_000_000:
                    raise ValueError
                for s, bloco in json.loads(conteudo).items():
                    if s not in c._ATIVOS or s in c.REFERENCIAS:
                        continue
                    d = r["mercado"][s]
                    base = c._inicial(s)
                    if d.get("divergencia") or any(
                        d.get(k) != base[k]
                        for k in ("classe", "moeda", "simbolo", "fonte", "instrumento")
                    ):
                        continue
                    corte = min(int(q.instante(d["instante"])), fim)
                    urls = set(bloco.get("fontes_radar", []))
                    barras = bloco.get("historico_1m", [])
                    if base["classe"] == "cripto":
                        permitidas = set()
                        # A cotação pode ter avançado por WebSocket depois do pedido.
                        # Valide cada URL original sem a consultar e sem ampliar o intervalo.
                        for url in urls:
                            if not isinstance(url, str) or "granularity=60&start=" not in url:
                                continue
                            _, _, periodo = url.partition("&start=")
                            data_a, _, data_b = periodo.partition("&end=")
                            a, b = q.instante(data_a), q.instante(data_b)
                            if (
                                not a
                                or not b
                                or a % 60
                                or b % 60
                                or not 0 < b - a <= 18000
                                or b > fim
                            ):
                                continue
                            a, b = int(a), int(b)
                            if _coinbase(s, 60, a, b) == url:
                                permitidas.update(range(a, min(corte, b), 60))
                        barras = [
                            x for x in barras if _normalizar(x, 60, corte) and x[0] in permitidas
                        ]
                    elif _yahoo(s, 60) not in urls:
                        continue
                    if barras:
                        n, k = banco.mesclar(s, 60, barras, corte, fim)
                        ativos.add(s)
                        resumo["novas"] += n
                        resumo["conflitos"] += k
                resumo["rodadas"] += 1
            except (*_ERROS, EOFError, zlib.error):
                resumo["recusadas"] += 1
    finally:
        banco.db.close()
    resumo["ativos"] = len(ativos)
    return resumo


def paginas(s, pedidos, corte):
    """Reconstrói somente consultas Coinbase inteiras de intervalos históricos."""
    banco = _ATUAL.get()
    cache = {}
    if not banco or c._ATIVOS[s][0] != "cripto":
        return cache
    try:
        por_passo = {}
        for passo, a, b, url in pedidos:
            if passo not in (60, 300) or b > corte - 300 or b - a < 60 * 30:
                continue
            if passo == 300 and b > corte // _DIA * _DIA:
                continue
            if passo not in por_passo:
                por_passo[passo] = banco.ler(s, passo, corte)
            velas = por_passo[passo]
            if all(velas.get(t) for t in range(a, b, passo)):
                cache[url] = [
                    [t, l, h, o, f, v]
                    for t, o, h, l, f, v in (velas[k] for k in range(a, b, passo))
                ]
    except _ERROS:
        banco.danificados.add((s, 0, 0))
    return cache


def analogos(linhas, corte):
    """Mesma seleção causal do Quantitativo, antes de observar a sequência de execução."""
    velas = q.velas_fechadas(linhas, 300, corte)
    if not velas or corte - max(velas) >= 600:
        return []
    tempos = sorted(velas)
    atual = tempos[-1] - 1500
    if len(tempos) < 6 or tempos[-6] != atual:
        return []
    base = q._assinatura([velas[t] for t in tempos[-6:]])
    if not base:
        return []
    livre = 0
    etapas = []
    for i, t in enumerate(tempos):
        if t < livre:
            continue
        if t + 3600 > atual or i + 12 > len(tempos):
            break
        if tempos[i + 11] != t + 3300:
            continue
        if q._semelhante(base, q._assinatura([velas[k] for k in tempos[i : i + 6]])):
            etapas.append(t + 1800)
            livre = t + 3600
    return etapas


def _paginas_alvo(s, corte, velas, comparaveis):
    # Priorizar blocos com mais análogos sem minutos. Desempate por recência.
    cripto = c._ATIVOS[s][0] == "cripto"
    fim = corte // 60 * 60
    largura = 295 * 60 if cripto else 6 * _DIA
    limite = fim - (20 if cripto else 28) * _DIA
    alvos = defaultdict(int)
    for t in comparaveis:
        faltas = [k for k in range(t, t + 1800, 60) if k not in velas]
        for ix in {(fim - k - 1) // largura for k in faltas if limite <= k < fim}:
            alvos[ix] += 1
    for ix in sorted(alvos, key=lambda i: (-alvos[i], i)):
        b = fim - ix * largura
        a = max(limite, b - largura)
        if a < b:
            yield s, a, b


def _buscar(pedido, prazo):
    from radar import _ler_coin, _ler_yahoo, _coinbase, _yahoo

    s, a, b = pedido
    import mt5xp

    if c._ATIVOS[s][0] == "acao_br" and mt5xp.ativo():
        return mt5xp.historico(s, 60, a, b), None, False
    cripto = c._ATIVOS[s][0] == "cripto"
    url = _coinbase(s, 60, a, b) if cripto else _yahoo(s, 60, a, b)
    if monotonic() >= prazo:
        return [], None, False
    try:
        c._ritmo(url)
        resta = prazo - monotonic()
        if resta < 0.15:
            return [], None, False
        req = Request(
            url, headers={"User-Agent": "Mesa-Pesquisa/5.0", "Accept": "application/json"}
        )
        with build_opener(c._SemRedirecionamento).open(req, timeout=min(3, resta)) as resp:
            bruto = resp.read(2_000_001)
        if len(bruto) > 2_000_000:
            raise ValueError
        obj = json.loads(bruto)
        rows = _ler_coin(obj, 60, a, b) if cripto else _ler_yahoo(obj, s, 60, b, a)[0]
        return rows, url, False
    except HTTPError as exc:
        exc.close()
        return [], url, exc.code in (403, 429, 503)
    except (*_ERROS, HTTPException):
        return [], url, False


def _melhorar(banco, filas, saidas, contagens, progresso):
    """Uma alocação por rodada. Limita quantidade, duração de novas buscas e concorrência."""
    if not banco or not banco.restantes or not banco.segundos:
        return
    prazo = monotonic() + banco.segundos
    alvos = []
    # Prioridade circular por instrumento. Na revisão, só reconsultar dados atuais.
    for i in range(max(map(len, filas.values()), default=0)):
        for fila in filas.values():
            if i < len(fila) and len(alvos) < banco.restantes:
                alvos.append(fila[i])
    banco.restantes = 0
    if not alvos:
        return
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0, len(alvos), 3):
            if monotonic() >= prazo:
                break
            jobs = [
                (p[0], pool.submit(_buscar, p, prazo))
                for p in alvos[i : i + 3]
                if c._ATIVOS[p[0]][0] not in banco.esgotados
            ]
            for s, f in jobs:
                linhas, url, limite = f.result()
                if url:
                    contagens[s] += 1
                if limite:
                    banco.esgotados.add(c._ATIVOS[s][0])
                if linhas:
                    saidas[s]["historico_1m"].extend(linhas)
                    saidas[s]["fontes_radar"].append(url)
                if progresso and url:
                    progresso(s)


def ativo():
    return _ATUAL.get() is not None


def _conferir(velas, referencia):
    """Se os cinco minutos fechados contradisserem a barra maior, descarte o bloco."""
    excluidas = 0
    for bloco in referencia:
        inicio = bloco[0]
        minutos = [velas.get(t) for t in range(inicio, inicio + 300, 60)]
        if not all(minutos):
            continue
        reconstruida = [
            minutos[0][1],
            max(m[2] for m in minutos),
            min(m[3] for m in minutos),
            minutos[-1][4],
        ]
        if any(
            abs(v - w) > max(1e-7, abs(w) * 1e-5)
            for v, w in zip(reconstruida, bloco[1:5], strict=True)
        ):
            for t in range(inicio, inicio + 300, 60):
                del velas[t]
            excluidas += 5
    return excluidas


def _unir(anteriores, atuais, corte):
    vistos = anteriores.copy()
    for linha in atuais:
        b = _normalizar(linha, 60, corte)
        if b:
            t = b[0]
            vistos[t] = b if t not in vistos or vistos[t] == b else None
    return vistos


def completar(mercado, saidas, paginas_cache, progresso=None):
    """Conserva o relógio original de cada ativo. Resumos do último minuto exigem leitura atual."""
    from radar import _resumo

    banco = _ATUAL.get()
    if banco is None:
        return
    fontes = {}
    horarios = {}
    filas = {}
    contagens = defaultdict(int)
    for s, d in saidas.items():
        corte = min(int(q.instante(mercado[s]["instante"])), int(time()))
        horarios[s] = corte
        comparaveis = analogos(d["historico_5m"], corte) if not d["divergencia"] else []
        antigas = {}
        if banco:
            try:
                antigas = banco.ler(s, 60, corte)
            except _ERROS:
                banco.danificados.add((s, 60, 0))
        fontes[s] = antigas, comparaveis
        if banco and banco.restantes and comparaveis:
            disponiveis = antigas.keys() | {x[0] for x in d["historico_1m"]}
            filas[s] = list(_paginas_alvo(s, corte, disponiveis, comparaveis))
    _melhorar(banco, filas, saidas, contagens, progresso)
    for s, d in saidas.items():
        anteriores, analog = fontes[s]
        corte = horarios[s]
        falha = not banco
        atuais = d["historico_1m"]
        todos = _unir(anteriores, atuais, corte)
        if banco:
            try:
                visto = int(time())
                banco.mesclar(s, 60, atuais, corte, visto)
                if (c._ATIVOS[s][0] == "cripto" or mercado[s].get("fonte") == "XP MT5") and not d[
                    "divergencia"
                ]:
                    fim_dia = corte if mercado[s].get("fonte") == "XP MT5" else corte // _DIA * _DIA
                    banco.mesclar(
                        s, 300, [b for b in d["historico_5m"] if b[0] < fim_dia], fim_dia, visto
                    )
                falha = any(nome == s for nome, _, _ in banco.danificados)
            except _ERROS:
                falha = True
        validas = {t: v for t, v in todos.items() if v is not None}
        discordantes = _conferir(validas, d["historico_5m"])
        serie = [validas[t] for t in sorted(validas)]
        novos = sum(t not in anteriores for t in validas)
        conflitos = len(todos) - len(serie)
        # Não usar a distância entre a primeira e a última vela, que contaria noites e feriados.
        lacunas = sum(
            t not in validas for b in d["historico_5m"] for t in range(b[0], b[0] + 300, 60)
        )
        inicio = sum(t in validas for t in analog)
        completas = sum(all(k in validas for k in range(t, t + 1800, 60)) for t in analog)
        observacao = []
        if falha:
            observacao.append("Banco local indisponível ou página inválida.")
        if conflitos:
            observacao.append("Conflitos de minuto excluídos.")
        if discordantes:
            observacao.append(
                "Blocos de um minuto incompatíveis com cinco minutos foram descartados."
            )
        if not analog:
            observacao.append("Sem análogos comparáveis.")
        elif completas < 30 or completas / len(analog) < 0.7:
            observacao.append("Poucos análogos com 30 min completos.")
        if banco and c._ATIVOS[s][0] in banco.esgotados:
            observacao.append("Recuperação de lacunas pausada pelo provedor.")
        d["cobertura_1m"] = dict(
            fonte=c._inicial(s)["fonte"],
            barras=len(serie),
            reutilizadas=len(serie) - novos,
            novas=novos,
            conflitos=conflitos,
            discordantes_5m=discordantes,
            lacunas=lacunas,
            analogos=len(analog),
            inicio=inicio,
            completos=completas,
            cobertura_pct=round(completas * 100 / len(analog), 2) if analog else None,
            pedidos=contagens[s],
            paginas_cache=paginas_cache.get(s, 0),
            aviso=" ".join(observacao),
        )
        d["historico_1m"] = serie
        # Só resumir o trecho consecutivo mais recente, sem saltar buracos.
        limite = corte // 60 * 60 - 60
        atuais_ts = {x[0] for x in atuais}
        recentes = []
        if limite in atuais_ts:
            while limite in validas and len(recentes) < 300:
                recentes.append(validas[limite])
                limite -= 60
        d["tempos"]["1m"] = _resumo(list(reversed(recentes)), 60)
        d["cobertura_1m"]["recentes"] = len(recentes)
        if falha or conflitos:
            d["avisos_radar"].extend(observacao)
