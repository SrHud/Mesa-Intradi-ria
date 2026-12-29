"""Avaliação cronológica das leituras da V6. Sem rede, promoção ou gravação.

A primeira simulação disponível de cada janela define o diagnóstico observável.
O resultado só entra quando uma rodada posterior comprovar as barras fechadas.
As propostas recusadas e os pareceres de direção são estudos distintos.
"""

from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
from statistics import fmean
import gzip
import io
import json
import re
import zlib

import estrategia6
import memoria5
import motor as m
import quantitativo as q

BLOQUEIOS = {
    "dados": "Dado essencial ausente",
    "preco": "Cotação ou horário",
    "agenda": "Agenda ou regime",
    "catalisador": "Fato novo sem confirmação",
    "liquidez": "Liquidez ou spread",
    "fluxo": "Fluxo ou posicionamento",
    "custo": "Custo de execução",
    "espaco": "Espaço até o alvo",
    "gatilho": "Gatilho em espera",
    "risco": "Risco ou exposição",
    "amostra": "Amostra ou cobertura",
    "conflito": "Sinais conflitantes",
    "prazo": "Prazo insuficiente",
    "outro": "Outro impedimento explicitado",
}
MOTIVOS = {**BLOQUEIOS, "alternativa": "Outra opção escolhida", "tese": "Tese apresentada"}
FAIXAS = ("baixa", "moderada", "alta")
_METODO = (
    "A direção é comparada à variação entre a abertura e o fim das seis próximas velas completas "
    "de cinco minutos após a simulação. Estabilidade não conta como acerto de alta ou baixa. "
    "Somente séries posteriores verificadas, do mesmo instrumento, praça e moeda. "
    "Janelas sobrepostas ficam fora por autor, versão e ativo. O intervalo descritivo de 95% "
    "reamostra dias inteiros a partir de cinco datas. Leituras de vários analistas podem tratar "
    "do mesmo ativo. As faixas de confiança são declarações de sustentação da leitura. "
    "Os planos recusados medem separadamente hipóteses prontas sem aprovação, com execução em "
    "um minuto, custos e limites originais. Sem envio de ordens ou promoção automática."
)


def estruturado(d):
    """Recusa motivos duplicados ou incompletos sem inferir dados de uma narrativa."""
    if not isinstance(d, dict):
        return False
    sec = d.get("secundarios")
    principal = d.get("motivo_primario")
    if not isinstance(principal, str) or principal not in MOTIVOS:
        return False
    return (
        isinstance(sec, list)
        and len(sec) <= 2
        and all(isinstance(s, str) and s in BLOQUEIOS and s != principal for s in sec)
        and len(set(sec)) == len(sec)
        and d.get("confianca") in FAIXAS
        and all(
            isinstance(d.get(k), str) and minimo <= len(d[k].strip()) <= 260
            for k, minimo in (
                ("observado", 2),
                ("limite", 1),
                ("reavaliar", 8),
                ("base_confianca", 8),
            )
        )
    )


