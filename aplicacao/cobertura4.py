"""Contingência para a V4. Fontes independentes, com escopo e proveniência explícitos."""

import json
import os
import re
import ssl
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import time
from urllib.request import Request, build_opener
from xml.etree import ElementTree

import cotacoes
import fontes
import reserva_us
from motor import hora, link

BCE = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"
NY = "https://www.newyorkfed.org/research/calendars/nationalecon_cal.html"
FALAS = "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"
DADOS = Path(__file__).resolve().parent / "dados"
_IDS = {"CoinDesk": "coindesk", "YouTube · Fed": "fed-videos", "YouTube · BCB": "bcb-videos"}
_LIMITE = 2_500_000


def bce_windows(erro):
    """Schannel pode construir a cadeia pelo repositório do Windows. Validação obrigatória."""
    motivo = getattr(erro, "reason", erro)
    if (
        os.name != "nt"
        or not isinstance(motivo, ssl.SSLCertVerificationError)
        or getattr(motivo, "verify_code", None) not in (2, 20, 21)
    ):
        raise erro
    try:
        import ctypes

        pasta = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetSystemDirectoryW(pasta, len(pasta))
        if not 0 < n < len(pasta):
            raise erro
        comando = [
            str(Path(pasta.value) / "curl.exe"),
            "-q",
            "--proto",
            "=https",
            "--silent",
            "--fail",
            "--max-time",
            "6",
            "--max-filesize",
            str(_LIMITE),
            "--user-agent",
            "MesaIntradiaria-Pesquisa/4.0",
            "--write-out",
            "%{http_code}",
            BCE,
        ]
        r = subprocess.run(
            comando, capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW
        )
        if r.returncode or r.stdout[-3:] != b"200" or not 3 < len(r.stdout) <= _LIMITE + 3:
            raise erro
        return r.stdout[:-3]
    except (OSError, subprocess.SubprocessError, AttributeError):
        raise erro from None


def pausa(nome, segundos=None, codigo=None):
    """Persistir somente o código e o fim da espera, sem respostas externas."""
    if nome not in _IDS:
        return 0
    arq = DADOS / ("pausa-" + _IDS[nome] + ".cache")
    try:
        if segundos is not None:
            if codigo in (429, 503):
                DADOS.mkdir(parents=True, exist_ok=True)
                arq.write_text(json.dumps([int(codigo), time() + segundos]), encoding="ascii")
            return 0
        if arq.stat().st_size > 160:
            return 0
        erro, fim = json.loads(arq.read_text(encoding="ascii"))
        return erro if erro in (429, 503) and 0 < fim - time() else 0
    except (OSError, ValueError, TypeError, OverflowError):
        return 0


def discursos(bruto, agora, texto, data):
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", bruto, re.IGNORECASE) or b"\x00" in bruto:
        raise ValueError("XML externo")
    canal = ElementTree.fromstring(bruto).find("channel")
    if canal is None or canal.findtext("title") != "FRB: Speeches and Testimony":
        raise ValueError("Canal não reconhecido")
    lidos, out = 0, []
    for item in canal.findall("item")[:100]:
        t = data(item.findtext("pubDate"))
        titulo = texto(item.findtext("title"))
        url = link((item.findtext("link") or "").strip())
        if (
            not t
            or not titulo
            or not url
            or not re.fullmatch(
                r"https://www\.federalreserve\.gov/newsevents/(?:speech|testimony)/[A-Za-z0-9_-]+\.htm",
                url,
            )
        ):
            continue
        lidos += 1
        if agora - timedelta(hours=48) <= t <= agora:
            e = fontes.evento("Fed · discursos", titulo, url, agora, instante=t)
            e.update(canal="comunicado")
            out.append(e)
    if not lidos:
        raise ValueError("Sem itens válidos")
    return sorted(out, key=lambda e: e["instante"], reverse=True)[:5]


def mes_et(t):
    # A janela usa os dois limites UTC possíveis nas viradas de mês.
    return {(t.astimezone(UTC) - timedelta(hours=h)).strftime("%Y-%m") for h in (4, 5)}


