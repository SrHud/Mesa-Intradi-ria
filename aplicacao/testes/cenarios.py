"""Amostras fictícias e determinísticas para validar a mesma orquestração da aplicação."""

import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analistas as a
import aprendizado
import fontes
import mesa
import motor as m
import inteligencia7
import radar

T = datetime(2026, 1, 15, 15, 2, 20, tzinfo=UTC)
SIMBOLOS = ("ORLA", "BRISA", "NORTE", "VILA", "PRISMA", "ATLAS")
TESES = (
    "O preço superou a faixa anterior com participação acima da mediana. A hipótese exige defesa do rompimento.",
    "A curva de juros fictícia cedeu e ainda há espaço até a resistência. A agenda não coincide com a janela de estudo.",
    "A companhia revisou a expectativa de vendas. A primeira alta foi parcialmente devolvida.",
    "A resistência da sessão foi superada e o preço voltou ao ponto de teste.",
    "A pressão vendedora perdeu força. O desequilíbrio pode se desfazer se o suporte se mantiver.",
    "A distância à invalidação preserva o orçamento simulado, mesmo com custos maiores.",
)
OBJ = {
    (0, 1): "O comunicado está previsto antes do final da janela. Ainda falta confirmar o horário.",
    (2, 3): "A primeira resistência limita o movimento antes do alvo de 103.",
    (2, 4): "A mudança de posicionamento não foi confirmada no mercado à vista.",
    (3, 0): "O volume recuou no teste do rompimento.",
    (3, 2): "A publicação do emissor pode mudar a tese antes da saída.",
    (3, 5): "O spread oscilou acima do custo estimado.",
    (4, 0): "A aceleração do movimento não se sustenta nas últimas três barras.",
    (5, 4): "Há concentração alta nas posições compradas.",
}
JUSTIFICATIVAS = (
    "A amplitude recente sustenta a continuação até a próxima faixa de oferta.",
    "O próximo evento confirmado está fora da janela simulada.",
    "A revisão do emissor foi publicada antes do último impulso observado.",
    "O suporte fictício em 99 segue íntegro e há espaço até o alvo.",
    "O posicionamento no derivativo converge com o movimento observado no preço à vista.",
    "A exposição de 5% resulta em perda planejada de 0,06% após os custos.",
)


def mercado(t):
    saida = {}
    for i, s in enumerate(SIMBOLOS):
        velas = []
        ref = int(t.timestamp()) // 300 * 300
        preco = 100
        for k in range(-242, 0):
            fechamento = round(100 + 0.45 * math.sin(k * 0.56 + i) + 0.12 * math.cos(k * 1.34), 3)
            if k == -1:
                fechamento = 100
            velas.append(
                [
                    ref + k * 300,
                    preco,
                    max(preco, fechamento) + 0.18,
                    min(preco, fechamento) - 0.23,
                    fechamento,
                    (50 + int(abs(math.sin(k * 0.63)) * 120) if k < -1 else 260),
                ]
            )
            preco = fechamento
        d = dict(
            simbolo=s,
            classe="acao_us",
            instrumento="Ação fictícia",
            moeda="USD",
            preco=100,
            bid=99.99,
            ask=100.01,
            instante=m.iso(t - timedelta(seconds=2)),
            url="https://bolsa.invalid/" + s,
            url_candles="https://bolsa.invalid/" + s + "/velas",
            erro="",
            sessao="regular",
            fim_sessao=m.iso(t + timedelta(hours=3)),
            fim_5m=m.iso(datetime.fromtimestamp(ref, UTC)),
            barras=21,
            serie_5m=[v[1:] for v in velas[-21:]],
            ohlcv_5m=[v[1:] for v in velas[-4:]],
            historico_5m=velas,
            variacao_15m_pct=round(100 * (100 / velas[-4][4] - 1), 3),
            volume_relativo=1.82,
            atr_14=0.59,
            volume_horario=1.79,
            amostra_horario=20,
            score=70 - i * 4,
            somente_referencia=False,
            tempos={"5m": radar._resumo(velas, 300)},
            regime="Lateral",
            fase="Continuação",
            selecionado=True,
            derivativos=dict(
                url="https://posicoes.invalid/" + s,
                instante=m.iso(t - timedelta(seconds=2)),
                contratos_abertos=2400,
            ),
        )
        saida[s] = d
    return m.checar(saida, t, m.parametros())


def contexto(t):
    docs = [
        fontes.evento(
            "Calendário fictício",
            "Evento fictício às 18h UTC",
            "https://agenda.invalid/hoje",
            t,
            instante=t - timedelta(minutes=35),
        )
    ]
    docs += [
        fontes.evento(
            "Emissor fictício",
            f"Nota trimestral de {s} às 14h UTC",
            "https://notas.invalid/" + s,
            t,
            s,
            t - timedelta(minutes=20),
        )
        for s in SIMBOLOS
    ]
    return dict(
        agora=t,
        inicio=t,
        docs={e["id"]: e for e in docs},
        posicoes=[],
        memorias={},
        anteriores=[],
        perdas=0,
        cfg=m.parametros(),
        versao="7.exemplo",
        versao_lab="B.exemplo",
        ambiente={
            "regime": "Transição",
            "detalhe": "Cenário fictício com indicadores divergentes.",
        },
    )


