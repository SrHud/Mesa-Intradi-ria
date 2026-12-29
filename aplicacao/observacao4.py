"""Estudo observacional dos alertas da V4 com as séries já guardadas pela mesa."""

import gzip
import io
import json
import re
import zlib
from collections import OrderedDict
from hashlib import sha256
from math import floor
from statistics import fmean
from threading import Lock

import quantitativo as q

_JANELAS = (5, 15, 30)
_MAX_RODADAS = 60
_MAX_LINHAS = 40
_MINUTOS = OrderedDict()
_LOCK = Lock()
_METODO = (
    "Até 60 rodadas recentes da V4. Apenas selecionados válidos, sem janelas sobrepostas por ativo. "
    "Controle sem alerta e com pelo menos cinco menções no período anterior. Preço inicial na primeira "
    "abertura de um minuto após a observação, comparado aos fechamentos de 5, 15 e 30 minutos da mesma "
    "sessão. Média da magnitude percentual, sem direção, custos ou indício de causalidade. "
    "Só há desfecho se uma coleta posterior guardar todas as velas necessárias."
)


def _series(raiz, r):
    """Somente barras de um minuto. Não confiar em caminhos guardados nos registros."""
    digest = r.get("sha256_series")
    if not digest and not r.get("arquivo_series"):
        # A rodada em memória ainda não foi reaberta do disco.
        return r["mercado"]
    nome = r["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", nome):
        raise ValueError("Identificador inválido")
    base = (raiz / "historico").resolve()
    arq = (base / (nome + ".series.gz")).resolve()
    if arq.parent != base or arq.name != r.get("arquivo_series") or arq.stat().st_size > 16_000_000:
        raise ValueError("Arquivo inválido")
    bruto = arq.read_bytes()
    if sha256(bruto).hexdigest() != digest:
        raise ValueError("Série incompatível")
    # Revalidar o arquivo em toda consulta. O índice em memória evita reabrir
    # o histórico de cinco minutos das mesmas rodadas. Até 15 MB por processo.
    with _LOCK:
        if digest in _MINUTOS:
            _MINUTOS.move_to_end(digest)
            return json.loads(_MINUTOS[digest])
    with gzip.GzipFile(fileobj=io.BytesIO(bruto)) as f:
        dados = f.read(64_000_001)
    if len(dados) > 64_000_000:
        raise ValueError("Série acima do limite")
    origem = json.loads(dados)
    if not isinstance(origem, dict):
        raise TypeError("Conteúdo de série inválido")
    series = {
        s: {"historico_1m": v["historico_1m"]}
        for s, v in origem.items()
        if isinstance(v, dict) and v.get("historico_1m")
    }
    compacto = json.dumps(series, separators=(",", ":")).encode()
    if len(compacto) <= 250_000:
        with _LOCK:
            _MINUTOS[digest] = compacto
            if len(_MINUTOS) > _MAX_RODADAS:
                _MINUTOS.popitem(last=False)
    return series


def _sessao(d, instante):
    if not d.get("valido") or d.get("erro") or d.get("divergencia") or d.get("somente_referencia"):
        return None
    inicio, fim = q.instante(d.get("inicio_sessao")), q.instante(d.get("fim_sessao"))
    if not inicio or inicio > instante:
        return None
    if d.get("classe") == "cripto" and d.get("sessao") == "continua":
        # O coletor usa a virada UTC como limite do dia de cripto.
        fim = min(fim or inicio + 86400, inicio + 86400)
    elif d.get("sessao") != "regular" or not fim:
        return None
    if instante >= fim or not d.get("fonte") or not d.get("moeda"):
        return None
    return d.get("classe"), d["fonte"], d["moeda"], inicio, fim


def _comparavel(dado):
    x = dado.get("x") or {}
    for origem, campo in ((dado, "mencoes"), (x, "atual")):
        if not isinstance(origem, dict):
            continue
        n, base = origem.get(campo), origem.get("anterior")
        if type(n) is int and type(base) is int and n >= 0 and base >= 5:
            return True
    return False


def _resultado(barras, inicio, minutos):
    tempos = range(inicio, inicio + 60 * minutos, 60)
    if all(t in barras for t in tempos):
        return round(100 * (barras[tempos[-1]][3] / barras[inicio][0] - 1), 6)
    return None


def _medir(linha, sessao, serie, corte):
    inicio = q.instante(linha["base_em"])
    barras = q.velas_fechadas(serie, 60, min(corte, sessao[-1]))
    for m in _JANELAS:
        k = str(m)
        if linha["retornos"][k] is not None or inicio + 60 * m > min(corte, sessao[-1]):
            continue
        linha["retornos"][k] = _resultado(barras, int(inicio), m)


