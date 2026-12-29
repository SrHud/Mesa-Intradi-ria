"""Leituras privadas e medições reproduzíveis da V6, sem rede nem uso da conta."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import gzip, json, sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analistas as a
import motor as m
import professor6 as professor
import cenarios as c


def diagnostico(s="ABC", **campos):
    d = dict(
        simbolo=s,
        leitura="alta",
        fundamento="Dois fechamentos acima da média.",
        invalida="Retorno abaixo de 100 USD.",
        observado="101 USD às 14h",
        limite="100 USD",
        reavaliar="Nova barra em 5 min abaixo de 100 USD.",
        motivo_primario="catalisador",
        secundarios=["fluxo"],
        confianca="moderada",
        base_confianca="Duas observações válidas.",
    )
    d.update(campos)
    return d


def pacote(s):
    return json.loads(s.splitlines()[-1])


class Contrato(TestCase):
    def test_diagnostico_sem_inferencia_de_palavras(self):
        d = diagnostico()
        self.assertTrue(professor.estruturado(d))
        for mudanca in (
            dict(motivo_primario="x"),
            dict(secundarios=["fluxo", "fluxo"]),
            dict(secundarios=["catalisador"]),
            dict(secundarios=["fluxo", "custo", "preco"]),
            dict(secundarios=["tese"]),
            dict(observado=""),
            dict(base_confianca="..."),
            dict(reavaliar="ver"),
            dict(confianca="99%"),
        ):
            self.assertFalse(professor.estruturado(dict(d, **mudanca)))

    def test_primaria_oculta_score_estrutura_e_memorias_de_outros(self):
        ctx = c.contexto(c.T)
        ctx["ambiente"].update(macro5=[dict(regime="oculto", minutos=15, leitura="oculto")])
        ctx["memorias"] = {"scout": dict(texto="oculto")}
        ctx["professor6"] = dict(
            memoria={
                "macro": dict(hipotese="oculto"),
                "scout": dict(
                    versao=ctx["versao"], hipotese="Revisar força relativa.", selecionado="oculto"
                ),
            }
        )
        d = c.mercado(c.T)["ORLA"]
        d.update(
            agenda6=["Agenda necessária"],
            plano5=dict(estado="oculto", motivo="oculto"),
            estrategia6=dict(
                pronto=False,
                estado="oculto",
                lado="venda",
                niveis=[
                    dict(periodo="5m", barras=10, suporte=99, resistencia=101, motivo="oculto")
                ],
            ),
            tempos={"1m": dict(tendencia="oculto", fechamento=100)},
        )
        antes = deepcopy(d)
        raw = a.pedido("scout", ctx, {"ORLA": d})
        dados = pacote(raw)
        self.assertNotIn("oculto", raw)
        self.assertNotIn("diagnostico_privado", dados)
        self.assertNotIn("apresentacoes", dados)
        item = dados["mercado"]["ORLA"]
        self.assertFalse({"plano5", "estrategia6", "fase", "regime", "score"} & item.keys())
        self.assertEqual(item["niveis"][0]["suporte"], 99)
        self.assertEqual(item["vetos_agenda"], ["Agenda necessária"])
        self.assertAlmostEqual(item["custo"]["total_bps"], 8)
        self.assertEqual(item["tempos"]["1m"]["fechamento"], 100)
        self.assertEqual(dados["memoria_particular"]["hipotese"], "Revisar força relativa.")
        self.assertEqual(antes, d)

    def test_revisao_revela_estrutura_preservando_autoria(self):
        ctx = c.contexto(c.T)
        reg = c.simular()
        ctx["diagnosticos"] = reg["diagnosticos"]
        ctx["base5"] = deepcopy(reg["mercado"])
        ctx["base5"]["BRISA"]["estrategia6"] = {"estado": "Aguardando entrada"}
        t = a.pedido("scout", ctx, reg["mercado"], reg["propostas"])
        v = pacote(t)
        self.assertEqual(len(v["apresentacoes"]), 5)
        self.assertEqual(
            v["mercado"]["BRISA"]["estrutura_inicial"]["estrategia6"]["estado"],
            "Aguardando entrada",
        )
        self.assertTrue(
            all(
                not {"autor", "diagnosticos", "votos", "aprovada"}.intersection(x)
                for x in v["apresentacoes"]
            )
        )
        self.assertEqual(v["diagnostico_privado"], ctx["diagnosticos"]["scout"])

    def test_doze_e_vinte_por_analista_sem_sessoes_extras(self):
        ctx = c.contexto(c.T)
        for n in (12, 20):
            mercado = {f"XYZ{i}": dict(instrumento(c.T), simbolo=f"XYZ{i}") for i in range(n)}
            amostra = c.cliente(ctx)(None, a.pedido("scout", ctx, c.mercado(c.T)), a.IDEIA, 0)
            amostra.pop("_web")
            amostra["diagnosticos"] = [diagnostico(s) for s in mercado]
            amostra["simbolo"] = ""
            self.assertTrue(a.validar(amostra, a.IDEIA))
            respostas = {k: deepcopy(amostra) for k in m.PAPEIS}
            avisos = []
            with patch.object(a, "paralelo", return_value=respostas) as paralelo:
                a.fase(None, ctx, mercado, avisos)
            self.assertEqual(avisos, [])
            paralelo.assert_called_once()
            pedidos = paralelo.call_args.args[1]
            self.assertEqual(set(pedidos), set(m.PAPEIS))
            for raw, schema in pedidos.values():
                self.assertIs(schema, a.IDEIA)
                self.assertEqual(set(pacote(raw)["mercado"]), set(mercado))
            self.assertEqual(sum(map(len, m.leituras(respostas, mercado).values())), 6 * n)

    def test_agenda_distante_preserva_alertas_datas_incertas_e_macro(self):
        ctx = c.contexto(c.T)
        base = dict(simbolo="GLOBAL", agenda=True, agendado_em=m.iso(c.T + timedelta(days=7)))
        ctx["docs"] = {
            k: dict(base, id=k, **extra)
            for k, extra in [
                ("futuro", {}),
                ("critico", dict(critico=True)),
                ("incerto", dict(horario_incerto=True)),
                ("reserva", dict(reserva=True)),
                ("sem_hora", dict(agendado_em=None)),
                ("curto", dict(agendado_em=m.iso(c.T + timedelta(hours=4)))),
            ]
        }
        for papel in ["scout", "macro"]:
            ids = {d["id"] for d in a._documentos(ctx, {"ABC"}, papel)}
            self.assertEqual(ids, set(ctx["docs"]) - ({"futuro"} if papel == "scout" else set()))

    def test_interpretar_nao_admite_marcacao_de_tese_errada(self):
        ctx = c.contexto(c.T)
        raw = c.cliente(ctx)(None, a.pedido("scout", ctx, c.mercado(c.T)), a.IDEIA, 0)
        raw.pop("_web")

        def mensagens():
            return (
                json.dumps(
                    dict(
                        type="item.completed", item=dict(type="agent_message", text=json.dumps(raw))
                    )
                )
                + "\n"
                + json.dumps(dict(type="turn.completed"))
            ).encode()

        self.assertEqual(len(a.interpretar(mensagens(), a.IDEIA)["diagnosticos"]), 6)
        raw["diagnosticos"][0]["motivo_primario"] = "risco"
        with self.assertRaises(ValueError):
            a.interpretar(mensagens(), a.IDEIA)


T = datetime(2026, 12, 28, 14, tzinfo=UTC)


def instrumento(t):
    return dict(
        simbolo="ABC",
        classe="acao_us",
        fonte="Fictícia",
        moeda="USD",
        valido=True,
        preco=100,
        bid=99.99,
        ask=100.01,
        atr_14=0.9,
        instante=m.iso(t),
        regime="Neutro",
        sessao="regular",
        fim_sessao=m.iso(t + timedelta(hours=6)),
        inicio_sessao=m.iso(t - timedelta(hours=1)),
    )


def sim(t=T, **kw):
    r = dict(
        id=t.strftime("%Y%m%dT%H%M%S"),
        modo="simulacao",
        versao="6.fixture",
        fim=m.iso(t),
        inicio=m.iso(t),
        politica=m.parametros(),
        mercado={"ABC": instrumento(t)},
        diagnosticos={"scout": {"ABC": diagnostico()}},
    )
    r.update(kw)
    return r


class Professor(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        (self.raiz / "historico").mkdir()

    def coleta(self, fim, inicio=T, tempo=300, quantidade=6, falha=False):
        metrica = [
            [int(inicio.timestamp()) + i * tempo, 100, 100.3, 99.8, 100.1, 150]
            for i in range(quantidade)
        ]
        acervo = {"ABC": {"historico_1m" if tempo == 60 else "historico_5m": metrica}}
        r = sim(fim, modo="coleta", diagnosticos={})
        bruto = gzip.compress(json.dumps(acervo).encode())
        nome = r["id"] + ".series.gz"
        (self.raiz / "historico" / nome).write_bytes(bruto)
        return dict(
            r,
            arquivo_series=nome,
            sha256_series=sha256(bruto).hexdigest() if not falha else "0" * 64,
        )

    def revisar(self, *hist):
        return professor.revisar(list(hist), self.raiz)

    def test_sem_causalidade_futura_e_agregados(self):
        r = sim()
        b = self.coleta(T + timedelta(minutes=29))
        self.assertEqual(self.revisar(r, b)["versoes"][0]["pendentes"], 1)
        c1 = self.coleta(T + timedelta(hours=3))
        d = self.revisar(c1, r, b)
        v = d["versoes"][0]
        self.assertEqual((v["direcionais"], v["avaliadas"], v["acertos"]), (1, 1, 1))
        self.assertEqual(v["grupos"][0]["classe"], "acao_us")
        self.assertEqual(
            next(x["avaliadas"] for x in v["agentes"][0]["faixas"] if x["nome"] == "moderada"), 1
        )
        self.assertEqual(v["motivos"][0]["codigo"], "catalisador")
        self.assertIsNone(v["intervalo_pct"])
        self.assertIsNone(d["memoria"]["scout"]["acerto_pct"])
        self.assertEqual(len(d["memoria"]), 10)

    def test_arquivo_invalido_ou_caminho_alterado(self):
        c1 = self.coleta(T + timedelta(hours=3), falha=True)
        for rodada in [c1, dict(c1, arquivo_series="../privado"), dict(c1, id="../privado")]:
            p = self.revisar(sim(), rodada)
            self.assertEqual(p["falhas_arquivo"], 1)
            self.assertEqual(p["versoes"][0]["lacunas"], 1)

    def test_serie_integra_substitui_lacuna_sem_fundir_fontes(self):
        c1 = self.coleta(T + timedelta(hours=1), quantidade=5)
        c2 = self.coleta(T + timedelta(hours=2))
        c2["mercado"]["ABC"]["fonte"] = "Outro provedor"
        self.assertEqual(self.revisar(sim(), c1, c2)["versoes"][0]["lacunas"], 1)
        c3 = self.coleta(T + timedelta(hours=4))
        self.assertEqual(self.revisar(sim(), c1, c2, c3)["versoes"][0]["avaliadas"], 1)

    def test_repeticao_e_legado(self):
        r = sim()
        outra = sim(T + timedelta(minutes=10))
        velha = sim(T - timedelta(minutes=1), versao="5.fixture")
        velha["diagnosticos"]["scout"]["ABC"] = {"leitura": "baixa", "fundamento": "sem liquidez"}
        c1 = self.coleta(T + timedelta(hours=3))
        v, l = self.revisar(r, r, outra, velha, c1)["versoes"]
        self.assertEqual((v["simulacoes"], v["excluidas"], v["avaliadas"]), (2, 1, 1))
        self.assertEqual((l["legados"], l["motivos"]), (1, []))

    def test_desfecho_recusado_nunca_vira_aprovacao(self):
        r = sim()
        item = dict(
            simbolo="ABC",
            pronto=True,
            executavel=True,
            estado="Pronta para votação",
            entrada=100,
            stop=99,
            alvo=103,
            lado="compra",
            validade=m.iso(T + timedelta(minutes=30)),
            custo={"total_bps": 20},
        )
        r["mercado"]["ABC"]["estrategia6"] = item
        c1 = self.coleta(T + timedelta(hours=3), tempo=60, quantidade=30)
        antes = deepcopy(r)
        p = self.revisar(r, c1)["versoes"][0]["recusados"]
        self.assertEqual(p["medidos"], 1)
        self.assertLess(p["media_r"], 0)
        self.assertEqual(r, antes)
        item["pronto"] = False
        self.assertEqual(self.revisar(r, c1)["versoes"][0]["recusados"]["planos"], 0)
        item["pronto"] = True
        for alterado in (
            dict(tipo_entrada="condicional"),
            dict(custo={"total_bps": 1}),
            dict(confirmado_em=m.iso(T + timedelta(minutes=1))),
            dict(criado_em=m.iso(T + timedelta(minutes=1))),
        ):
            alterada = deepcopy(r)
            alterada["mercado"]["ABC"]["estrategia6"].update(alterado)
            self.assertEqual(self.revisar(alterada, c1)["versoes"][0]["recusados"]["planos"], 0)
        r["relatorio"] = [dict(simbolo="ABC")]
        self.assertEqual(self.revisar(r, c1)["versoes"][0]["recusados"]["planos"], 0)

    def test_reamostragem_por_data_e_isolamento_de_versao(self):
        h = []
        for dia in range(5):
            t = T + timedelta(days=dia)
            r = sim(t)
            if dia >= 3:
                r["diagnosticos"]["scout"]["ABC"]["leitura"] = "baixa"
            h.extend([r, self.coleta(t + timedelta(minutes=40), inicio=t)])
        d = self.revisar(*h)
        v = d["versoes"][0]
        self.assertEqual((v["dias"], v["avaliadas"], v["acerto_pct"]), (5, 5, 60))
        self.assertLess(v["intervalo_pct"][0], 60)
        self.assertGreater(v["intervalo_pct"][1], 60)
        self.assertEqual(self.revisar(*h), d)
        self.assertEqual(a._memoria6(dict(versao="6.outro", professor6=d), "scout"), {})

    def test_demonstracao_excluida(self):
        self.assertEqual(self.revisar(sim(modo="demonstracao"))["versoes"], [])