def fonte(papel, s, ctx):
    chaves = ["M:preco"]
    if papel == "macro":
        chaves = ["D:" + next(iter(ctx["docs"]))]
    if papel == "noticias":
        chaves = ["D:" + next(e["id"] for e in ctx["docs"].values() if e["simbolo"] == s)]
    if papel == "sentimento":
        chaves.append("P")
    return [dict(chave=k, trecho="", url="", instante="", simbolo=s) for k in chaves]


def cliente(ctx, veto=False):
    def responder(cli, texto, schema, timeout):
        pacote = json.loads(texto.splitlines()[-1])
        papel = next((x for x in m.PAPEIS if a.perfil(x) in texto), None)
        if schema == a.IDEIA:
            i = m.PAPEIS.index(papel)
            s = SIMBOLOS[i]
            r = dict(
                simbolo=s,
                lado="compra",
                entrada=100,
                stop=99,
                alvo=103,
                custo_bps=20,
                exposicao_pct=5,
                tese=TESES[i],
                objecao="",
                fontes=fonte(papel, s, ctx),
                tipo_entrada="imediata",
                padrao="rompimento",
                regra=dict(modo="imediata", periodo="", prazo_min=None, volume_min=None),
                vigiar=[],
                diagnosticos=[
                    dict(
                        simbolo=x,
                        leitura="lateral" if i % 3 == 1 else "alta",
                        fundamento=JUSTIFICATIVAS[i],
                        motivo_primario="tese" if x == s else "alternativa",
                        secundarios=[],
                        observado="Fechamento em 100,00 USD.",
                        limite="Suporte em 99,00 USD.",
                        reavaliar="Se o preço cair abaixo de 99,00 USD.",
                        confianca="moderada",
                        base_confianca="Série simulada com 21 barras completas.",
                        invalida="Perda do patamar de 99 ou falta de volume na sessão.",
                    )
                    for x in SIMBOLOS
                ],
                teste_contrario="Recuo para dentro da faixa anterior.",
                depende_historico=False,
            )
        elif schema == a.CEDULA:
            votos = []
            for p in pacote["apresentacoes"]:
                i = SIMBOLOS.index(p["simbolo"])
                j = m.PAPEIS.index(papel)
                motivo = OBJ.get((i, j), "")
                votos.append(
                    dict(
                        id=p["id"],
                        decisao="vetar" if motivo else "aprovar",
                        motivo=motivo or JUSTIFICATIVAS[j],
                        categoria="merito" if motivo else "",
                        mudou=bool(j % 3 == 1 and not motivo),
                        mudanca="O novo volume observado confirmou a direção da tese."
                        if j % 3 == 1 and not motivo
                        else "O novo retrato manteve a leitura sobre a estrutura inicial.",
                        objecao="",
                        fontes=fonte(papel, p["simbolo"], ctx),
                    )
                )
            r = dict(votos=votos)
        elif schema == a.PERGUNTAS:
            r = dict(
                itens=[
                    dict(
                        id=p["id"],
                        criterio=dict(
                            variavel="preco", sentido="abaixo_ou_igual", limite=99, prazo_min=30
                        ),
                        alternativa="Uma alta do setor pode explicar o impulso sem demanda adicional pelo papel.",
                        teste="Comparar a participação do ativo com a mediana do setor na janela.",
                        pergunta="Se o impulso refletir apenas o movimento geral do setor, que evidência sustenta o rompimento?",
                    )
                    for p in pacote["propostas"]
                ]
            )
        elif schema == a.RESPOSTA:
            p = pacote["tese"]
            r = dict(
                id=p["id"],
                resposta="O ativo reteve o nível de 100 e o volume ficou acima da mediana. A perda de 99 invalida a leitura.",
                fontes=fonte(papel, p["simbolo"], ctx),
            )
        elif schema in (a.PARECERES, a.FECHAMENTO):
            itens = []
            for p in pacote.get("teses", pacote.get("propostas")):
                rejeitar = veto and p["simbolo"] == "BRISA" and "teses" in pacote
                itens.append(
                    dict(
                        id=p["id"],
                        ok=not rejeitar,
                        resumo="O horário ainda depende de verificação."
                        if rejeitar
                        else "Documentos fictícios confrontados com o ativo e a janela do cenário.",
                        pendencias=["A réplica não trouxe o horário da divulgação."]
                        if rejeitar
                        else [],
                    )
                )
                if schema == a.FECHAMENTO:
                    itens[-1]["verificacoes"] = [
                        dict(
                            item=chave,
                            prova=provas[0] if provas else "",
                            motivo="O registro e a hora deste item foram conferidos no cenário fictício.",
                            ok=bool(provas) and not rejeitar,
                        )
                        for chave, provas in p["provas_permitidas"].items()
                    ]
            r = dict(itens=itens)
        else:
            raise AssertionError()
        assert a.validar(r, schema)
        return dict(r, _web=[])

    return responder