def _resumo(linhas, m):
    grupos = {True: [], False: []}
    for linha in linhas:
        x = linha["retornos"][str(m)]
        if x is not None:
            grupos[linha["alerta"]].append(abs(x))
    a, b = grupos[True], grupos[False]
    return {
        "minutos": m,
        "alertas": len(a),
        "controle": len(b),
        "media_abs_alertas": round(fmean(a), 6) if a else None,
        "media_abs_controle": round(fmean(b), 6) if b else None,
    }


def revisar(hist, raiz, agora):
    """Mede sem alterar o histórico, sem rede e sem incluir a própria coleta no resultado."""
    agora = q.instante(agora)
    if not agora:
        raise ValueError("Corte sem fuso verificável")
    rodadas = []
    for r in hist:
        inicio, fim = q.instante(r.get("inicio")), q.instante(r.get("fim"))
        if (
            str(r.get("versao", "")).startswith(("4.","5.","6.","7.", "8."))
            and r.get("modo") in ("coleta", "simulacao")
            and inicio
            and fim
            and inicio <= fim <= agora
            and isinstance(r.get("mercado"), dict)
        ):
            rodadas.append((inicio, fim, r))
    rodadas.sort(key=lambda x: x[0])
    linhas, avisos, pendentes, ultima_base = [], [], {}, {}
    for inicio, fim, r in rodadas[-_MAX_RODADAS:]:
        dados = r["mercado"]
        # Carregar cada arquivo uma única vez, apenas quando houver uma janela vencida.
        series = None
        for (s, base), (linha, sessao) in list(pendentes.items()):
            faltam = [
                m for m in _JANELAS if linha["retornos"][str(m)] is None and base + 60 * m <= sessao[-1]
            ]
            if not faltam or inicio >= sessao[-1] or inicio - base > 6 * 3600:
                del pendentes[s, base]
                continue
            d = dados.get(s, {})
            selo = q.instante(d.get("instante"))
            if (
                not selo
                or selo > inicio
                or selo < base + 60 * min(faltam)
                or d.get("simbolo", s) != s
                or _sessao(d, inicio) != sessao
            ):
                continue
            if series is None:
                try:
                    series = _series(raiz, r)
                except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error):
                    avisos.append(
                        "Arquivo de séries ausente, incompatível ou corrompido. Janela ignorada."
                    )
                    series = {}
            valores = series.get(s)
            if isinstance(valores, dict):
                _medir(linha, sessao, valores.get("historico_1m"), selo)
        social = r.get("social") or {}
        if not isinstance(social, dict) or not isinstance(social.get("ativos"), dict):
            continue
        observacao = q.instante(social.get("consultado_em"))
        if not observacao or observacao > fim:
            continue
        ponto = max(inicio, observacao)
        base = (floor(ponto / 60) + 1) * 60
        for s, dado in sorted(social.get("ativos", {}).items()):
            d = dados.get(s, {})
            ts = q.instante(d.get("instante"))
            if (
                not d.get("selecionado")
                or not isinstance(dado, dict)
                or d.get("simbolo", s) != s
                or not ts
                or not 0 <= ponto - ts <= 90
            ):
                continue
            alerta = dado.get("alerta")
            if type(alerta) is not bool or (not alerta and not _comparavel(dado)):
                continue
            sessao = _sessao(d, ponto)
            if not sessao or base + 300 > sessao[-1]:
                continue
            if s in ultima_base and base < ultima_base[s] + 1800:
                continue
            linha = {
                "simbolo": s,
                "inicio": q.horario(ponto),
                "base_em": q.horario(base),
                "alerta": alerta,
                "retornos": {str(m): None for m in _JANELAS},
            }
            linhas.append(linha)
            pendentes[s, base] = linha, sessao
            ultima_base[s] = base
    for linha in linhas:
        n = sum(x is not None for x in linha["retornos"].values())
        if n == 3:
            linha["motivo"] = "Três janelas completas."
        elif q.instante(linha["base_em"]) + 300 > agora:
            linha["motivo"] = "Aguardando o primeiro fechamento de cinco minutos."
        else:
            linha["motivo"] = (
                f"{n}/3 janelas. Faltam velas contínuas de coleta posterior na mesma sessão."
            )
    resumo = [_resumo(linhas, m) for m in _JANELAS]
    insuficiente = any(min(j["alertas"], j["controle"]) < 30 for j in resumo)
    if insuficiente:
        avisos.insert(0, "Amostra insuficiente. Há janelas com menos de 30 registros em algum grupo.")
    return {
        "linhas": linhas[-_MAX_LINHAS:][::-1],
        "resumo": resumo,
        "metodo": _METODO,
        "avisos": list(dict.fromkeys(avisos)),
        "amostra_insuficiente": insuficiente,
    }
