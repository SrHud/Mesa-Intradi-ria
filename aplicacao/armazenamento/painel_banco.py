"""Visão local, sem servidor de banco, JavaScript, consultas externas ou chamadas de IA."""

from datetime import UTC, datetime, timedelta, timezone
from html import escape
from pathlib import Path
import shutil
import tempfile

BR = timezone(timedelta(hours=-3))


def n(i):
    return format(i, ",d").replace(",", ".")


def data(us):
    return datetime.fromtimestamp(us / 1_000_000, UTC).astimezone(BR).strftime("%d/%m · %H:%M:%S")


def tabela(titulos, linhas):
    th = "".join("<th>" + escape(h) + "</th>" for h in titulos)
    trs = "".join(
        "<tr>" + "".join("<td>" + escape(str(v)) + "</td>" for v in vs) + "</tr>" for vs in linhas
    )
    return (
        f'<div class="rolar"><table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'
    )


def salvar(c, res, arquivo, destino):
    hoje = datetime.now(BR).strftime("%d/%m/%Y às %H:%M:%S")
    espaco = shutil.disk_usage(arquivo.parent).free / 1024**3
    tamanho = arquivo.stat().st_size / 1024**2
    frio = res.get("parquet", {})
    local = "Disco externo" if frio.get("externo") and frio.get("acessivel") else "Pasta local"
    aviso = escape(frio.get("aviso", ""))
    dados_frios = f"{local} · {frio.get('copias', 0)} cópias SQLite · {frio.get('arquivos', 0)} exportações Parquet"
    if frio.get("livre_gib") is not None:
        dados_frios += f" · {frio['livre_gib']:.2f} GiB livres"
    r = c.execute("SELECT * FROM resumo ORDER BY fim_us DESC,id DESC LIMIT 12").fetchall()
    cards = [
        ("Rodadas", "rodadas"),
        ("Retratos de preço", "retratos"),
        ("Velas válidas", "velas_validas"),
        ("Leituras de IA", "leituras"),
    ]
    cabecalho = "".join(f"<div>{k}<b>{n(res[v])}</b></div>" for k, v in cards)
    comp = c.execute("""SELECT substr(versao,1,instr(versao,'.')-1),count(*),sum(leituras),sum(teses),sum(votos)
        FROM resumo GROUP BY 1 ORDER BY 1 DESC""").fetchall()
    versoes = tabela(
        ["Versão", "Rodadas", "Leituras", "Teses", "Votos"],
        [(f"V{v}", a, b, d, e) for v, a, b, d, e in comp],
    )
    ultimas = tabela(
        [
            "Corte em Brasília",
            "Versão",
            "Tipo",
            "Ativos",
            "Finalistas",
            "Leituras",
            "Teses",
            "Votos",
            "Aprovadas",
        ],
        [
            (
                data(x["fim_us"]),
                x["versao"],
                "Simulação" if x["modo"] == "simulacao" else "Coleta",
                x["ativos"],
                x["finalistas"],
                x["leituras"],
                x["teses"],
                x["votos"],
                x["aprovadas"],
            )
            for x in r
        ],
    )
    treino = c.execute("""SELECT r.fim_us,a.versao,a.leituras,a.medidas,a.acertos,a.pendentes,a.lacunas 
      FROM calibracao a JOIN rodadas r ON r.id=a.corte_id 
      WHERE a.agente='mesa' AND a.versao=(SELECT versao FROM rodadas WHERE modo='simulacao' ORDER BY fim_us DESC LIMIT 1)
      ORDER BY r.fim_us DESC LIMIT 6""").fetchall()
    historico = tabela(
        ["Disponível em", "Versão", "Leituras", "Medidas", "Acertos", "Pendentes", "Lacunas"],
        [(data(x[0]), *x[1:]) for x in treino],
    )
    validas = c.execute("""SELECT passo_s,count(distinct simbolo),count(*)
         FROM velas WHERE conflito=0 GROUP BY passo_s ORDER BY passo_s""").fetchall()
    dist = "".join(
        f'<div class="barra"><div><b>{s // 60} min</b> · {ativos} ativos <strong>{n(qt)}</strong></div>'
        f'<span><i style="width:{100 * qt / max(1, res["velas_validas"]):.2f}%"></i></span></div>'
        for s, ativos, qt in validas
    )
    doc = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>Banco local · Mesa</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#edf4f5;color:#0d293a;font:15px/1.5 'Segoe UI',Arial,sans-serif;font-variant-numeric:tabular-nums}}
    header{{background:radial-gradient(ellipse at right bottom,#135757,transparent 64%),#0b2033;color:white}}
    main,.wrap{{max-width:1190px;margin:auto;padding:28px 24px}}
    .top,.barra div{{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}}
    .top,.label{{font:600 12px/1.5 Consolas,monospace;letter-spacing:.045em;text-transform:uppercase;color:#7be2ca}}
    h1,h2,p{{margin:0 0 10px}}h1{{font-size:clamp(32px,4vw,44px);letter-spacing:-1.7px;margin-top:10px}}h2{{font-size:21px;letter-spacing:-.5px}}
    header p{{color:#c5dce9}}.cards,.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}}
    .cards{{margin-top:20px}}.cards div{{border:1px solid #ffffff2b;border-radius:13px;background:#0a1c3075;color:#bfdae3;padding:15px 17px;font-size:13px}}
    .cards b{{display:block;font-size:28px;color:#fff;letter-spacing:-.5px}}.cards div:nth-child(3) b{{color:#88f5d9}}
    .grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}section{{background:white;border:1px solid #d2e0e6;border-radius:15px;padding:21px;min-width:0;margin-bottom:16px}}
    .label{{color:#14705c;margin-bottom:6px}}section p,footer{{color:#446173;font-size:14px}}.barra{{margin:10px 0 16px}}.barra span,.barra i{{display:block;height:6px;border-radius:6px;background:#e2edf1;margin-top:6px}}.barra i{{background:linear-gradient(90deg,#1a669a,#009576)}}
    .rolar{{overflow-x:auto;margin:8px 0}}table{{text-align:right;width:100%;border-collapse:collapse;font-size:14px}}th,td{{padding:11px 8px;white-space:nowrap;border-bottom:1px solid #e4edf1}}th{{font-size:12px;color:#4a6374}}th:first-child,td:first-child{{text-align:left}}tbody tr:first-child{{background:#edfaf6;color:#005d45;font-weight:600}}code{{color:#076c56}}
    .aviso{{background:#fff6e2;padding:11px 14px;border-radius:10px;margin:0 0 15px;color:#704813;font-size:14px}}
    @media(max-width:800px){{.grid{{grid-template-columns:1fr;gap:0}}.cards{{grid-template-columns:repeat(2,minmax(0,1fr))}}.wrap,main{{padding:20px 14px}}section{{padding:16px}}.cards b{{font-size:23px}}}}
    </style></head><body><header><div class="wrap"><div class="top"><span>▰▰▰ &nbsp; Mesa intradiária &nbsp; / &nbsp; Dados</span><span>Gerado em {hoje} BRT</span></div>
    <h1>Banco local da mesa</h1><p>SQLite · esquema 1 · {tamanho:.1f} MiB no banco · {espaco:.1f} GiB livres na unidade</p>
    <div class="cards">{cabecalho}</div></div></header>
    <main>{'<div class="aviso">Espaço livre abaixo de 10 GiB. Antes de gravar um fluxo contínuo, reserve espaço para os dados, o diário e as cópias.</div>' if espaco < 10 else ""}
    <div class="grid"><section><div class="label">01 / Arquivo histórico</div><h2>Velas por intervalo</h2>{dist}<p>{n(res["conflitos"])} conflitos excluídos dos totais. O histórico não atualiza a hora do último negócio.</p>
    <p><b>Eventos individuais de mercado</b> · {n(res["negocios"])} negócios e {n(res["ofertas_l1"])} ofertas L1. O estado da conexão opcional com a XP aparece no painel principal.</p></section>
    <section><div class="label">02 / Decisões</div><h2>Memória por versão</h2>{versoes}<p>{n(res["pareceres"])} pareceres de autores. Só as decisões de aprovar ou vetar contam como votos. Há {n(res["eventos"])} registros de eventos, incluindo observações repetidas entre rodadas.</p></section></div>
    <section><div class="label">03 / Professor</div><h2>O que já se sabia a cada rodada</h2>
    <p>Última versão simulada. As medições que dependem de velas posteriores aparecem apenas quando essas velas já estavam disponíveis.</p>
    {historico}<p>Medidas são leituras direcionais com desfecho. Acertos de direção não medem retorno financeiro.</p></section>
    <section><div class="label">04 / Importações</div><h2>Até 12 rodadas recentes</h2>{ultimas}</section>
    <section><div class="label">05 / Cópias e exportações</div><h2>{dados_frios}</h2>
    {'<p class="aviso">' + aviso + "</p>" if aviso else ""}
    <p>O banco em uso, o histórico, a carteira demo e as séries permanecem na pasta da mesa.</p></section>
    <footer>Retrato local em modo de leitura. Execute <code>Atualizar-Banco.cmd</code> para sincronizar e reabrir este resumo ou <code>Pesquisar-Banco.cmd</code> para consultar termos. Use <code>Iniciar.cmd</code> para sincronizar após cada rodada manual.</footer></main></body></html>"""
    with tempfile.NamedTemporaryFile(
        "w", dir=destino.parent, delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(doc)
    p = Path(tmp.name)
    try:
        p.replace(destino)
    finally:
        p.unlink(missing_ok=True)
