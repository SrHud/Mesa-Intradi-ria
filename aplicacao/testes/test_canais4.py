"""Contratos de cobertura, causalidade e segurança dos canais V4. Sem rede."""

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import canais4 as c
import cotacoes
import fontes
from motor import hora

H = datetime(2026, 12, 28, 11, 30, tzinfo=UTC)


def item(titulo, data="Mon, 28 Dec 2026 11:00:00 GMT", url="https://www.coindesk.com/prova"):
    return f"<item><title>{titulo}</title><link>{url}</link><pubDate>{data}</pubDate></item>"


def rss(*itens):
    return ("<rss><channel>" + "".join(itens) + "</channel></rss>").encode()


def ics(inicio, resumo="Consumer Price Index", status="CONFIRMED"):
    return (
        f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:{resumo}\r\nDTSTART{inicio}\r\n"
        f"STATUS:{status}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )


class Canais(unittest.TestCase):
    def setUp(self):
        for aux in (
            patch.object(c.apoio, "pausa", return_value=0),
            patch.object(c, "_CACHE_CD", {}),
            patch.object(c.apoio, "api_ativa", return_value=False),
        ):
            aux.start()
            self.addCleanup(aux.stop)
        self.universo = set(cotacoes.AMPLIADO)
        aux = patch.object(c, "_COOLDOWN", {})
        aux.start()
        self.addCleanup(aux.stop)

    def test_brasil_nao_confunde_verbo_com_emissor(self):
        self.assertEqual(c.entidades("Vale comprar ações no verão?", self.universo), [])
        self.assertEqual(c.entidades("Dividendos da VALE3", self.universo), ["VALE3.SA"])
        self.assertIn("BBAS3.SA", c.entidades("Banco do Brasil confirma comunicado", self.universo))
        self.assertEqual(c.entidades("Petrobras (PETR4)", {"PETR4.SA", "PETR3.SA"}), ["PETR4.SA"])

    def test_ambiguidades_ingles_e_cripto(self):
        self.assertEqual(c.entidades("ICE, ON, SOL, LINK or shares?", self.universo), [])
        self.assertEqual(c.entidades("The link between energy and sol", self.universo), [])
        self.assertEqual(c.entidades("Bitcoin Cash grows", self.universo), ["BCH-USD"])
        self.assertEqual(c.entidades("Bitcoin and $SOL", self.universo), ["BTC-USD", "SOL-USD"])
        self.assertEqual(c.entidades("$NVDA shares", self.universo), ["NVDA"])
        self.assertEqual(c.entidades("NVIDIA alone", {"TSLA"}), [])

    def test_publicacao_exige_origem_hora_e_recorte(self):
        r = rss(
            item("Bitcoin válido"),
            item("Bitcoin futuro", "2026-12-28T11:31:00Z"),
            item("Bitcoin sem fuso", "Mon, 28 Dec 2026 10:00:00"),
            item("Bitcoin velho", "2026-12-26T17:00:00Z"),
            item("Bitcoin sem origem", url="https://www.coindesk.com.impostor.example/falso"),
            item("Bitcoin com login", url="https://conta@www.coindesk.com/falso"),
        )
        (e,) = c._rss("CoinDesk", r, H, self.universo)
        self.assertEqual(e["titulo"], "Bitcoin válido")
        self.assertEqual(hora(e["instante"]), H - timedelta(minutes=30))

    def test_xml_externo_recusado(self):
        with self.assertRaises(ValueError):
            c._rss(
                "CoinDesk",
                b'<!DOCTYPE rss [<!ENTITY x "Teste">]><rss><channel/></rss>',
                H,
                self.universo,
            )

    def test_duplicacao_por_texto_e_url_preserva_ativo(self):
        r = rss(
            item("Bitcoin &amp; Solana", url="https://www.coindesk.com/noticia?utm_medium=blogs"),
            item("Bitcoin &amp; Solana", url="https://www.coindesk.com/repetida"),
            item("Bitcoin e Solana", url="https://www.coindesk.com/noticia"),
        )
        docs = c.deduplicar(c._rss("CoinDesk", r, H, self.universo))
        self.assertEqual({e["simbolo"] for e in docs}, {"BTC-USD", "SOL-USD"})
        self.assertEqual(len(docs), 2)
        self.assertTrue(all(e["repeticoes"] == 2 for e in docs))

    def test_incidente_relevante_nao_some_quando_antigo(self):
        casos = [
            {
                "id": "aviso",
                "name": "Falha de rede",
                "impact": "critical",
                "created_at": "2026-12-20T00:00:00Z",
                "resolved_at": None,
            },
            {
                "id": "velho",
                "name": "Falha passada",
                "impact": "major",
                "created_at": "2026-12-20T00:00:00Z",
                "resolved_at": "2026-12-21T00:00:00Z",
            },
            {
                "id": "novo",
                "name": "Evento futuro",
                "impact": "critical",
                "created_at": "2026-12-28T11:31:00Z",
            },
        ]
        for nome, s in [("Solana · incidentes", "SOL-USD"), ("Kraken · incidentes", "CRIPTO")]:
            (e,) = c._incidentes(nome, json.dumps({"incidents": casos}), H, self.universo)
            self.assertTrue(e["critico"])
            self.assertEqual(e["simbolo"], s)
            self.assertFalse(e["resolvido_em"])

    def test_incidente_resolvido_depois_do_corte_nao_vaza(self):
        evento = {
            "id": "aviso",
            "name": "Falha de rede",
            "impact": "critical",
            "created_at": "2026-12-28T10:00:00Z",
            "resolved_at": "2026-12-28T11:45:00Z",
        }
        d = json.dumps({"incidents": [evento]})
        (a,) = c._incidentes("Solana · incidentes", d, H, self.universo)
        (b,) = c._incidentes("Solana · incidentes", d, H + timedelta(hours=1), self.universo)
        self.assertTrue(a["critico"])
        self.assertIsNone(a["resolvido_em"])
        self.assertFalse(b["critico"])
        self.assertEqual(a["fato_id"], b["fato_id"])

    def test_ics_utc_e_veto_na_janela(self):
        (e,) = c._ical(
            "Agenda BEA",
            ics(";VALUE=DATE-TIME:20261228T114500Z", r"Personal Income and Outlays\, November"),
            H,
            self.universo,
        )
        self.assertTrue(e["agenda"])
        self.assertEqual(e["agendado_em"], "2026-12-28T11:45:00Z")
        self.assertEqual(e["instante"], "")
        razoes = fontes.vetos(
            "NVDA",
            H,
            H + timedelta(minutes=30),
            [e],
            {"Agenda Fed": "1 registros", "Fed mensal": "1 registros"},
        )
        self.assertTrue(any("Evento na janela" in v for v in razoes))

    def test_ics_fuso_e_cancelamento(self):
        x = ";TZID=America/New_York:20261228T083000"
        (e,) = c._ical("Agenda BLS", ics(x), H, self.universo)
        self.assertEqual(e["agendado_em"], "2026-12-28T13:30:00Z")
        with self.assertRaises(ValueError):
            c._ical("Agenda BLS", ics(":20261228T083000"), H, self.universo)
        with self.assertRaises(ValueError):
            c._ical("Agenda BLS", ics(x, status="CANCELLED"), H, self.universo)

    def test_boe_so_dia_confirmado_e_bce_segundo_dia(self):
        boe = "<h2>2027 confirmed dates</h2><table><tr><td>Thursday&nbsp;4 February</td><td>MPC Summary</td></tr></table>"
        (e,) = c._agenda_europa("Agenda BoE", boe, H, self.universo)
        self.assertEqual(e["referencia"], "2027-02-04")
        self.assertEqual(e["simbolo"], "GBPUSD=X")
        self.assertIsNone(e["agendado_em"])
        with self.assertRaises(ValueError):
            c._agenda_europa(
                "Agenda BoE", boe.replace("confirmed", "provisional"), H, self.universo
            )
        bce = "".join(
            f"<dt>0{n}/02/2027</dt><dd>Governing Council of the ECB: monetary policy meeting in Frankfurt (Day {n})</dd>"
            for n in (1, 2)
        )
        (e,) = c._agenda_europa("Agenda BCE", bce, H, self.universo)
        self.assertEqual(e["referencia"], "2027-02-02")
        self.assertEqual(e["simbolo"], "EURUSD=X")

    def test_eia_confere_excecao_de_feriado_e_ativo(self):
        raw = (
            "10:30 a.m. eastern time on Wednesday. Alternate release date"
            "<tr><td>January 15, 2027</td><td>January 21, 2027</td><td>Thursday</td><td>12:00 p.m.</td></tr>"
        )
        inicio = datetime(2027, 1, 18, tzinfo=UTC)
        docs = c._eia("Agenda EIA", raw, inicio, {"USO", "CL=F"})
        primeira = [d for d in docs if d["agendado_em"] == "2027-01-21T17:00:00Z"]
        self.assertEqual(len({e["id"] for e in primeira}), 2)
        self.assertTrue(all(d["referencia"] != "2027-01-20" for d in docs))
        with self.assertRaises(ValueError):
            c._eia("Agenda EIA", raw, H, {"USO"})

    def test_429_e_outras_fontes_continuam(self):
        chamadas = []

        def fake(nome):
            chamadas.append(nome)
            if nome == "CoinDesk":
                raise HTTPError("url", 429, "limite", {"Retry-After": "200"}, None)
            if nome == "Cointelegraph":
                return rss(item("Bitcoin", url="https://cointelegraph.com/t"))
            return b"invalid"

        fila = []
        with patch.object(c, "_ler", side_effect=fake):
            docs, status = c.coletar(H, ["BTC-USD"], fila.append)
            _, repetida = c.coletar(H, ["BTC-USD"])
        self.assertEqual(chamadas.count("CoinDesk"), 1)
        self.assertEqual(set(status), set(fila))
        self.assertIn("429", status["CoinDesk"])
        self.assertIn("pausa", repetida["CoinDesk"])
        self.assertNotIn("Solana · incidentes", status)
        self.assertEqual(len(docs), 1)
        e = docs[0]
        self.assertTrue(e["pista"])
        self.assertFalse(e["elegivel_como_evidencia"])
        self.assertEqual(e["publicado_em"], e["instante"])
        self.assertIsNotNone(hora(e["primeira_observacao"]))
        self.assertIsNotNone(hora(e["consultado_em"]))

    def test_sem_registro_e_falha_sao_distintos(self):
        with patch.object(c, "_ler", return_value=rss()):
            docs, status = c.coletar(H, ["PETR4.SA"])
        self.assertEqual(docs, [])
        self.assertEqual(status["InfoMoney"], "Sem registro no recorte")
        self.assertIn("Indisponível", status["Agenda BEA"])
        self.assertNotIn("CoinDesk", status)
        self.assertNotIn("Agenda EIA", status)
        self.assertNotIn("Agenda BoE", status)


if __name__ == "__main__":
    unittest.main()
