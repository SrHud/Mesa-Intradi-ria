"""Ofertas auxiliares, sem criar negócios ou renovar o relógio do ativo.

Opcional. Grave dados/ofertas6.json em UTF-8 por substituição atômica.
Uma linha por símbolo da mesa, com preços numéricos e hora da oferta em UTC.
Exemplo fictício de conteúdo completo do arquivo

[{"simbolo":"PETR4.SA","moeda":"BRL","fonte":"Corretora B3",
  "instante":"2026-12-28T14:30:00Z","bid":35.01,"ask":35.02}]

Use apenas feeds autorizados de ações BR/EUA e câmbio. A origem local é
declarada pelo operador. Não inclua credenciais. Máximo de 512 KiB.
A oferta e o último negócio devem ter até 15 s, com o preço entre as pontas
e spread até 50 pb. A oferta nativa prevalece, seguida por IEX e arquivo.
"""

import json
import re
from pathlib import Path

import motor as m

ARQUIVO = Path(__file__).resolve().parent / "dados" / "ofertas6.json"
_CLASSES = {"acao_br", "acao_us", "forex"}
_IEX = "Alpaca IEX"
_CAMPOS = ("simbolo", "moeda", "fonte", "instante", "bid", "ask")


def valida(d, agora):
    """Sem metadados externos, mantém a validação nativa do motor."""
    if "oferta6" not in d:
        return True
    x = d["oferta6"]
    if not isinstance(x, dict) or d.get("classe") not in _CLASSES:
        return False
    if any(d.get(k) != x.get(k) for k in ("simbolo", "moeda", "bid", "ask")):
        return False
    if not d.get("simbolo") or not d.get("moeda") or x.get("classe") != d["classe"]:
        return False
    fonte = x.get("fonte")
    if (
        not isinstance(fonte, str)
        or not re.fullmatch(r"\w[\w .-]{1,63}", fonte)
        or not any(c.isalpha() for c in fonte)
    ):
        return False
    if x.get("via") == "iex":
        if fonte != _IEX or d["classe"] != "acao_us" or d["moeda"] != "USD":
            return False
        if not all(m.numero(x.get(k)) for k in ("bs", "as")):
            return False
    elif x.get("via") != "arquivo" or fonte.casefold().strip() == _IEX.casefold():
        return False
    marca = x.get("instante")
    if not isinstance(marca, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|\+00:00)", marca
    ):
        return False
    for ts in (m.hora(marca), m.hora(d.get("instante"))):
        if not ts or not 0 <= (agora - ts).total_seconds() <= 15:
            return False
    b, a, p = d.get("bid"), d.get("ask"), d.get("preco")
    if not all(m.numero(n) for n in (b, a, p)):
        return False
    return b < a and b <= p <= a and a - b <= 0.005 * p


def _aplicar(d, x, agora):
    if (
        d.get("valido") is not True
        or d.get("erro")
        or d.get("divergencia")
        or d.get("somente_referencia")
        or any(d.get(k) is not None for k in ("bid", "ask", "oferta6"))
    ):
        return False
    pontas = dict(bid=x["bid"], ask=x["ask"], oferta6=x)
    if not valida({**d, **pontas}, agora):
        return False
    d.update(pontas)
    return True


def iex(d, simbolo, quote, agora):
    if not isinstance(quote, dict) or any(quote.get(k, "V") != "V" for k in ("bx", "ax")):
        return False
    x = dict(
        simbolo=simbolo,
        classe="acao_us",
        moeda="USD",
        via="iex",
        fonte=_IEX,
        instante=quote.get("t"),
        bid=quote.get("bp"),
        ask=quote.get("ap"),
        bs=quote.get("bs"),
        **{"as": quote.get("as")},
    )
    return _aplicar(d, x, agora)


def _unico(pares):
    obj = dict(pares)
    if len(obj) != len(pares):
        raise ValueError("Campo duplicado")
    return obj


def locais(dados, nomes, agora):
    """None se ausente, zero se ilegível ou sem pares aproveitáveis."""
    try:
        with ARQUIVO.open("rb") as f:
            raw = f.read(524289)
        if len(raw) > 524288:
            return 0
        linhas = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unico)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return 0
    if not isinstance(linhas, list):
        return 0
    por_simbolo = {}
    for x in linhas:
        if isinstance(x, dict) and isinstance(s := x.get("simbolo"), str):
            por_simbolo[s] = None if s in por_simbolo else x
    total = 0
    for s in nomes:
        linha = por_simbolo.get(s)
        if linha and s in dados and set(linha) == set(_CAMPOS):
            x = dict(linha, via="arquivo", classe=dados[s].get("classe"))
            total += _aplicar(dados[s], x, agora)
    return total
