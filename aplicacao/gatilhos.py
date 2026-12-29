"""Contrato de entrada comum ao Quantitativo e à carteira fantasma."""

from math import isfinite

MODOS = ("imediata", "toque", "acima", "abaixo", "reteste_acima", "reteste_abaixo")
SCHEMA = dict(
    type="object",
    properties={
        "modo": dict(type="string", enum=[*MODOS, ""]),
        "periodo": dict(type="string", enum=["", "1m", "5m"]),
        "volume_min": dict(type=["number", "null"]),
        "prazo_min": dict(type=["number", "null"]),
    },
    required=["modo", "periodo", "volume_min", "prazo_min"],
    additionalProperties=False,
)
INSTRUCOES = """
Regra executável obrigatória. Para passar, preencha modo e periodo vazios e números null.
Para entrada imediata use modo imediata. Para entrada condicional por toque use toque.
Nesses dois modos, periodo vazio e números null. Para confirmação escolha tipo_entrada
condicional, modo acima ou abaixo (fechamento estrito sobre ou sob a entrada e execução
na abertura seguinte), ou reteste_acima ou reteste_abaixo (mesma confirmação e esperar
novo toque na entrada). Escolha periodo 1m ou 5m. prazo_min é o prazo inteiro em minutos
para confirmar e entrar, até 30 e maior que o período. volume_min em unidades absolutas
da vela de confirmação, positivo e sustentado por dados ou null. Sem volume use null.
A regra é a condição completa. Não adicione exigências extras na tese.
"""


def _positivo(x):
    return type(x) in (int, float) and 0 < x < 1e14 and isfinite(x)


def valida(p):
    r = p.get("regra")
    if not isinstance(r, dict) or set(r) != set(SCHEMA["required"]):
        return False
    modo = r["modo"]
    if modo not in MODOS or not _positivo(p.get("entrada")):
        return False
    if p.get("tipo_entrada") != ("imediata" if modo == "imediata" else "condicional"):
        return False
    prazo, volume = r["prazo_min"], r["volume_min"]
    if modo in ("imediata", "toque"):
        return r["periodo"] == "" and prazo is None and volume is None
    return (
        r["periodo"] in ("1m", "5m")
        and _positivo(prazo)
        and int(r["periodo"][0]) < prazo <= 30
        and prazo == int(prazo)
        and (volume is None or _positivo(volume))
    )


def descrever(p):
    if not valida(p):
        return "Regra inválida."
    r, nivel = p["regra"], p["entrada"]
    modo = r["modo"]
    if modo == "imediata":
        return "Entrar na abertura da próxima vela completa de um minuto."
    if modo == "toque":
        return f"Aguardar primeiro toque em {nivel} antes da expiração."
    sentido = "acima" if modo.endswith("acima") else "abaixo"
    volume = f" e volume ≥ {r['volume_min']}" if r["volume_min"] else ""
    acao = "Aguardar novo toque no nível" if modo.startswith("reteste") else "Entrar na abertura seguinte"
    return (
        f"Fechamento de {r['periodo']} {sentido} de {nivel}{volume}. "
        f"{acao} em até {int(r['prazo_min'])} min. Cancelar se tocar o stop antes da confirmação."
    )


def preparar(p, barras, passo, inicio, decisao=None):
    """Devolve (índice disponível, modo de execução, fim exclusivo, impedimento).

    A primeira vela elegível começa depois da confirmação. O volume é a soma de todas
    as subvelas do período fechado. Uma lacuna impede observar o primeiro sinal.
    """
    n = len(barras)
    if "regra" not in p:
        # Somente cenários simples antigos, sem condição textual ambígua.
        if str(p.get("versao", "")).startswith(("3.","4.","5.","6.","7.", "8.")) or (
            p.get("gatilho") and p.get("tipo_entrada") == "condicional"
        ):
            return 0, "", n, "invalido"
        return 0, p.get("tipo_entrada"), n, None
    if not valida(p):
        return 0, "", n, "invalido"
    r = p["regra"]
    modo = r["modo"]
    if modo in ("toque", "imediata"):
        return 0, p["tipo_entrada"], n, None
    periodo = int(r["periodo"][0]) * 60
    if periodo % passo or inicio % passo:
        return 0, "", n, "lacuna"
    tamanho = periodo // passo
    # O prazo começa na decisão. O arredondamento até a primeira vela inteira
    # não concede tempo extra. Uma abertura precisa de um minuto observável,
    # enquanto um reteste exige a vela completa para verificar o toque no prazo.
    reteste = modo.startswith("reteste")
    atraso = inicio - decisao if decisao is not None else 0
    disponivel = r["prazo_min"] * 60 - atraso
    observacao = passo if reteste else min(60, passo)
    fim = min(n, max(0, int((disponivel - observacao) // passo) + 1))
    primeira = int((-inicio % periodo) // passo)
    for i in range(primeira, fim - tamanho, tamanho):
        bloco = barras[i : i + tamanho]
        # Inclui a fração inicial do período, que pode invalidar o cenário,
        # mas não confirma um fechamento completo.
        for j in range(0 if i == primeira else i, i + tamanho):
            barra = barras[j]
            if barra is None:
                return j, "", n, "lacuna"
            cruzou = barra[2] <= p["stop"] if p["lado"] == "compra" else barra[1] >= p["stop"]
            if cruzou:
                return j + 1, "", n, "cancelada"
        if r["volume_min"] is not None:
            valores = [b[4] if len(b) > 4 else None for b in bloco]
            if any(type(v) not in (int, float) or not 0 <= v < 1e20 for v in valores):
                return i, "", n, "sem_volume"
            if sum(valores) < r["volume_min"]:
                continue
        fecho = bloco[-1][3]
        confirmado = fecho > p["entrada"] if modo.endswith("acima") else fecho < p["entrada"]
        if confirmado:
            execucao = "condicional" if reteste else "imediata"
            return i + tamanho, execucao, fim, None
    return fim, "", fim, "sem_entrada"


def cancelar_abertura(p, abertura):
    """Revalida a execução simulada quando o preço só fica conhecido após o sinal."""
    limites = p.get("limites_execucao")
    if limites is None:
        # Estudos legados e referências mecânicas de treinamento sem dimensionamento.
        return ""
    e = p["entrada"]
    distancia = abs(e - p["stop"])
    if (
        not _positivo(abertura)
        or not _positivo(p.get("exposicao_pct"))
        or not isinstance(limites, dict)
        or not all(
            _positivo(limites.get(k))
            for k in ("desvio_max_bps", "rr_min", "risco_max_pct", "estresse_max_pct")
        )
    ):
        return "Dimensionamento ou limites indisponíveis."
    if abs(abertura - e) > min(e * limites["desvio_max_bps"] / 10000, distancia * 0.25) + e * 1e-12:
        return "Abertura além do desvio admitido."
    custo = p["custo_bps"] / 10000
    d = abs(abertura - p["stop"]) / abertura
    premio = abs(p["alvo"] - abertura) / abertura - custo
    if premio + 1e-12 < limites["rr_min"] * (d + custo):
        return "Retorno líquido insuficiente na abertura."
    if p["exposicao_pct"] * (d + custo) > limites["risco_max_pct"] + 1e-10:
        return "Perda na abertura acima do teto."
    if p["exposicao_pct"] * (2 * d + 1.5 * custo) > limites["estresse_max_pct"] + 1e-10:
        return "Estresse na abertura acima do teto."
    return ""
