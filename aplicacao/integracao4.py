"""Serviços opcionais de leitura. Falhas ficam visíveis e não substituem provas."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import motor as m
import cotacoes
import radar
import apify4
import canais4
import cobertura4
import social4


def canais(agora, nomes, progresso=None):
    try:
        itens, status = canais4.coletar(agora, nomes, progresso)
        itens, status = cobertura4.contingencia(itens, status, agora, nomes)
    except Exception as exc:
        itens, status = [], {"Canais públicos": f"Indisponível ({type(exc).__name__})"}
    try:
        outros, estados = apify4.disponiveis(agora, nomes)
        itens = canais4.deduplicar(itens + outros)
        status.update(estados)
    except (OSError, ValueError, TypeError, KeyError):
        status["Apify"] = "Arquivo local incompatível"
    return itens, status


def fechados(hist, instante, nomes):
    """Reaproveita somente o bloqueio pré-abertura. O instante original nunca é renovado."""
    anteriores = next(
        (
            r
            for r in reversed(hist)
            if r.get("amplo") and str(r.get("versao", "")).startswith(("4.", "5.", "6.", "7.", "8."))
        ),
        None,
    )
    prontos = {}
    if not anteriores:
        return prontos
    for s in nomes:
        import mt5xp

        if mt5xp.ativo() and cotacoes._ATIVOS.get(s, [None])[0] == "acao_br":
            continue
        d = anteriores.get("mercado", {}).get(s, {})
        recebido = m.hora(d.get("recebido_em"))
        abre = m.hora(d.get("inicio_sessao"))
        if (
            s in cotacoes.REFERENCIAS
            or d.get("classe") not in ("acao_br", "acao_us")
            or d.get("sessao") != "fora"
            or d.get("valido") is not False
            or not recebido
            or not abre
            or not timedelta(0) <= instante - recebido < timedelta(minutes=30)
            or not timedelta(minutes=15) < abre - instante < timedelta(hours=18)
        ):
            continue
        q = cotacoes._inicial(s)
        q.update(
            {
                k: d.get(k)
                for k in (
                    "preco",
                    "instante",
                    "sessao",
                    "inicio_sessao",
                    "fim_sessao",
                    "recebido_em",
                )
            }
        )
        q.update(
            erro="Fora da sessão informada pela fonte.",
            via="Calendário em cache",
            aviso="Aguardando a abertura publicada pela fonte. Último preço apenas para referência.",
        )
        prontos[s] = q
    return prontos


class Lote:
    def __init__(self, nomes, avisar, agora, hist=()):
        self.fora = fechados(hist, agora, nomes)
        self.nomes, self.avisar, self.inicio = nomes, avisar, agora
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.social = {}

    def __enter__(self):
        def reportar(nome):
            self.avisar(self.avisar.n, "Leitura concluída · " + str(nome)[:85])

        self.avisar(7, "Abrindo notícias, fluxo de preços e radar social", fase="Coleta")
        self.feeds = self.pool.submit(canais, self.inicio, self.nomes, reportar)
        self.rede = self.pool.submit(social4.coletar, self.nomes, reportar)
        return self

    def __exit__(self, *args):
        self.pool.shutdown(wait=True, cancel_futures=True)

    def escanear(self, amplo, progresso):
        if not self.fora:
            return radar.escanear(amplo, progresso=progresso)
        self.avisar(
            self.avisar.n,
            f"Pré-abertura · {len(self.fora)} bloqueios confirmados na última meia hora",
        )
        ler = [s for s in self.nomes if s not in self.fora]
        bruto = cotacoes.coletar(ler, progresso=progresso)
        return radar.medir_mercado({**bruto, **self.fora})

    def ler(self):
        if not self.social:
            try:
                self.social = self.rede.result()
            except Exception as exc:
                self.social = {
                    "ativos": {},
                    "fontes": {"Radar social": f"Indisponível ({type(exc).__name__})"},
                }
        return self.social

    def ampliar(self, opcoes, dados):
        # No máximo um nome adicional para pesquisa. Não muda a pontuação financeira.
        if not self.rede.done():
            return
        sinais = self.ler().get("ativos", {})
        extras = [
            s
            for s, v in sinais.items()
            if v.get("alerta")
            and s not in opcoes
            and dados.get(s, {}).get("valido")
            and not v.get("risco_repeticao")
        ]
        if extras:
            nome = max(extras, key=lambda s: dados[s].get("score") or 0)
            opcoes.append(nome)
            self.social["pesquisa_adicional"] = nome
            self.avisar(self.avisar.n, "Série adicional por atenção social · " + nome)

    def juntar(self, dados, docs, status):
        sinais = self.ler()
        extras, estados = self.feeds.result()
        docs.extend(extras)
        status.update(estados)
        if self.fora:
            status["Sessões em cache"] = (
                f"{len(self.fora)} bloqueios antes da abertura · nenhuma cotação liberada"
            )
        status.update(sinais["fontes"])
        for s, v in sinais.get("ativos", {}).items():
            if s in dados:
                dados[s]["social"] = dict(
                    v,
                    consultado_em=sinais.get("consultado_em"),
                    uso="Triagem sem valor de prova",
                    janela_mencoes="24h",
                )
        n = sinais.get("cobertura", {}).get("encontrados", 0)
        self.avisar(
            self.avisar.n,
            f"Radar social · {n} códigos com menções · {len(extras)} pistas e eventos",
        )
