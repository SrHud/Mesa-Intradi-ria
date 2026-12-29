"""Indicadores sociais para priorizar a pesquisa, sem voto ou prova de direção.

https://apewisdom.io/api/  ·  https://bsky.network/docs/jetstream/
https://docs.x.com/x-api/posts/counts/introduction
Os intervalos das fontes são distintos e nunca são somados. O X só é consultado
se MESA_X_ATIVAR=1, MESA_X_SIMBOLOS e X_BEARER_TOKEN estiverem configurados.
"""

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

import cotacoes as c

REDDIT = Path(__file__).with_name("dados") / "reddit_agregado.json"
_APE = "https://apewisdom.io/api/v1.0/filter/"
_X = "https://api.x.com/2/tweets/counts/recent?"
_GRUPOS = {"acao_us": "ApeWisdom EUA", "cripto": "ApeWisdom cripto"}
_FALHAS = (
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    HTTPException,
    RecursionError,
    OverflowError,
    subprocess.SubprocessError,
)


def _iso(t):
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _data(s):
    t = datetime.fromisoformat(s)
    if not t.tzinfo:
        raise ValueError
    return t.astimezone(UTC)


def _numero(n):
    if isinstance(n, str) and re.fullmatch(r"[0-9]{1,10}", n):
        n = int(n)
    if type(n) is not int or not 0 <= n <= 10**10:
        raise ValueError
    return n