def calendario_ny(raw, agora):
    """Horários do Fed de NY vinculados explicitamente às quatro séries do BLS."""
    texto = raw.decode("utf-8-sig")
    cab = re.search(r"ts-data-table-head[^>]*>\s*<div[^>]*>\s*([a-zA-Z]+) (\d{4})\s*</div>", texto)
    if not cab or "all Eastern Time" not in texto:
        raise ValueError("Sem mês ou fuso")
    ano, mes = int(cab[2]), fontes._MESES.index(cab[1]) + 1
    ref = f"{ano}-{mes:02d}"
    if ref not in mes_et(agora):
        raise ValueError("Mês desatualizado")
    temas = {
        "jolts": "Vagas e rotatividade (JOLTS)",
        "employment situation": "Emprego nos EUA (payroll)",
        "consumer price index": "Preços ao consumidor (CPI)",
        "producer price index": "Preços ao produtor (PPI)",
    }
    achados = set()
    for celula in re.findall(r"<td\b[^>]*>(.*?)</td>", texto[cab.end() :], re.I | re.S):
        dia = re.match(r"\s*<div>\s*(\d{1,2})\s*<", celula)
        if not dia:
            continue
        for tema, h, m in re.findall(
            r'<a\s+href="https://www\.bls\.gov/[^"]+"[^>]*>(JOLTS|Employment Situation|Consumer Price Index|Producer Price Index)(?: \(PPI\))?</a>\s*<br\s*/?>\s*\((\d{2}):(\d{2})\)',
            celula,
            re.I,
        ):
            t = fontes._ny_local(datetime(ano, mes, int(dia[1]), int(h), int(m)))
            if t.weekday() >= 5:
                raise ValueError("Dia improvável")
            achados.add((t, temas[tema.casefold()]))
    # Não aceitar como prova de cobertura uma grade vazia, truncada ou de outro mês.
    if ano == 2027:
        esperados = {
            (fontes._ny_local(t), assunto)
            for assunto, t, _, _ in reserva_us._eventos("Agenda BLS", agora, set())
            if t.month == mes
        }
        completo = achados == esperados
    else:
        completo = ref == "2026-12" and {k for _, k in achados} == set(temas.values())
    if not achados:
        raise ValueError("Calendário sem horários reconhecidos")
    itens = []
    for t, tema in sorted(achados):
        if agora - timedelta(hours=1) <= t <= agora + timedelta(days=45):
            evento = fontes._agenda(agora, "Fed NY", tema, t, NY, "US")
            evento.update(canal="agenda", alternativa_bls=True)
            itens.append(evento)
    estado = "Agenda mensal validada" if completo else "Agenda incompleta ou divergente"
    return itens, f"{estado} · {ref} · {len(achados)} horários · {len(itens)} na janela"


def contingencia(itens, status, agora, universo):
    """Acrescenta apenas horários que não foram vistos pela via principal."""
    for nome in ("Agenda BLS", "Agenda EIA"):
        if nome not in status or not status[nome].startswith(("Indisponível", "Sem registro")):
            continue
        pacote = reserva_us.reserva(nome, agora, set(universo))
        if nome == "Agenda BLS":

            def identidade(x):
                return (x["agendado_em"], x["titulo"].split(" · ")[0])

            vistos = {identidade(x) for x in itens if x.get("alternativa_bls")}
            pacote = [x for x in pacote if identidade(x) not in vistos]
        if pacote:
            itens.extend(pacote)
            status[nome] += f" · {len(pacote)} alertas de reserva de 28/12/2026, só para veto"
    return itens, status


def lacunas(s, inicio, fim, estados):
    """Não transformar uma cópia offline ou falha de fonte em cobertura ao vivo."""
    if not inicio or not fim or fim <= inicio:
        return ["Janela sem cobertura verificável."]
    riscos = []

    def online(chave):
        return bool(re.fullmatch(r"[1-9]\d* registros?", estados.get(chave, "")))

    if not online("Agenda BLS"):
        meses = mes_et(inicio) | mes_et(fim)
        if len(meses) != 1 or not estados.get("Agenda Fed NY", "").startswith(
            "Agenda mensal validada · " + min(meses) + " · "
        ):
            riscos.append(
                "BLS sem cobertura confirmada do período pelo calendário principal ou Fed de NY."
            )
    chave = {
        "CL=F": "Agenda EIA",
        "USO": "Agenda EIA",
        "EURUSD=X": "Agenda BCE",
        "GBPUSD=X": "Agenda BoE",
    }.get(s)
    if chave and not online(chave):
        riscos.append(f"{chave} · sem cobertura confirmada para {s}.")
    return riscos


def api_ativa():
    return os.getenv("MESA_YOUTUBE") == "1" and bool(os.getenv("MESA_YOUTUBE_KEY"))


def videos_api(canal, agora, nome="YouTube · Fed"):
    """Acesso opcional à playlist de uploads. A chave só segue em cabeçalho."""
    if not api_ativa() or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", canal):
        raise ValueError("Canal ou integração inativa")
    lista = "UU" + canal[2:]
    u = (
        "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet,contentDetails"
        "&maxResults=10&playlistId=" + lista
    )
    cotacoes._ritmo(u)
    pedido = Request(u, headers={"X-Goog-Api-Key": os.environ["MESA_YOUTUBE_KEY"]})
    with build_opener(fontes.Direto).open(pedido, timeout=4) as r:
        b = r.read(_LIMITE + 1)
    if len(b) > _LIMITE:
        raise ValueError("Tamanho de resposta")
    objeto = json.loads(b)
    if objeto.get("kind") != "youtube#playlistItemListResponse" or not isinstance(
        objeto.get("items"), list
    ):
        raise ValueError("Lista inesperada")
    vistos = 0
    saida = []
    for x in objeto["items"][:10]:
        sn, meta = x["snippet"], x["contentDetails"]
        idv = meta.get("videoId", "")
        t = hora(meta.get("videoPublishedAt"))
        if (
            sn.get("videoOwnerChannelId") != canal
            or sn.get("playlistId") != lista
            or not t
            or not sn.get("title")
            or not re.fullmatch(r"[A-Za-z0-9_-]{11}", idv)
        ):
            continue
        vistos += 1
        if timedelta(0) <= agora - t <= timedelta(hours=48):
            e = fontes.evento(
                nome,
                sn["title"],
                "https://www.youtube.com/watch?v=" + idv,
                agora,
                instante=t,
            )
            e.update(canal="video", via="YouTube Data API")
            saida.append(e)
    if not vistos:
        raise ValueError("Sem vídeos verificáveis")
    return saida[:5]
