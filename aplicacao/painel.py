"""Compilação do painel autônomo e da versão interativa em localhost."""

import json
import secrets
from functools import cache
from pathlib import Path

_ASSETS = Path(__file__).resolve().parent / "assets"

# A ordem faz parte do painel. Os scripts compartilham o mesmo escopo e as
# regras de estilo mais específicas vêm depois das bases de tema e layout.
_SCRIPTS = {
    "base.js": "base/base.js",
    "metricas_b3.js": "paginas/mercado/metricas_b3.js",
    "bolsa_b3.js": "paginas/mercado/bolsa_b3.js",
    "radar.js": "paginas/mercado/radar.js",
    "fontes.js": "paginas/mercado/fontes.js",
    "votacao.js": "paginas/mesa/votacao.js",
    "equipe.js": "paginas/mesa/equipe.js",
    "carteira_fantasma.js": "paginas/pesquisa/carteira_fantasma.js",
    "laboratorio.js": "paginas/pesquisa/laboratorio.js",
    "historico.js": "paginas/pesquisa/historico.js",
    "inteligencia.js": "componentes/inteligencia.js",
    "treino.js": "paginas/pesquisa/treino.js",
    "monitor.js": "componentes/monitor.js",
    "pulso.js": "paginas/mercado/pulso.js",
    "central5.js": "paginas/mesa/central5.js",
    "mesa6.js": "paginas/mesa/mesa6.js",
    "mesa7.js": "paginas/mesa/mesa7.js",
    "banco_xp.js": "paginas/mesa/banco_xp.js",
    "conta_demo.js": "paginas/demo/conta_demo.js",
    "pesquisa8.js": "paginas/demo/pesquisa8.js",
    "carteira_demo.js": "paginas/demo/carteira_demo.js",
    "aplicativo.js": "base/aplicativo.js",  # Instala a navegação ao final.
}
_ESTILOS = {
    "painel.css": "estilos/painel.css",
    "estudio.css": "estilos/estudio.css",
    "pulso.css": "estilos/pulso.css",
    "central5.css": "estilos/central5.css",
    "mesa6.css": "estilos/mesa6.css",
    "mesa7.css": "estilos/mesa7.css",
    "carteira_demo.css": "estilos/carteira_demo.css",
    "bolsa_b3.css": "estilos/bolsa_b3.css",
    "pesquisa8.css": "estilos/pesquisa8.css",
}
_RECURSOS = {"painel.html": "base/painel.html", **_SCRIPTS, **_ESTILOS}


# Congela os recursos da versão carregada na primeira renderização do servidor.
# Uma coleta em curso não pode combinar um índice antigo e scripts de outra versão.
@cache
def _recurso(nome: str) -> str:
    """Resolve apenas recursos do mapa. O HTML final continua portátil."""
    return (_ASSETS / _RECURSOS[nome]).read_text(encoding="utf-8")


