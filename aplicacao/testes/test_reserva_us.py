"""Reserva datada dos EUA, sem rede e sem autorização para aprovar operações."""

from datetime import UTC, datetime, timedelta
import unittest

import fontes
from motor import hora
from reserva_us import reserva


class ReservaUs(unittest.TestCase):
    inicio = datetime(2026, 12, 28, 6, tzinfo=UTC)

    def test_bls_mes_seguinte_hora_e_limite(self):
        eventos = reserva("Agenda BLS", self.inicio, set())
        self.assertEqual(
            [e["agendado_em"] for e in eventos],
            [
                "2027-01-05T15:00:00Z",
                "2027-01-08T13:30:00Z",
                "2027-01-13T13:30:00Z",
                "2027-01-14T13:30:00Z",
                "2027-02-02T15:00:00Z",
                "2027-02-05T13:30:00Z",
            ],
        )
        self.assertTrue(all(e["simbolo"] == "GLOBAL" for e in eventos))
        self.assertIn("JOLTS", eventos[0]["titulo"])
        self.assertIn("CPI", eventos[2]["titulo"])

    def test_bls_sem_gerar_datas_por_periodicidade(self):
        marco = datetime(2027, 3, 1, tzinfo=UTC)
        jolts = [
            e["agendado_em"]
            for e in reserva("Agenda BLS", marco, set())
            if "JOLTS" in e["titulo"]
        ]
        self.assertEqual(jolts, ["2027-03-09T15:00:00Z", "2027-03-30T14:00:00Z"])
        todas = {}
        for mes in range(1, 13):
            agora = datetime(2027, mes, 1, tzinfo=UTC)
            for e in reserva("Agenda BLS", agora, set()):
                todas[e["id"]] = e
        self.assertEqual(len(todas), 48)
        self.assertTrue(
            all(hora(e["agendado_em"]).year == 2027 for e in todas.values())
        )

    def test_eia_feriados_fuso_e_simbolos(self):
        self.assertFalse(reserva("Agenda EIA", self.inicio, {"BTC-USD"}))
        eventos = reserva("Agenda EIA", self.inicio, {"USO", "CL=F", "BTC-USD"})
        self.assertEqual([e["simbolo"] for e in eventos], ["CL=F", "USO"] * 2)
        self.assertEqual(len({e["id"] for e in eventos}), 4)
        self.assertEqual(eventos[0]["agendado_em"], "2026-12-30T15:30:00Z")
        self.assertEqual(eventos[2]["agendado_em"], "2027-01-06T15:30:00Z")
        for mes, dia, utc in [
            (1, 21, 17),
            (2, 18, 17),
            (6, 3, 16),
            (7, 8, 16),
            (9, 9, 16),
            (10, 14, 16),
        ]:
            t = datetime(2027, mes, dia, utc, tzinfo=UTC)
            datas = [
                hora(e["agendado_em"])
                for e in reserva("Agenda EIA", t - timedelta(days=2), {"USO"})
            ]
            self.assertEqual(datas[0], t)
            self.assertEqual(datas[1], t + timedelta(days=6, hours=-1, minutes=-30))

    def test_supressao_fora_de_vigencia_e_janela(self):
        for nome in ("Agenda EIA", "Agenda BLS"):
            for t in (
                self.inicio - timedelta(days=1),
                datetime(2028, 1, 1, tzinfo=UTC),
                datetime(2027, 12, 31, tzinfo=UTC),
            ):
                self.assertFalse(reserva(nome, t, {"USO"}))
        self.assertFalse(reserva("Agenda BCE", self.inicio, {"USO"}))
        with self.assertRaises(ValueError):
            reserva("Agenda BLS", datetime(2027, 1, 3), set())
        t = datetime(2027, 1, 5, 16, tzinfo=UTC)
        self.assertIn("JOLTS", reserva("Agenda BLS", t, set())[0]["titulo"])
        self.assertNotIn(
            "JOLTS", reserva("Agenda BLS", t + timedelta(seconds=1), set())[0]["titulo"]
        )

    def test_marcacao_e_veto(self):
        for nome in ("Agenda EIA", "Agenda BLS"):
            e = reserva(nome, self.inicio, {"USO"})[0]
            self.assertTrue(e["agenda"] and e["reserva"] and e["pista"])
            self.assertFalse(e["elegivel_como_evidencia"])
            self.assertIn("reserva de 28/12/2026", e["titulo"])
            self.assertEqual(e["conferida_em"], "2026-12-28")
            self.assertEqual(e["fonte"], nome[7:])
            t = hora(e["agendado_em"])
            vetos = fontes.vetos("USO", t - timedelta(minutes=10), t, [e], {})
            self.assertTrue(any(e["titulo"] in v for v in vetos))