def _baixar(url, token=None):
    headers = {"User-Agent": "Mesa-Pesquisa/4.0", "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(url, headers=headers)
    with build_opener(c._SemRedirecionamento).open(req, timeout=3) as resposta:
        dados = resposta.read(1_000_001)
    if len(dados) > 1_000_000:
        raise ValueError
    return json.loads(dados)


def _ranking(classe, simbolos):
    """Se o ranking mudar na paginação, não misturar partes de dois recortes."""
    tipo = "all-crypto" if classe == "cripto" else "all-stocks"
    pagina = paginas = 1
    achados, vistos = {}, set()
    limite = monotonic() + 9
    while pagina <= paginas:
        if monotonic() > limite:
            raise TimeoutError
        d = _baixar(_APE + tipo + (f"/page/{pagina}" if pagina > 1 else ""))
        if pagina == 1:
            paginas, total = _numero(d["pages"]), _numero(d["count"])
            if not 1 <= paginas <= 15 or not total:
                raise ValueError
        linhas = d["results"]
        if (
            (_numero(d["pages"]), _numero(d["count"]), _numero(d["current_page"]))
            != (paginas, total, pagina)
            or not isinstance(linhas, list)
            or not 1 <= len(linhas) <= 100
        ):
            raise ValueError
        for linha in linhas:
            t = linha["ticker"]
            if not isinstance(t, str) or not t or t in vistos:
                raise ValueError
            vistos.add(t)
            if classe == "cripto":
                if not t.endswith(".X"):
                    continue
                t = t[:-2] + "-USD"
            if t not in simbolos:
                continue
            anterior = linha.get("mentions_24h_ago")
            achados[t] = (
                _numero(linha["mentions"]),
                None if anterior in (None, "") else _numero(anterior),
                _numero(linha["rank"]),
            )
        pagina += 1
        if pagina <= paginas:
            sleep(0.35)
    if len(vistos) != total:
        raise ValueError
    return achados


def _comparar(n, base):
    """Sinal exploratório de atenção, sem extrapolar crescimento de bases ínfimas."""
    razao = round(n / base, 3) if base else None
    alerta = bool(base is not None and base >= 5 and n >= 2 * base)
    return razao, alerta


def _agregado(agora):
    """Apenas contagens da amostra local. Não juntar com o ranking de 24 horas."""
    if not REDDIT.exists():
        return {}, "Sem amostra importada"
    with REDDIT.open("rb") as f:
        raw = f.read(256001)
    if len(raw) > 256000:
        raise ValueError
    dados = json.loads(raw)
    if not isinstance(dados, list) or len(dados) > 500:
        raise ValueError
    ativos, ignorados = {}, 0
    for d in dados:
        s = d["simbolo"]
        fim = _data(d["fim"])
        if not timedelta(0) <= agora - fim <= timedelta(minutes=30):
            ignorados += 1
            continue
        if s not in c._ATIVOS or s in ativos:
            raise ValueError
        n, originais = _numero(d["mencoes"]), _numero(d["originais"])
        if originais > n:
            raise ValueError
        tom = None
        if d.get("otimistas") is not None and d.get("pessimistas") is not None:
            alta, baixa = _numero(d["otimistas"]), _numero(d["pessimistas"])
            if alta + baixa > n:
                raise ValueError
            # Exige dispersão mínima e pelo menos dez rótulos direcionais observados.
            if n >= 20 and originais >= 0.75 * n and alta + baixa >= 10:
                tom = round(100 * (alta - baixa) / n, 1)
        ativos[s] = dict(
            fim=_iso(fim),
            autores=(
                _numero(d["autores"])
                if n >= 10 and d.get("autores") is not None and 1 <= _numero(d["autores"]) <= n
                else None
            ),
            mencoes=n,
            originais=originais,
            sentimento=tom,
            repeticao_pct=round(100 * (n - originais) / n, 1) if n else None,
            risco_repeticao=(2 * originais <= n) if n >= 10 else None,
        )
    return ativos, f"{len(ativos)} ativos importados · {ignorados} fora da janela"


def _fluxo(simbolos):
    node = shutil.which("node")
    if not node:
        return {}, "Sem Node.js para escuta"
    # O subprocesso não recebe chaves de API nem credenciais do usuário.
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}}
    arquivo = Path(__file__).with_name("stream_social.cjs")
    resultado = subprocess.run(
        [node, str(arquivo)],
        input=json.dumps(simbolos).encode("utf-8"),
        capture_output=True,
        timeout=15,
        check=True,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    d = json.loads(resultado.stdout)
    posts = _numero(d["posts"])
    if d.get("ok") is not True or not posts:
        return {}, "Sem amostra completa · verifique a conexão e o Node.js 22+"
    contagem = {s: _numero(d["totais"][s]) for s in simbolos if s in d["totais"]}
    if any(n > posts for n in contagem.values()):
        raise ValueError
    return dict(
        posts=posts, segundos=10, disponivel=True, totais=contagem
    ), f"{posts} posts em 10 s"


def _x_pares(simbolos):
    if os.getenv("MESA_X_ATIVAR") != "1":
        return [], "Desativado · requer autorização de consumo"
    if not os.getenv("X_BEARER_TOKEN"):
        return [], "Sem credencial"
    configurados = list(
        dict.fromkeys(
            s.strip().upper() for s in os.getenv("MESA_X_SIMBOLOS", "").split(",") if s.strip()
        )
    )
    if not 1 <= len(configurados) <= 7 or any(s not in c._ATIVOS for s in configurados):
        return [], "Configure de 1 a 7 símbolos válidos"
    return [s for s in configurados if s in simbolos], "Nenhum símbolo configurado nesta rodada"


def _x_contar(s, fim):
    # Uma requisição por símbolo. Somente intervalos fechados, sem retuítes.
    inicio = fim - timedelta(minutes=10)
    raiz = s.removesuffix(".SA").removesuffix("-USD")
    termos = {
        "GC=F": '"gold futures"',
        "CL=F": '"WTI crude"',
        "EURUSD=X": "EURUSD",
        "BRL=X": "USDBRL",
        "GBPUSD=X": "GBPUSD",
        "DX-Y.NYB": "DXY",
        "^TNX": '"treasury yield"',
        "^VIX": "$VIX",
    }
    query = termos.get(s, "$" + raiz)
    url = _X + urlencode(
        dict(
            query=query + " -is:retweet",
            granularity="minute",
            start_time=_iso(inicio),
            end_time=_iso(fim),
        )
    )
    dados = _baixar(url, os.environ["X_BEARER_TOKEN"])
    if dados.get("errors") or dados.get("meta", {}).get("next_token") or len(dados["data"]) != 10:
        raise ValueError
    minutos = []
    for i, linha in enumerate(sorted(dados["data"], key=lambda x: _data(x["start"]))):
        t = inicio + timedelta(minutes=i)
        if _data(linha["start"]) != t or _data(linha["end"]) != t + timedelta(minutes=1):
            raise ValueError
        minutos.append(_numero(linha["tweet_count"]))
    if sum(minutos) != _numero(dados["meta"]["total_tweet_count"]):
        raise ValueError
    base, atual = sum(minutos[:5]), sum(minutos[5:])
    razao, alerta = _comparar(atual, base)
    return dict(
        anterior=base, atual=atual, fim=_iso(fim), razao=razao, alerta=alerta, por_minuto=minutos
    )


def _x(simbolos, agora):
    pares, motivo = _x_pares(simbolos)
    if not pares:
        return {}, motivo
    fim = agora.replace(second=0, microsecond=0) - timedelta(minutes=1)
    totais = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        consultas = {pool.submit(_x_contar, s, fim): s for s in pares}
        for tarefa in as_completed(consultas):
            try:
                totais[consultas[tarefa]] = tarefa.result()
            except _FALHAS:
                continue
    return totais, f"{len(totais)}/{len(pares)} contagens válidas · janelas de 5 min"


def _falha(exc):
    if isinstance(exc, HTTPError):
        return f"Indisponível · HTTP {exc.code}"
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "Indisponível · tempo esgotado"
    if isinstance(exc, (OSError, subprocess.SubprocessError)):
        return "Indisponível · falha de conexão ou acesso local"
    return "Resposta incompleta ou inválida"


def coletar(simbolos, progresso=None):
    """Fotografia agregada por rodada solicitada. Nenhuma ação em segundo plano."""
    inicio = datetime.now(UTC)
    simbolos = list(dict.fromkeys(s for s in simbolos if s in c._ATIVOS))
    resultados, fontes = {}, {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        trabalhos = {}
        for classe, nome in _GRUPOS.items():
            grupo = {s for s in simbolos if c._ATIVOS[s][0] == classe}
            if grupo:
                trabalhos[pool.submit(_ranking, classe, grupo)] = nome
        trabalhos[pool.submit(_agregado, inicio)] = "Reddit local"
        if simbolos:
            trabalhos[pool.submit(_fluxo, simbolos)] = "Bluesky"
            trabalhos[pool.submit(_x, simbolos, inicio)] = "X"
        for tarefa in as_completed(trabalhos):
            nome = trabalhos[tarefa]
            try:
                if nome in _GRUPOS.values():
                    valores = tarefa.result()
                    mensagem = f"{len(valores)} códigos encontrados · ranking 24 h"
                else:
                    valores, mensagem = tarefa.result()
                resultados[nome] = valores
                fontes[nome] = mensagem
            except _FALHAS as exc:
                fontes[nome] = _falha(exc)
            if progresso:
                progresso(nome)

    bsky = resultados.get("Bluesky") or dict(disponivel=False, posts=None, segundos=None)
    bsky_n = bsky.pop("totais", {})
    ativos = {}
    for s in simbolos:
        fonte = _GRUPOS.get(c._ATIVOS[s][0])
        n, anterior, rank = resultados.get(fonte, {}).get(s, (None, None, None))
        razao, alerta = _comparar(n, anterior)
        if fonte is None:
            status = "Fora do recorte"
        elif fonte not in resultados:
            status = "Indisponível"
        else:
            status = "Encontrado" if n is not None else "Sem correspondência"
        x = resultados.get("X", {}).get(s)
        reddit = resultados.get("Reddit local", {}).get(s, {})
        alerta = (alerta or bool(x and x["alerta"])) and s not in c.REFERENCIAS
        if alerta:
            atencao = "Investigar"
        elif n is None:
            atencao = status
        elif anterior is None or anterior < 5:
            atencao = "Base insuficiente"
        else:
            atencao = (
                "Mais menções"
                if n > anterior
                else ("Estável" if n == anterior else "Menos menções")
            )
        ativos[s] = dict(
            mencoes=n,
            anterior=anterior,
            razao=razao,
            posicao=rank,
            status=status,
            alerta=alerta,
            atencao=atencao,
            bluesky=bsky_n.get(s),
            x=x,
            reddit=reddit or None,
            sentimento=reddit.get("sentimento"),
            repeticao_pct=reddit.get("repeticao_pct"),
            risco_repeticao=reddit.get("risco_repeticao"),
        )
    return dict(
        inicio=_iso(inicio),
        consultado_em=_iso(datetime.now(UTC)),
        ativos=ativos,
        fontes=dict(sorted(fontes.items())),
        bluesky=bsky,
        cobertura=dict(
            total=len(ativos),
            encontrados=sum(v["mencoes"] is not None for v in ativos.values()),
            alertas=sum(v["alerta"] for v in ativos.values()),
        ),
    )