def simular(t=T, veto=False, transformar=None, laboratorio=False, etapa=None):
    dados = mercado(t)
    ctx = contexto(t)
    ctx["laboratorio"] = laboratorio
    reg = dict(
        modo="simulacao",
        id=m.iso(t),
        inicio=m.iso(t),
        fim=m.iso(t),
        versao=ctx["versao"],
        mercado=dados,
        avisos=[],
        eventos=list(ctx["docs"].values()),
        status_fontes={
            "Agenda BLS": "4 registros",
            "Agenda Fed": "3 registros",
            "Fed mensal": "1 registros",
        },
        contexto=ctx["ambiente"],
        propostas=[],
        relatorio=[],
    )
    if etapa:
        etapa("abertura", ctx)
    forcar = cliente(ctx, veto)

    def chamada(*args):
        r = forcar(*args)
        return transformar(r, args[2]) if transformar else r

    tempo = [t + timedelta(seconds=40)]

    def renovar(mercado_inicial, ativos, cfg, detalhar):
        tempo[0] = t + timedelta(seconds=80 if detalhar else 100)
        instante = t + timedelta(seconds=60 if detalhar else 100)
        retrato = dict(
            eventos=list(reg["eventos"]), contexto=reg["contexto"], status=reg["status_fontes"]
        )
        if etapa:
            etapa("revisao" if detalhar else "final", retrato)
        return {s: d for s, d in mercado(instante).items() if s in ativos}, instante, retrato

    with (
        patch.object(a, "chamar", side_effect=chamada) as mock,
        patch.object(mesa, "renovar", side_effect=renovar),
        patch.object(mesa, "agora", side_effect=lambda: tempo[0]),
    ):
        sinais = mesa.andamento.Andamento(lambda *args: None)
        sinais(3, "Conferindo o histórico fictício", "professor", "ativo")
        sinais(6, "Histórico de demonstração conferido", "professor", "concluido")
        sinais(7, "Consultando cotações do cenário")
        sinais(18, "Analisando a estrutura dos candidatos")
        reg["inteligencia7"] = inteligencia7.preparar(dados, ctx)
        mesa.simular(reg, "teste", ctx, dados, sinais)
        inteligencia7.revisar(reg, m.hora(reg["fim"]))
        sinais(94, "Registrando o cenário e os pareceres", "professor", "ativo")
        sinais(97, "Resultado da demonstração consolidado", "professor", "concluido")
        sinais(100, "Exemplo concluído")
        reg["progresso_eventos"] = [dict(item, ms=i * 280) for i, item in enumerate(sinais.eventos)]
    reg["sessoes"] = mock.call_count
    return reg


def velas(s, inicio, fim):
    n = SIMBOLOS.index(s)
    for i in range(int((fim - inicio).total_seconds() // 60)):
        high = 103.2 if i == 5 and n % 2 == 1 else 100.3
        low = 98.8 if i == 6 and n in (0, 4) else 99.5
        yield [int(inicio.timestamp()) + i * 60, 100, high, low, 100.2, 150]


def gerar():
    hist = [simular(T, laboratorio=True), simular(T + timedelta(hours=1), True)]
    assert len(hist[0]["relatorio"]) == 1 and not hist[1]["relatorio"], [
        (p["autor"], p["vetos"]) for p in hist[0]["propostas"]
    ]
    prof = aprendizado.revisar(hist, lambda *args: list(velas(*args)), T + timedelta(hours=3))
    for r in hist:
        r["modo"] = "demonstracao"
        r["avisos"] = [
            "O Auditor manteve uma objeção na segunda tese, apesar dos cinco votos."
            if not r["relatorio"]
            else "A segunda hipótese obteve cinco votos e passou em todos os filtros do cenário."
        ]
    h, p = mesa.extrato(hist, prof)
    # Dois papéis inventados ilustram a observação brasileira sem criar propostas.
    for foto in h:
        for ticker, preco, anterior in (("IPES3.SA", 18.90, 18.00), ("MATA4.SA", 24.50, 25.00)):
            foto["mercado"][ticker] = {
                "simbolo": ticker, "classe": "acao_br", "instrumento": "Ação fictícia",
                "moeda": "BRL", "fonte": "Cenário fictício B3", "instante": foto["inicio"],
                "preco": preco, "fechamento_anterior": anterior, "valido": False,
                "sessao": "regular", "motivo": "Exemplo de observação sem oferta verificável.",
            }

    def limpar(obj):
        if isinstance(obj, dict):
            return {k: limpar(v) for k, v in obj.items() if k not in ("url", "url_candles")}
        if isinstance(obj, list):
            return [limpar(v) for v in obj]
        return obj

    mesa.salvar(m.BASE / "Exemplo.html", mesa.renderizar(limpar(h), p))


if __name__ == "__main__":
    gerar()
