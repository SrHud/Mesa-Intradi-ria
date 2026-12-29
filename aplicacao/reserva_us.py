"""Calendários de contingência para vetos, sem confirmação de divulgação ao vivo.

Conferidos em 28/12/2026. Nenhuma data fora do período abaixo é extrapolada.
As datas do BLS e as exceções da EIA podem mudar após a conferência.
"""

from datetime import UTC, date, datetime, timedelta

import fontes

CONFERENCIA = date(2026, 12, 28)
FIM = date(2027, 12, 31)
_BLS = "https://www.bls.gov/schedule/2027/"
_EIA = "https://www.eia.gov/petroleum/supply/weekly/schedule.php"

# Mês e dia publicados pelo BLS. O JOLTS pode ocorrer duas vezes num mês.
# https://www.bls.gov/schedule/2026/12_sched_list.htm não tem nenhum dos
# quatro indicadores entre a conferência e a virada do ano.
_DIVULGACOES = (
    (
        "Vagas e rotatividade (JOLTS)",
        10,
        0,
        "01-05 02-02 03-09 03-30 05-04 06-02 06-29 08-03 08-31 10-05 11-02 12-01",
    ),
    (
        "Emprego nos EUA (payroll)",
        8,
        30,
        "01-08 02-05 03-05 04-02 05-07 06-04 07-02 08-06 09-03 10-08 11-05 12-03",
    ),
    (
        "Preços ao consumidor (CPI)",
        8,
        30,
        "01-13 02-11 03-10 04-13 05-12 06-10 07-14 08-11 09-14 10-14 11-10 12-10",
    ),
    (
        "Preços ao produtor (PPI)",
        8,
        30,
        "01-14 02-12 03-12 04-14 05-13 06-11 07-15 08-10 09-10 10-15 11-12 12-15",
    ),
)

# Sexta-feira do relatório → publicação excepcional às 12h ET. Nenhuma
# exceção publicada para o fim de dezembro de 2026. Regra padrão 10h30 ET.
_EXCECOES = {
    date(2027, 1, 15): datetime(2027, 1, 21, 12),
    date(2027, 2, 12): datetime(2027, 2, 18, 12),
    date(2027, 5, 28): datetime(2027, 6, 3, 12),
    date(2027, 7, 2): datetime(2027, 7, 8, 12),
    date(2027, 9, 3): datetime(2027, 9, 9, 12),
    date(2027, 10, 8): datetime(2027, 10, 14, 12),
}


def _eventos(nome, agora, universo):
    if nome == "Agenda BLS":
        for tema, h, m, datas in _DIVULGACOES:
            for mes_dia in datas.split():
                local = datetime.fromisoformat("2027-" + mes_dia).replace(
                    hour=h, minute=m
                )
                yield tema, local, _BLS, "GLOBAL"
    elif nome == "Agenda EIA":
        for dias in range(-10, 16):
            sexta = agora.date() + timedelta(days=dias)
            if sexta.weekday() != 4:
                continue
            padrao = datetime.combine(sexta, datetime.min.time()) + timedelta(
                days=5, hours=10, minutes=30
            )
            for simbolo in sorted({"CL=F", "USO"}.intersection(universo)):
                yield (
                    "Estoques semanais de petróleo",
                    _EXCECOES.get(sexta, padrao),
                    _EIA,
                    simbolo,
                )


def reserva(nome, agora, universo):
    """Devolve somente alertas datados na janela do coletor, ou [] sem cobertura."""
    if agora.tzinfo is None or agora.utcoffset() is None:
        raise ValueError("Data sem fuso")
    agora = agora.astimezone(UTC)
    if not CONFERENCIA <= agora.date() <= FIM:
        return []
    fim = agora + timedelta(days=45 if nome == "Agenda BLS" else 15)
    saida = []
    for tema, local, url, simbolo in _eventos(nome, agora, universo):
        if not CONFERENCIA <= local.date() <= FIM:
            continue
        t = fontes._ny_local(local)
        if not agora - timedelta(hours=1) <= t <= fim:
            continue
        titulo = f"{tema} · reserva de {CONFERENCIA:%d/%m/%Y}"
        e = fontes._agenda(agora, nome[7:], titulo, t, url, "US")
        if simbolo != "GLOBAL":
            chave = fontes.evento(
                e["fonte"],
                e["titulo"],
                url,
                agora,
                simbolo,
                referencia=e["referencia"],
                agenda=True,
            )["id"]
            e.update(simbolo=simbolo, id=chave, fato_id=chave)
        e.update(
            canal="agenda",
            pista=True,
            elegivel_como_evidencia=False,
            reserva=True,
            conferida_em=CONFERENCIA.isoformat(),
            publicado_em=None,
        )
        saida.append(e)
    return sorted(saida, key=lambda x: x["agendado_em"])[:10]