def _arquivo(raiz, r):
    """Lê apenas os pares id/arquivo válidos, com tamanho e hash conferidos."""
    nome = r.get("id")
    if not isinstance(nome, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", nome):
        raise ValueError("Identificador inválido.")
    base = (Path(raiz) / "historico").resolve()
    arq = base / (nome + ".series.gz")
    if arq.is_symlink() or arq.resolve().parent != base or arq.stat().st_size > 16_000_000:
        raise ValueError("Arquivo inválido.")
    if not r.get("sha256_series") and not r.get("arquivo_series"):
        # registrar() pode ter salvo a rodada, mas ainda não relido seu JSON.
        ref = base / (nome + ".json")
        if ref.is_symlink() or ref.resolve().parent != base or ref.stat().st_size > 16_000_000:
            raise ValueError("Registro inválido.")
        gravado = json.loads(ref.read_bytes())
        if not isinstance(gravado, dict) or any(
            r.get(k) != gravado.get(k) for k in ("id", "fim", "modo", "inicio")
        ):
            raise ValueError("Registro divergente.")
        r = gravado
    bruto = arq.read_bytes()
    if arq.name != r.get("arquivo_series") or sha256(bruto).hexdigest() != r.get("sha256_series"):
        raise ValueError("Hash ou nome incompatível.")
    with gzip.GzipFile(fileobj=io.BytesIO(bruto)) as f:
        corpo = f.read(64_000_001)
    if len(corpo) > 64_000_000:
        raise ValueError("Série acima do limite.")
    dados = json.loads(corpo)
    if not isinstance(dados, dict):
        raise ValueError("Arquivo sem séries.")
    return dados


def _origem(s, d):
    return s, d.get("classe"), d.get("fonte"), d.get("moeda")


def _elegivel(s, d, fim, ate):
    if (
        not d.get("valido")
        or d.get("somente_referencia")
        or d.get("divergencia")
        or d.get("simbolo", s) != s
        or not all(_origem(s, d))
    ):
        return False
    abre = q.instante(d.get("inicio_sessao"))
    fecha = q.instante(d.get("fim_sessao"))
    if abre and fim < abre:
        return False
    if d.get("classe") != "cripto" and fecha is None:
        return False
    return not fecha or ate <= fecha


def _plano(s, d, fim, cfg):
    """Congela a hipótese antes do resultado. Nenhuma espera se torna execução retroativa."""
    item = d.get("estrategia6") or {}
    if (
        item.get("pronto") is not True
        or item.get("executavel") is not True
        or item.get("estado") != estrategia6.PRONTA
        or item.get("tipo_entrada", "imediata") != "imediata"
        or d.get("agenda6")
        or d.get("classe") not in cfg.get("piso_custo_bps", {})
        or item.get("simbolo", s) != s
    ):
        return None
    custo = (item.get("custo") or {}).get("total_bps")
    ts = q.instante(d.get("instante"))
    criado = q.instante(item.get("criado_em"))
    confirmado = q.instante(item.get("confirmado_em"))
    inicio = ceil(fim / 60) * 60
    validade = q.instante(item.get("validade"))
    if (
        not ts
        or not validade
        or (item.get("criado_em") is not None and (not criado or criado > fim))
        or (
            item.get("confirmado_em") is not None
            and (not confirmado or confirmado >= ts or (criado and confirmado <= criado))
        )
        or not 0 <= fim - ts <= cfg.get("idade_max_s", 90)
        or not _elegivel(s, d, fim, validade)
    ):
        return None
    prazo = min(30, int((validade - inicio) // 60))
    if prazo < 1 or not m.numero(d.get("bid")) or not m.numero(d.get("ask")) or d["bid"] > d["ask"]:
        return None
    plano = dict(
        simbolo=s,
        lado=item.get("lado"),
        entrada=item.get("entrada"),
        stop=item.get("stop"),
        alvo=item.get("alvo"),
        custo_bps=custo,
        tipo_entrada="imediata",
        exposicao_pct=1,
        regra=dict(modo="imediata", periodo="", volume_min=None, prazo_min=None),
        limites_execucao={
            k: cfg.get(k) for k in ("desvio_max_bps", "rr_min", "risco_max_pct", "estresse_max_pct")
        },
    )
    if (
        not q.plano_valido(plano)
        or not all(m.numero(x) for x in plano["limites_execucao"].values())
        or estrategia6.bloqueios(plano, d, cfg)
    ):
        return None
    return dict(plano=plano, inicio=inicio, passo=60, ate=inicio + prazo * 60)


def _medir(alvo, barras):
    tempos = range(alvo["inicio"], alvo["ate"], alvo["passo"])
    if any(t not in barras for t in tempos):
        return
    if "plano" in alvo:
        obs = q.desfecho(alvo["plano"], [barras[t] for t in tempos], 60, len(tempos), tempos[0])
        alvo["estado"] = obs["estado"]
        if "r" in obs:
            alvo["r"] = obs["r"]
    else:
        dif = barras[tempos[-1]][3] - barras[tempos[0]][0]
        alvo["acerto"] = int(dif > 0 if alvo["leitura"] == "alta" else dif < 0)
        alvo["estado"] = "medida"


def _desfechos(rodadas, raiz, por_fim):
    # Uma leitura de arquivo por rodada, apenas quando há janelas anteriores em aberto.
    espera = defaultdict(list)
    falhas = 0
    for fim, r in rodadas:
        disponibilidades = {}
        for chave, lista in espera.items():
            origem, passo = chave
            s = origem[0]
            d = r.get("mercado", {}).get(s, {})
            if (
                not lista
                or _origem(s, d) != origem
                or d.get("divergencia")
                or d.get("simbolo", s) != s
            ):
                continue
            ts = q.instante(d.get("instante"))
            if not ts or ts > fim or not any(alvo["ate"] <= ts for alvo in lista):
                continue
            disponibilidades[chave] = ts
        if disponibilidades:
            try:
                base = _arquivo(raiz, r)
            except (ValueError, TypeError, OSError, EOFError, zlib.error, RecursionError):
                falhas += 1
                base = {}
            for chave, ts in disponibilidades.items():
                origem, passo = chave
                dados = base.get(origem[0])
                if not isinstance(dados, dict):
                    continue
                velas = q.velas_fechadas(
                    dados.get("historico_1m" if passo == 60 else "historico_5m"), passo, ts
                )
                for x in espera[chave]:
                    if x["ate"] <= ts:
                        _medir(x, velas)
                espera[chave] = [x for x in espera[chave] if x["estado"] == "pendente"]
        for x in por_fim.pop(fim, []):
            espera[x["origem"], x["passo"]].append(x)
    corte = rodadas[-1][0] if rodadas else 0
    for lista in espera.values():
        for x in lista:
            if x["ate"] <= corte:
                x["estado"] = "lacuna"
    return falhas


def _intervalo(observadas):
    por_dia = defaultdict(Counter)
    for a in observadas:
        c = por_dia[a["dia"]]
        c["n"] += 1
        c["soma"] += a["acerto"]
    if len(por_dia) < 5:
        return None
    dias = [(c["n"], c["soma"]) for c in por_dia.values()]
    rng = Random(6)
    amostras = []
    for _ in range(400):
        pares = rng.choices(dias, k=len(dias))
        amostras.append(100 * sum(b for _, b in pares) / sum(a for a, _ in pares))
    amostras.sort()
    return [round(amostras[i], 2) for i in (9, 389)]


def _pct(n, d):
    return round(100 * n / d, 2) if d else None


def _motivos(lista):
    itens = Counter(x["motivo"] for x in lista if x["motivo"])
    return [dict(nome=MOTIVOS[k], codigo=k, n=n) for k, n in itens.most_common()]


def _resumo(lista, intervalo=True):
    observadas = [x for x in lista if x["estado"] == "medida"]
    n = len(observadas)
    acertos = sum(x["acerto"] for x in observadas)
    return dict(
        leituras=len(lista),
        direcionais=sum(x["leitura"] in ("alta", "baixa") for x in lista),
        avaliadas=n,
        acertos=acertos,
        dias=len({x["dia"] for x in observadas}),
        acerto_pct=_pct(acertos, n),
        intervalo_pct=_intervalo(observadas) if intervalo else None,
        pendentes=sum(x["estado"] == "pendente" for x in lista),
        lacunas=sum(x["estado"] == "lacuna" for x in lista),
        excluidas=sum(x["estado"] in ("invalida", "sobreposta") for x in lista),
    )


def _grupos(lista):
    grupos = defaultdict(list)
    for x in lista:
        grupos[x["grupo"]].append(x)
    resultado = []
    for (classe, sessao, regime), linhas in grupos.items():
        dados = _resumo(linhas, False)
        resultado.append(
            dict(classe=classe, sessao=sessao, regime=regime, n=dados["avaliadas"], **dados)
        )
    return sorted(resultado, key=lambda x: (-x["n"], -x["leituras"]))[:30]


def _recusados(planos):
    liquidos = [x["r"] for x in planos if "r" in x]
    return dict(
        planos=len(planos),
        medidos=len(liquidos),
        positivos=sum(x > 0 for x in liquidos),
        media_r=round(fmean(liquidos), 5) if liquidos else None,
        pendentes=sum(x["estado"] == "pendente" for x in planos),
        inconclusivos=sum("r" not in x and x["estado"] != "pendente" for x in planos),
    )


def _agente(autor, registros):
    linhas = [x for x in registros if x["id"] == autor]
    faixas = [
        dict(nome=f, **_resumo([x for x in linhas if x["faixa"] == f]))
        for f in (*FAIXAS, "sem registro")
    ]
    return dict(
        id=autor,
        nome=memoria5.NOMES[autor],
        motivos=_motivos(linhas),
        faixas=faixas,
        grupos=_grupos(linhas),
        **_resumo(linhas),
    )


def _memoria(versoes):
    if not versoes:
        return {}
    recente = versoes[0]
    agentes = {x["id"]: x for x in recente["agentes"]}
    saida = {}
    for papel in memoria5.NOMES:
        d = agentes.get(papel, {})
        suficientes = d.get("dias", 0) >= 5 and d.get("avaliadas", 0) >= 30
        saida[papel] = dict(
            versao=recente["versao"],
            avaliadas=d.get("avaliadas", 0),
            acerto_pct=d.get("acerto_pct") if suficientes else None,
            intervalo_pct=d.get("intervalo_pct") if suficientes else None,
            amostra="Histórico descritivo, verificar no período posterior."
            if suficientes
            else "Sem base suficiente nesta versão.",
            hipotese=memoria5.ACOES[papel],
        )
    return saida


def revisar(hist, raiz):
    """Agrupa os seis autores por versão. O corte é o fim da última rodada disponível."""
    rodadas = []
    vistos = set()
    for r in hist:
        fim = q.instante(r.get("fim"))
        ident = r.get("id")
        if not fim or r.get("modo") not in ("simulacao", "coleta") or ident and ident in vistos:
            continue
        vistos.add(ident)
        rodadas.append((fim, r))
    rodadas.sort(key=lambda x: x[0])
    blocos = {}
    por_fim = defaultdict(list)
    proxima = {}
    for fim, r in rodadas:
        if r["modo"] != "simulacao":
            continue
        versao = r.get("versao", "sem versão")
        bloco = blocos.setdefault(versao, dict(leituras=[], planos=[], n=0))
        bloco["n"] += 1
        bloco["fim"] = fim
        dia = datetime.fromtimestamp(fim, m.BR).date().isoformat()
        mercado = r.get("mercado") or {}

        def registrar(a, d, s, chave):
            a["origem"] = _origem(s, d)
            k = (versao, chave, a["origem"])
            if not _elegivel(s, d, fim, a["ate"]):
                a["estado"] = "invalida"
            elif a["inicio"] < proxima.get(k, 0):
                a["estado"] = "sobreposta"
            else:
                a["estado"] = "pendente"
                proxima[k] = a["ate"]
                por_fim[fim].append(a)

        for papel, leituras in (r.get("diagnosticos") or {}).items():
            if papel not in m.PAPEIS or not isinstance(leituras, dict):
                continue
            for s, leitura in leituras.items():
                d = mercado.get(s) or {}
                if (
                    not d
                    or not isinstance(leitura, dict)
                    or leitura.get("simbolo", s) != s
                    or leitura.get("leitura") not in memoria5.DIRECOES
                ):
                    continue
                ok = estruturado(leitura)
                reg = dict(
                    id=papel,
                    leitura=leitura["leitura"],
                    dia=dia,
                    estado="sem direção",
                    motivo=leitura.get("motivo_primario") if ok else None,
                    faixa=leitura["confianca"] if ok else "sem registro",
                    grupo=tuple(
                        d.get(k) or "indeterminado" for k in ("classe", "sessao", "regime")
                    ),
                )
                if reg["leitura"] in ("alta", "baixa"):
                    inicio = ceil(fim / 300) * 300
                    reg.update(inicio=inicio, ate=inicio + 1800, passo=300)
                    registrar(reg, d, s, papel)
                bloco["leituras"].append(reg)
        aceitos = {p.get("simbolo") for p in r.get("relatorio", [])}
        aceitos.update(p.get("simbolo") for p in r.get("propostas", []) if p.get("aprovada"))
        for s, d in mercado.items():
            if s in aceitos or not d.get("estrategia6"):
                continue
            plano = _plano(s, d, fim, r.get("politica", {}))
            if plano:
                registrar(plano, d, s, "plano")
                if plano["estado"] == "pendente":
                    bloco["planos"].append(plano)
    falhas = _desfechos(rodadas, raiz, por_fim)
    versoes = []
    for v, b in sorted(blocos.items(), key=lambda x: -x[1]["fim"]):
        itens = b["leituras"]
        resumo = _resumo(itens)
        alertas = []
        if resumo["avaliadas"] < 30 or resumo["dias"] < 5:
            alertas.append(
                "Amostra direcional limitada. Evite comparar agentes ou ajustar a política."
            )
        legados = sum(x["motivo"] is None for x in itens)
        if legados:
            alertas.append(
                f"{legados} leituras sem motivo estruturado. O texto livre não foi classificado."
            )
        if resumo["lacunas"]:
            alertas.append(
                "Faltam velas posteriores verificadas. A próxima rodada pode completar a janela."
            )
        if falhas:
            alertas.append("Existem arquivos ausentes ou inválidos no histórico consultado.")
        versoes.append(
            dict(
                versao=v,
                simulacoes=b["n"],
                agentes=[_agente(k, itens) for k in m.PAPEIS],
                motivos=_motivos(itens),
                grupos=_grupos(itens),
                alertas=alertas,
                recusados=_recusados(b["planos"]),
                legados=legados,
                **resumo,
            )
        )
    return dict(
        versoes=versoes,
        memoria=_memoria(versoes),
        metodo=_METODO,
        legenda=MOTIVOS.copy(),
        falhas_arquivo=falhas,
    )
