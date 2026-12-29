"""Exercita a cobertura de contingência sem buscar dados ou gastar cota."""

import io
import json
import os
import ssl
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import analistas
import canais4 as c
import cobertura4 as co
import mesa
import motor as m

DEZ = datetime(2026, 12, 28, 10, tzinfo=UTC)
JAN = datetime(2027, 1, 5, 14, 55, tzinfo=UTC)


def ny():
    html = 'all Eastern Time<div class="ts-data-table-head"><div>January 2027</div></div>'
    for dia, t, nome in [
        (5, "10:00", "JOLTS"),
        (8, "08:30", "Employment Situation"),
        (13, "08:30", "Consumer Price Index"),
        (14, "08:30", "Producer Price Index (PPI)"),
    ]:
        html += f'<td><div>{dia}<br/><a href="https://www.bls.gov/notice">{nome}</a><br/>({t})</div></td>'
    return html.encode()


class Protecao(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for item in (
            patch.object(co, "DADOS", Path(tmp.name)),
            patch.object(c, "_COOLDOWN", {}),
            patch.object(c, "_CACHE_CD", {}),
            patch.dict(os.environ, {"MESA_YOUTUBE": "0"}),
        ):
            item.start()
            self.addCleanup(item.stop)

    def test_ny_hora_e_veto(self):
        with patch.object(c, "_ler", return_value=ny()):
            eventos, estado = c._consultar("Agenda Fed NY", JAN, set())
        self.assertEqual(len(eventos), 4)
        self.assertTrue(all(e["pista"] and not e["elegivel_como_evidencia"] for e in eventos))
        st = {
            "Agenda BLS": "Indisponível (HTTP 403)",
            "Agenda Fed NY": estado,
            "Agenda Fed": "2 registros",
            "Fed mensal": "1 registro",
        }
        docs, _ = co.contingencia(eventos, st, JAN, [])
        self.assertFalse(co.lacunas("BTC-USD", JAN, JAN + timedelta(minutes=30), st))
        self.assertEqual(sum(x["agendado_em"] == "2027-01-05T15:00:00Z" for x in docs), 1)
        tese = dict(
            simbolo="BTC-USD",
            validade=m.iso(JAN + timedelta(minutes=30)),
            vetos=[],
            fontes=[],
            votos=[],
        )
        mesa.checar_eventos([tese], {"inicio": JAN}, dict(eventos=docs, contexto={}, status=st))
        self.assertTrue(any("Evento na janela" in v for v in tese["vetos"]))

    def test_grade_vazia_outro_mes_fuso_e_origem(self):
        for corrompido in (
            ny().replace(b"January", b"February"),
            ny().replace(b"Eastern", b"Central"),
            ny().replace(b"www.bls.gov", b"www.bls.gov.example"),
            b"",
        ):
            with self.assertRaises(ValueError):
                co.calendario_ny(corrompido, JAN)
        for parcial in (
            ny().replace(b"Employment Situation", b""),
            ny().replace(b"10:00", b"11:00"),
        ):
            _, st = co.calendario_ny(parcial, JAN)
            self.assertIn("incompleta", st)
            self.assertTrue(
                co.lacunas("BTC-USD", JAN, JAN + timedelta(minutes=30), {"Agenda Fed NY": st})
            )

    def test_mudanca_mes_sem_cobertura(self):
        _, st = co.calendario_ny(ny(), JAN)
        a = datetime(2027, 2, 1, 4, 50, tzinfo=UTC)
        self.assertTrue(co.lacunas("ETH-USD", a, a + timedelta(minutes=30), {"Agenda Fed NY": st}))

    def test_lacunas_e_escopo(self):
        st = {
            "Agenda BLS": "4 registros",
            "Agenda EIA": "Indisponível (HTTP 403)",
            "Agenda BCE": "Sem registro no recorte",
            "YouTube · Fed": "Indisponível (HTTP 503)",
        }
        a, f = JAN, JAN + timedelta(minutes=30)
        self.assertFalse(co.lacunas("AAPL", a, f, st))
        for s in ("EURUSD=X", "GBPUSD=X", "USO", "CL=F"):
            self.assertTrue(co.lacunas(s, a, f, st))
        self.assertTrue(co.lacunas("AAPL", a, f, {}))
        self.assertFalse(co.lacunas("USO", a, f, {**st, "Agenda EIA": "2 registros"}))

    def test_reserva_nunca_autoriza(self):
        st = {"Agenda BLS": "Indisponível (HTTP 403)", "Agenda EIA": "Indisponível (HTTP 403)"}
        docs, st = co.contingencia([], st, DEZ, ["USO"])
        self.assertEqual(len(docs), 8)
        self.assertTrue(all(x["reserva"] and not x["elegivel_como_evidencia"] for x in docs))
        self.assertTrue(all("reserva" in t for t in st.values()))
        self.assertEqual(len(co.lacunas("USO", DEZ, DEZ + timedelta(minutes=30), st)), 2)
        self.assertEqual(co.contingencia([], {"Agenda BLS": "5 registros"}, JAN, [])[0], [])

    def test_previa_bls_e_midia(self):
        t = DEZ
        ctx = dict(
            inicio=t,
            agora=t,
            cfg=m.parametros(),
            ambiente={},
            docs={},
            memorias={},
            posicoes=[],
            status_fontes={},
        )
        pedido = analistas.pedido("macro", ctx, {"ETH-USD": dict(classe="cripto", valido=True)})
        self.assertIn("BLS sem cobertura", pedido)

    def test_bce_erro_de_identidade_e_expiracao(self):
        for valor in (10, 62):
            problema = ssl.SSLCertVerificationError()
            problema.verify_code = valor
            with patch.object(co.subprocess, "run") as run, self.assertRaises(URLError):
                co.bce_windows(URLError(problema))
            run.assert_not_called()

    def test_pausa_persiste_e_expira_apos_retry_after(self):
        for nome, status in [("CoinDesk", 429), ("YouTube · Fed", 503)]:
            with (
                patch.object(co, "time", return_value=1000),
                patch.object(
                    c,
                    "_ler",
                    side_effect=HTTPError("url", status, "", {"Retry-After": "600"}, None),
                ) as ler,
            ):
                c._consultar(nome, DEZ, set())
                c._COOLDOWN.clear()
                self.assertIn("pausa", c._consultar(nome, DEZ, set())[1])
                self.assertEqual(ler.call_count, 1)
            with patch.object(co, "time", return_value=1599):
                self.assertEqual(co.pausa(nome), status)
            with patch.object(co, "time", return_value=1601):
                self.assertEqual(co.pausa(nome), 0)

    def test_reuso_rss_sem_renovar_hora_ou_universo(self):
        t = datetime.now(UTC)
        b = (
            f"<rss><channel><item><title>Bitcoin</title><pubDate>{m.iso(t - timedelta(minutes=2))}</pubDate>"
            "<link>https://www.coindesk.com/nota</link></item></channel></rss>"
        ).encode()
        with patch.object(c, "_ler", return_value=b) as ler:
            docs, _ = c._consultar("CoinDesk", t, {"BTC-USD"})
            copia, st = c._consultar("CoinDesk", t + timedelta(seconds=8), {"BTC-USD"})
            outro, _ = c._consultar("CoinDesk", t + timedelta(seconds=9), {"AAPL"})
        self.assertIn("cache", st)
        self.assertEqual(ler.call_count, 1)
        self.assertEqual(docs[0]["consultado_em"], copia[0]["consultado_em"])
        self.assertFalse(outro)

    def test_discursos_separados_so_do_fed(self):
        b = b"""<rss><channel><title>FRB: Speeches and Testimony</title><item><title>Remarks</title>
          <pubDate>Mon, 28 Dec 2026 09:00:00 GMT</pubDate>
          <link>https://www.federalreserve.gov/newsevents/speech/example.htm</link></item></channel></rss>"""
        with patch.object(c, "_ler", return_value=b):
            (x,), _ = c._consultar("Fed · discursos", DEZ, set())
        self.assertEqual((x["canal"], x["simbolo"]), ("comunicado", "GLOBAL"))
        self.assertTrue(x["pista"])
        with self.assertRaises(ValueError):
            co.discursos(b.replace(b"gov/", b"gov.example/"), DEZ, c._texto, c._data)
        self.assertFalse(co.discursos(b, DEZ + timedelta(days=3), c._texto, c._data))

    def test_api_opcional_inativa_e_identidade(self):
        canal = c._VIDEO["YouTube · Fed"]
        with self.assertRaises(ValueError):
            co.videos_api(canal, DEZ)
        dados = {
            "kind": "youtube#playlistItemListResponse",
            "items": [
                {
                    "snippet": {
                        "videoOwnerChannelId": canal,
                        "playlistId": "UU" + canal[2:],
                        "title": "Fed",
                    },
                    "contentDetails": {
                        "videoId": "1234abcdefgh"[:11],
                        "videoPublishedAt": m.iso(DEZ),
                    },
                }
            ],
        }
        with (
            patch.dict(os.environ, {"MESA_YOUTUBE": "1", "MESA_YOUTUBE_KEY": "valor_ficticio"}),
            patch.object(co, "build_opener") as cliente,
        ):
            self.assertNotIn("MESA_YOUTUBE_KEY", analistas.ambiente())
            cliente.return_value.open.return_value = io.BytesIO(json.dumps(dados).encode())
            self.assertEqual(len(co.videos_api(canal, DEZ)), 1)
            self.assertNotIn("valor_ficticio", cliente.return_value.open.call_args.args[0].full_url)
            dados["items"][0]["snippet"]["videoOwnerChannelId"] = "alheio"
            cliente.return_value.open.return_value = io.BytesIO(json.dumps(dados).encode())
            with self.assertRaises(ValueError):
                co.videos_api(canal, DEZ)