def _dados(valor):
    texto = json.dumps(valor, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (
        texto.replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
        .replace("__GERACAO__", r"\u005f_GERACAO__")
    )


# Só o painel de leitura recebe este recorte. Preços, fontes e séries brutas
# continuam nos arquivos originais do motor. Preserve zeros, inclusive no volume.
_CAMPOS_RADAR = frozenset(
    """amostra_horario atr_14 aviso avisos_radar benchmark classe derivativos erro fase
    fim_5m fonte forca_relativa idade_s instante instrumento leitura livro moeda motivo
    ohlcv_5m perfil_volume posicionamento preco regime score selecionado sentimento_extra
    serie_5m simbolo somente_referencia tempos url valido variacao_15m_pct viabilidade
    fechamento_anterior sessao inicio_sessao fim_sessao volume_horario volume_relativo vwap via recebido_em comparacao bid ask oferta6 oferta7 oferta_em plano5 cobertura_1m""".split()
)


def _exibir(d):
    resumo = {k: v for k, v in d.items() if k in _CAMPOS_RADAR and v is not None and v != ""}
    if resumo.get("serie_5m"):
        resumo.pop("ohlcv_5m", None)
    return resumo


def _pesquisa_publica(raiz, rodada):
    """Carrega o estudo de custos vinculado ao retrato, sem tocar nas carteiras."""
    ident = rodada.get("id", "")
    if (
        not isinstance(ident, str)
        or len(ident) != 22
        or not ident.isascii()
        or not ident.isalnum()
        or rodada.get("modo") != "simulacao"
    ):
        return None
    arquivo = raiz / "dados" / "pesquisa_publica" / (ident + ".json")
    try:
        if arquivo.stat().st_size > 128 * 1024:
            return None
        estudo = json.loads(arquivo.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(estudo, dict) or not rodada.get("sha256_series"):
        return None
    if any(estudo.get(k) != rodada.get(k) for k in ("id", "versao", "sha256_series")):
        return None
    return estudo if isinstance(estudo.get("historico"), list) else None


def _recorte(rodada):
    estudo = _pesquisa_publica(_ASSETS.parent, rodada)
    return {
        **rodada,
        **({"pesquisa_publica8": estudo} if estudo else {}),
        "mercado": {s: _exibir(d) for s, d in rodada.get("mercado", {}).items()},
    }


def _professor(professor):
    """Exibe apenas o inventário de armazenamento, sem caminhos da máquina."""
    if not isinstance(professor, dict):
        return professor or {}
    db = professor.get("banco7")
    if not isinstance(db, dict) or not isinstance(db.get("parquet"), dict):
        return professor
    campos = ("disponivel", "arquivos", "externo", "acessivel", "copias", "livre_gib")
    arquivo = {k: db["parquet"][k] for k in campos if k in db["parquet"]}
    aviso = db["parquet"].get("aviso")
    if isinstance(aviso, str) and aviso:
        # Uma mensagem repassada pelo sistema pode incluir o caminho completo.
        arquivo["aviso"] = (
            "Verifique o acesso ao disco de arquivos e cópias."
            if "\\" in aviso or ":/" in aviso or aviso.startswith("/")
            else aviso
        )
    return {**professor, "banco7": {**db, "parquet": arquivo}}


def renderizar(historico: list[dict], professor=None, token: str = "") -> str:
    """Os dados não são interpretados como HTML ou JavaScript. Nenhum CDN é usado."""
    nonce = secrets.token_urlsafe(20)
    conexao = "'self'" if token else "'none'"
    programa = "\n".join(_recurso(nome) for nome in _SCRIPTS)
    codigo = "const geracaoInicial=" + ("__GERACAO__" if token else "0") + ";\n" + programa
    # O marcador de geração é substituído pelo servidor local ao entregar a tela.
    modelo = _recurso("painel.html").replace("@NONCE@", nonce).replace("@CONEXAO@", conexao)
    css = "\n".join(_recurso(nome) for nome in _ESTILOS)
    modelo = modelo.replace("@CSS@", css).replace("@APP@", codigo)
    fotos = [_recorte(r) for r in historico]
    diferidas = []
    for i, r in enumerate(fotos[:-1]):
        # O HTML continua portátil. Cada rodada histórica pesada é decodificada uma vez, sob demanda.
        corpo = {
            k: r.pop(k)
            for k in (
                "mercado",
                "social",
                "eventos",
                "fila6",
                "laboratorio6",
                "esperas6",
                "diagnosticos",
                "inteligencia7",
                "pulso7",
            )
            if k in r
        }
        r["_adiado5"] = list(corpo)
        diferidas.append(
            f'<script nonce="{nonce}" type="application/json" id="foto5-{i}">'
            + _dados(corpo)
            + "</script>"
        )
    pacote = dict(rodadas=fotos, professor=_professor(professor), token=token)
    return modelo.replace("@DADOS@", _dados(pacote)).replace("@FOTOS5@", "".join(diferidas), 1)
