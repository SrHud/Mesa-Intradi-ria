"""Continuação de coleta por fontes públicas, sem herdar o ambiente da XP.

O pai valida o ID e copia somente código e configuração estática. Para selecionar
a nova coleta, o filho recebe exclusivamente símbolos conhecidos e duas opções.
Os documentos, cotações e diagnósticos são produzidos de novo, em pasta vazia.
O histórico completo permanece no pai para a conferência de risco antes de salvar.
"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer

import andamento
import cotacoes
import fluxo4
import integracao4
import mesa
import motor as m
import mt5xp
import politicas
import radar
import series5


_ID = re.compile(r"[0-9]{8}T[0-9]{12}Z")
_ERRO = "A coleta selecionada não está disponível no histórico local."
# Lista fechada. Nunca copiar dados, históricos, arquivos locais, cache, ofertas ou bases.
_MODULOS = """analistas andamento apify4 aprendizado atualidade7 auditoria b3_cvm canais4
cobertura4 conector4 contexto3 continuacao8 cotacoes decisao5 estrategia6 evidencia5
fluxo4 fontes gatilhos inteligencia7 integracao4 laboratorio6 memoria5 mesa motor mt5xp
observacao4 ofertas6 operacao6 painel politicas professor6 quantitativo radar repositorio7
reserva_us sentimento series5 social4 social5 treinamento
armazenamento/__init__ armazenamento/banco armazenamento/frio armazenamento/fluxo armazenamento/velas""".split()
_PERFIS = (*m.PAPEIS, "advogado", "auditor", "professor", "quantitativo")


def _privado(d):
    return isinstance(d, dict) and (
        "oferta7" in d
        or "oferta6" in d
        or "XP" in str(d.get("fonte", "")).upper()
        or "MT5" in str(d.get("via", "")).upper()
    )


def _publico(s, d):
    if not isinstance(s, str) or s not in cotacoes._ATIVOS or s in cotacoes.REFERENCIAS:
        return False
    modelo = cotacoes._inicial(s)
    return (
        isinstance(d, dict)
        and d.get("simbolo") == s
        and d.get("classe") == modelo["classe"]
        and d.get("fonte") == modelo["fonte"]
        and d.get("via") in ("REST", "WebSocket")
        and not d.get("somente_referencia")
        and not _privado(d)
    )


def validar_coleta(coleta_id, raiz=None):
    """O navegador não escolhe preços, caminhos, finalistas nem instruções de IA."""
    if not isinstance(coleta_id, str) or not _ID.fullmatch(coleta_id):
        raise ValueError(_ERRO)
    base = Path(raiz or m.BASE)
    pasta = base / "historico"
    arquivo = pasta / (coleta_id + ".json")
    try:
        if (
            pasta.is_symlink()
            or arquivo.is_symlink()
            or arquivo.resolve().parent != base.resolve() / "historico"
        ):
            raise ValueError(_ERRO)
        if arquivo.stat().st_size > 64 * 1024 * 1024:
            raise ValueError(_ERRO)
        r = json.loads(arquivo.read_text(encoding="utf8"))
        if r["id"] != coleta_id or r["modo"] != "coleta" or type(r["amplo"]) is not bool:
            raise ValueError(_ERRO)
        dados = r["mercado"]
        finalistas = r["fila6"]["finalistas"]
        if (
            not isinstance(dados, dict)
            or not isinstance(finalistas, list)
            or len(finalistas) > 20
            or not all(isinstance(s, str) for s in finalistas)
            or len(set(finalistas)) != len(finalistas)
        ):
            raise ValueError(_ERRO)
        # Sem classificar por preço, posição ou pontuação da rodada original.
        nomes = sorted(
            s
            for s in finalistas
            if _publico(s, dados.get(s))
            and dados[s].get("valido") is True
            and dados[s].get("selecionado") is True
            and not dados[s].get("erro")
            and not dados[s].get("divergencia")
        )
        return dict(amplo=r["amplo"], simbolos=nomes, excluidos=len(finalistas) - len(nomes))
    except (OSError, KeyError, TypeError, RecursionError, ValueError):
        raise ValueError(_ERRO) from None


def _ambiente():
    # A sessão local do Codex usa o perfil do sistema. Provedores opcionais, chaves
    # de mercado e extensões da mesa não são herdados.
    permitidos = {
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATH",
        "PATHEXT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "HOME",
        "HOMEDRIVE",
        "HOMEPATH",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROCESSOR_ARCHITECTURE",
        "LANG",
        "LC_ALL",
        "CODEX_HOME",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in permitidos}
    env.update(
        MESA_MT5="0",
        MESA_MT5_IA="0",
        MESA_MT5_BOOK="0",
        MESA_X_ATIVAR="0",
        MESA_ALPACA="0",
        MESA_TWELVE="0",
        MESA_YOUTUBE="0",
    )
    return env


def _copiar(base, pasta, laboratorio):
    recursos = [f"{modulo}.py" for modulo in _MODULOS]
    recursos.extend(f"agentes/{nome}.md" for nome in _PERFIS)
    recursos.extend(("universo.json", "parametros.json", "stream_social.cjs"))
    if laboratorio:
        recursos.append("Experimento.md")
    for nome in recursos:
        origem = base / nome
        destino = pasta / nome
        if origem.resolve() != base.resolve() / nome or not origem.is_file():
            raise RuntimeError("Recurso de execução pública inválido ou ausente.")
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origem, destino)


class _LotePublico(integracao4.Lote):
    """Referências entram no contexto sem ocupar a vaga de um finalista."""

    def escanear(self, amplo, progresso):
        return radar.medir_mercado(cotacoes.coletar(self.nomes, progresso=progresso))

    def ampliar(self, opcoes, dados):
        opcoes[:] = [s for s in opcoes if s in self.permitidos]


def _processar(simbolos, amplo, laboratorio, avisar):
    if (
        os.getenv("MESA_MT5") != "0"
        or os.getenv("MESA_MT5_IA") != "0"
        or mt5xp.ativo()
        or not simbolos
        or len(simbolos) > 20
        or len(set(simbolos)) != len(simbolos)
        or any(s not in cotacoes._ATIVOS or s in cotacoes.REFERENCIAS for s in simbolos)
    ):
        raise RuntimeError("Contexto público inválido.")
    cfg = m.parametros()
    versao, lab = politicas.versoes(cfg)
    mesa.atualidade7.autorizar("simulacao")
    referencias = [radar._referencia(s, cotacoes._inicial(s)) for s in simbolos]
    nomes = list(dict.fromkeys(s for s in [*simbolos, *cotacoes.REFERENCIAS, *referencias] if s))
    with series5.rodada(m.BASE), fluxo4.Rodada(nomes) as fluxo:
        with _LotePublico(nomes, avisar, mesa.agora()) as lote:
            lote.permitidos = set(simbolos)
            bruto, t, docs, status, ambiente = mesa.preparar(cfg, amplo, avisar, True, lote, ())
        # Referências e benchmarks ajudam a medir o regime. Só os nomes
        # originais podem entrar na fila de propostas e na matriz dos autores.
        if mt5xp.ativo() or any(_privado(d) for d in bruto.values()):
            raise RuntimeError("Fonte inesperada na coleta pública.")
        mercado = {s: bruto[s] for s in simbolos if _publico(s, bruto.get(s))}
        faltas = [s for s in simbolos if s not in mercado]
        if faltas:
            avisar(26, "Sem recotação pública verificável · " + ", ".join(faltas))
        social = dict(lote.social)
        social["ativos"] = {s: d for s, d in social.get("ativos", {}).items() if s in mercado}
        r = mesa.consolidar(
            "simulacao",
            amplo,
            [],
            {"memorias": {}},
            avisar,
            laboratorio,
            cfg,
            versao,
            lab,
            None,
            (mercado, t, docs, status, ambiente),
            social,
        )
        r["fluxo"] = fluxo.resumo()
        r["status_fontes"].update(r["fluxo"].get("fontes", {}))
        r["mt57"] = dict(habilitado=False, conectado=False, status="Apenas fontes públicas.")
        r["qualidade7"] = mesa.atualidade7.qualidade(r)
        return r


class _Canal:
    def evento(self, item, fase):
        print(json.dumps([item["n"], item["t"], item["agente"], item["estado"], fase]), flush=True)


def _filho():
    pedido = json.loads(sys.stdin.readline(4096))
    if set(pedido) != {"simbolos", "amplo", "laboratorio"} or Path.cwd().resolve() != m.BASE:
        raise ValueError
    if (
        not m.BASE.name.startswith("mesa-publica-")
        or (m.BASE / "historico").exists()
        or (m.BASE / "dados").exists()
    ):
        raise RuntimeError
    resultado = _processar(**pedido, avisar=andamento.Andamento(_Canal()))
    mesa.gravar_json(m.BASE / "resultado.json", resultado)


def _isolado(simbolos, amplo, laboratorio, avisar):
    pedido = json.dumps(dict(simbolos=simbolos, amplo=amplo, laboratorio=laboratorio))
    with TemporaryDirectory(prefix="mesa-publica-") as nome:
        pasta = Path(nome)
        _copiar(m.BASE, pasta, laboratorio)
        with subprocess.Popen(
            [sys.executable, "-B", "-E", "-s", "-X", "utf8", "continuacao8.py", "--isolada"],
            env=_ambiente(),
            cwd=pasta,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf8",
        ) as filho:
            limite = Timer(2400, filho.kill)
            limite.daemon = True
            limite.start()
            try:
                filho.stdin.write(pedido + "\n")
                filho.stdin.close()
                for linha in filho.stdout:
                    n, texto, agente, estado, fase = json.loads(linha)
                    avisar(min(93, n), texto, agente, estado, fase)
                if filho.wait() != 0:
                    raise RuntimeError(
                        "Análise pública interrompida. Verifique as fontes e a sessão do Codex."
                    )
            finally:
                limite.cancel()
                if filho.poll() is None:
                    filho.kill()
        return json.loads((pasta / "resultado.json").read_text(encoding="utf8"))


def _validar_resultado(r, meta, marco, agora, laboratorio):
    erro = "A análise pública não corresponde à coleta ou à política local."
    permitidos = set(meta["simbolos"])
    inicio = m.hora(r["inicio"])
    fim = m.hora(r["fim"])
    cfg = m.parametros()
    versao, _ = politicas.versoes(cfg)
    mercado = r["mercado"]
    finalistas = r["fila6"]["finalistas"]
    nomes = set(finalistas)
    etapas = r.get("etapas", {})
    experimento = etapas.get("experimento", [])
    if (
        r["modo"] != "simulacao"
        or r["amplo"] is not meta["amplo"]
        or not inicio
        or not fim
        or not marco <= inicio <= fim <= agora
        or r["id"] != inicio.strftime("%Y%m%dT%H%M%S%fZ")
        or r["politica"] != cfg
        or r["versao"] != versao
        or r["mt57"]["habilitado"] is not False
        or r["mt57"]["conectado"] is not False
        or not nomes <= set(mercado) <= permitidos
        or len(nomes) != len(finalistas)
        or nomes != {s for s, d in mercado.items() if d.get("selecionado")}
        or any(not set(ds) <= nomes for ds in r.get("diagnosticos", {}).values())
        or (experimento and not laboratorio)
    ):
        raise ValueError(erro)
    for dados, escopo in (
        (mercado, permitidos),
        (etapas.get("revisao", {}), nomes),
        (etapas.get("encerramento", {}), nomes),
    ):
        for s, d in dados.items():
            if s not in escopo or not _publico(s, d):
                raise ValueError(erro)
            recebido = m.hora(d.get("recebido_em"))
            if d.get("valido") and not (recebido and marco <= recebido <= agora):
                raise ValueError(erro)
    if any(mercado[s].get("valido") is not True or mercado[s].get("divergencia") for s in nomes):
        raise ValueError(erro)
    for lista in (r["propostas"], experimento):
        if any(p["simbolo"] and p["simbolo"] not in nomes for p in lista):
            raise ValueError(erro)
    indisponiveis = {}
    for s in sorted(permitidos - nomes):
        d = mercado.get(s, {})
        indisponiveis[s] = (
            "Sem recotação pública verificável."
            if not d
            else d.get("motivo") or d.get("erro") or "Fora da seleção após a nova triagem."
        )
    r["continuacao8"] = dict(
        **meta,
        modo="publica",
        memoria_privada=False,
        revalidados=finalistas,
        indisponiveis=indisponiveis,
    )
    if indisponiveis:
        r["avisos"].append(
            f"{len(indisponiveis)} dos {len(permitidos)} símbolos públicos ficaram fora da nova seleção."
        )


def _reservas(hist, t):
    dia = t.astimezone(m.BR).date()
    anteriores = []
    for antigo in hist:
        fim = m.hora(antigo["fim"])
        if not fim or fim > t:
            raise ValueError("O relógio local retrocedeu em relação ao histórico.")
        if antigo["modo"] == "simulacao" and fim.astimezone(m.BR).date() == dia:
            for p in antigo["relatorio"]:
                if not p["simbolo"] or not m.numero(p["perda_pct"]) or not m.hora(p["validade"]):
                    raise ValueError("Reserva de risco inválida no histórico local.")
                anteriores.append(p)
    return anteriores


def _controle_local(r, hist, agora):
    """O processo isolado não vê reservas. A revisão local só pode retirar aprovações."""
    inicio = m.hora(r["inicio"])
    cfg = r["politica"]
    anteriores = _reservas(hist, inicio)
    posicoes = [[p["simbolo"], p["perda_pct"], p["validade"]] for p in anteriores]
    etapas = r.get("etapas", {})
    ctx = dict(
        cfg=cfg,
        ambiente=r["contexto"],
        inicio=inicio,
        agora=agora,
        posicoes=posicoes,
        perdas=max(politicas.sequencia(hist, inicio), politicas.sequencia(hist, agora)),
        versao_lab=politicas.versoes(cfg)[1],
    )
    rev = etapas.get("revisao", {})
    final = etapas.get("encerramento", {})

    def conferir(lista):
        aceitas = [p for p in lista if p.get("aprovada") is True and p["simbolo"]]
        if not aceitas:
            return []
        for p in lista:
            if not p["simbolo"]:
                continue
            if p.get("aprovada") is not True and not p["vetos"]:
                p["vetos"].append("Sem aprovação na avaliação pública.")
            if inicio.astimezone(m.BR).date() != agora.astimezone(m.BR).date():
                p["vetos"].append("Mudança de dia durante a revalidação.")
        correlacoes = politicas.correlacionados(
            r["mercado"],
            [*[p["simbolo"] for p in lista if p["simbolo"]], *[x[0] for x in posicoes]],
        )
        for etapa, dados in (("abertura", r["mercado"]), ("revisao", rev), ("final", final)):
            mesa.risco_renovado(aceitas, dados, ctx, correlacoes, etapa)
        for p in aceitas:
            mesa.operacao6.conferir(p, final, agora, inicio, "decisão")
            mesa.evidencia5.provas_finais(p, agora, final.get(p["simbolo"], {}))
        return m.decidir(lista, r["mercado"], rev, final, inicio, agora, cfg, anteriores)

    r["relatorio"] = conferir(r["propostas"])
    experimento = etapas.get("experimento")
    if experimento:
        conferir(experimento)
        r["lab"] = politicas.laboratorio(experimento, politicas.variante(ctx))
    elif not r.get("lab", {}).get("segunda_votacao"):
        r["lab"] = politicas.laboratorio(r["propostas"], ctx)
    r["fim"] = m.iso(agora)


def executar_publica(coleta_id, amplo, progresso, laboratorio=False):
    """Continua uma coleta do disco em uma simulação pública explicitamente solicitada."""
    raiz = m.BASE
    if type(amplo) is not bool or type(laboratorio) is not bool:
        raise ValueError("Opções inválidas.")
    avisar = andamento.Andamento(progresso)
    with mesa.exclusivo(raiz):
        meta = validar_coleta(coleta_id, raiz)
        if not meta["simbolos"] or meta["amplo"] is not amplo:
            raise ValueError("Coleta sem finalistas públicos ou com universo diferente.")
        avisar(3, "Conferindo reservas locais sem enviar histórico", "professor", "ativo")
        hist = mesa.historico(raiz)
        _reservas(hist, mesa.agora())
        mesa.atualizar_estudos(hist, raiz, False)
        avisar(
            6,
            f"Recotando {len(meta['simbolos'])} símbolos em ambiente público isolado",
            "professor",
            "concluido",
        )
        marco = mesa.agora()
        r = _isolado(meta["simbolos"], amplo, laboratorio, avisar)
        avisar(93, "Conferindo origem, prazos, exposição e orçamento locais", fase="Decisão")
        agora = mesa.agora()
        _validar_resultado(r, meta, marco, agora, laboratorio)
        r["origem_coleta"] = coleta_id
        _controle_local(r, hist, agora)
        avisar(94, f"Salvando análise pública · {len(r['relatorio'])} aprovações.", fase="Arquivo")
        r["segundos_acumulados"] = avisar.tempos.copy()
        r["progresso_eventos"] = list(avisar.eventos)
        mesa.registrar(raiz, r)
        hist.append(r)
        avisar(95, "Atualizando a memória e o laboratório", "professor", "ativo")
        prof = mesa.atualizar_estudos(hist, raiz)
        avisar(96, "Estudos atualizados", "professor", "concluido")
        return mesa.finalizar_local(raiz, "simulacao", hist, prof, [], avisar, consultar=False)


if __name__ == "__main__":
    if sys.argv[1:] != ["--isolada"]:
        raise SystemExit("Inicie a análise no painel local.")
    _filho()
