"""Banco local da Mesa. O código do índice não abre contas, feeds ou sessões de IA."""

import argparse
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
from time import time_ns, perf_counter

if __package__:
    from . import fluxo, frio, velas
else:
    import fluxo, frio, velas

BASE = Path(__file__).resolve().parent
MESA = BASE.parent
ARQUIVO = MESA / "dados" / "mesa.sqlite"
APP = 0x4D455341
ESQUEMA = 1
AUTORES = frozenset(("scout", "macro", "noticias", "tecnico", "sentimento", "risco"))
EPOCA = datetime(1970, 1, 1, tzinfo=UTC)


def us(s):
    if not s:
        return None
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError("Data sem fuso")
    dt = t.astimezone(UTC) - EPOCA
    return (dt.days * 86400 + dt.seconds) * 1000000 + dt.microseconds


def codificar(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def validar_banco(c):
    if (
        c.execute("PRAGMA application_id").fetchone()[0] != APP
        or c.execute("PRAGMA user_version").fetchone()[0] != ESQUEMA
    ):
        raise ValueError(
            "Arquivo de outro aplicativo ou esquema incompatível. Preserve-o e confira a versão."
        )


@contextmanager
def abrir(arquivo=ARQUIVO, *, leitura=False, timeout=3):
    arquivo = Path(arquivo).resolve()
    if not leitura:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
    uri = arquivo.as_uri() + ("?mode=ro" if leitura else "?mode=rwc")
    with closing(sqlite3.connect(uri, uri=True, timeout=timeout, isolation_level=None)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        if leitura:
            c.execute("PRAGMA query_only=ON")
        else:
            if (
                not c.execute("PRAGMA application_id").fetchone()[0]
                and not c.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            ):
                ddl = (BASE / "modelo.sql").read_text(encoding="utf8")
                c.executescript(
                    f"BEGIN IMMEDIATE;\n{ddl}\n{velas.DDL}\n{fluxo.DDL}\n"
                    f"PRAGMA application_id={APP}; PRAGMA user_version={ESQUEMA}; COMMIT;"
                )
            validar_banco(c)
            if c.execute("PRAGMA journal_mode=DELETE").fetchone()[0].lower() != "delete":
                raise RuntimeError("Impossível confirmar journal DELETE.")
            c.execute("PRAGMA synchronous=FULL")
        validar_banco(c)
        yield c


@contextmanager
def escrita(c):
    c.execute("BEGIN IMMEDIATE")
    try:
        yield
        c.commit()
    except BaseException:
        c.rollback()
        raise


def inserir(c, tabela, *linha):
    c.execute(f"INSERT INTO {tabela} VALUES ({','.join('?' for _ in linha)})", linha)


def indexar(c, r, hash_json, instante):
    rid = r["id"]
    inserir(
        c,
        "rodadas",
        rid,
        us(r["inicio"]),
        us(r["fim"]),
        r["modo"],
        r["versao"],
        bool(r.get("amplo")),
        codificar(r.get("politica", {})),
        hash_json,
        r.get("sha256_series"),
        instante,
    )
    for s, d in r["mercado"].items():
        if d.get("simbolo", s) != s:
            raise ValueError("Símbolo divergente no retrato")
        oferta = d.get("oferta7") or d.get("oferta6") or {}
        # No legado a hora das pontas nativas não era registrada separadamente.
        prov = oferta.get("fonte")
        if not prov and d.get("bid") is not None and d.get("ask") is not None:
            prov = d.get("fonte")
        inserir(
            c,
            "retratos",
            rid,
            s,
            d.get("classe"),
            d.get("moeda"),
            d.get("fonte"),
            us(d.get("instante")),
            us(d.get("recebido_em")),
            us(d.get("fim_5m")),
            d.get("preco"),
            d.get("bid"),
            d.get("ask"),
            prov,
            us(oferta.get("instante") or d.get("oferta_em")),
            bool(d.get("valido")),
            bool(d.get("somente_referencia")),
            bool(d.get("selecionado")),
            d.get("motivo"),
        )
    for autor, grupo in r.get("diagnosticos", {}).items():
        for s, d in grupo.items():
            if d.get("simbolo", s) != s:
                raise ValueError("Símbolo divergente na leitura")
            campos = (
                "leitura",
                "motivo_primario",
                "confianca",
                "fundamento",
                "invalida",
                "observado",
                "limite",
                "reavaliar",
                "base_confianca",
            )
            inserir(c, "leituras", rid, s, autor, *(d.get(k) for k in campos))
            texto = " ".join(str(d[k]) for k in campos if d.get(k))
            inserir(c, "busca", rid, "leitura", autor + "|" + s, s, autor, texto)
    for p in r.get("propostas", []):
        s = p.get("simbolo") or None
        pid = p["id"]
        inserir(
            c,
            "pareceres",
            rid,
            pid,
            p["autor"],
            s,
            p.get("lado"),
            p.get("entrada"),
            p.get("stop"),
            p.get("alvo"),
            p.get("custo_bps"),
            p.get("rr"),
            p.get("tese"),
            codificar(p.get("vetos", [])),
            bool(p.get("aprovada")),
            p.get("estudo6"),
        )
        if p.get("simbolo") and p.get("tese"):
            inserir(c, "busca", rid, "tese", pid, s, p["autor"], p["tese"])
        positivos = set()
        for v in p.get("votos", []):
            if v["decisao"] in ("ausente", "sem_proposta"):
                continue
            if v.get("id") != pid or v["agente"] not in AUTORES:
                raise ValueError("Identidade de voto inválida")
            inserir(
                c, "votos", rid, pid, v["agente"], v["decisao"], v.get("motivo"), v.get("objecao")
            )
            texto = " ".join(str(v[k]) for k in ("motivo", "objecao") if v.get(k))
            if texto:
                inserir(c, "busca", rid, "voto", pid, s, v["agente"], texto)
            if v["decisao"] == "aprovar" and not (v.get("objecao") or "").strip():
                positivos.add(v["agente"])
        if p.get("aprovada") and (
            positivos != AUTORES - {p["autor"]} or p.get("vetos") or p.get("objecao")
        ):
            raise ValueError("Aprovação inconsistente com os votos ou vetos")
    for i, e in enumerate(r.get("eventos", [])):
        inserir(
            c,
            "eventos",
            rid,
            i,
            e.get("id"),
            e.get("fato_id"),
            e.get("simbolo"),
            e.get("fonte"),
            us(e.get("instante")),
            us(e.get("consultado_em")),
            us(e.get("agendado_em")),
            e.get("titulo"),
            e.get("url"),
        )
        inserir(c, "busca", rid, "evento", str(i), e.get("simbolo"), None, e.get("titulo") or "")
    for nome, estado in r.get("status_fontes", {}).items():
        inserir(c, "fontes", rid, nome, estado if isinstance(estado, str) else codificar(estado))
    for i, x in enumerate(r.get("fila6", {}).get("itens", []) + r.get("esperas6", [])):
        inserir(
            c,
            "fila",
            rid,
            i,
            x["simbolo"],
            x.get("autor"),
            x.get("estado"),
            x.get("motivo"),
            x.get("gatilho"),
            us(x.get("validade")),
        )


def calibrar(c, rid, prof):
    if prof.get("falhas_arquivo"):
        raise ValueError("O Professor encontrou séries inválidas.")
    for v in prof["versoes"]:
        for a in [v, *v["agentes"]]:
            inserir(
                c,
                "calibracao",
                rid,
                v["versao"],
                a.get("id", "mesa"),
                *(
                    a[k]
                    for k in (
                        "leituras",
                        "direcionais",
                        "avaliadas",
                        "acertos",
                        "pendentes",
                        "lacunas",
                        "dias",
                    )
                ),
            )


def _modulos():
    if not (MESA / "professor6.py").is_file():
        raise FileNotFoundError("O Professor deve estar na pasta da Mesa V8.")
    if str(MESA) not in sys.path:
        sys.path.insert(0, str(MESA))
    import professor6

    return professor6


def assinatura(p):
    with p.open("rb") as f:
        from hashlib import file_digest

        return file_digest(f, "sha256").hexdigest()


def sincronizar(raiz=MESA, arquivo=ARQUIVO, *, auditoria=False, professor=None, corte_id=None):
    """Importa somente lotes novos. Arquivos novos usam o último corte conhecido como piso."""
    t0 = perf_counter()
    raiz = Path(raiz)
    pasta = raiz / "historico"
    if not pasta.is_dir():
        raise FileNotFoundError("Histórico não encontrado. Verifique a instalação da mesa.")
    with abrir(arquivo) as c, escrita(c):
        agora = time_ns() // 1000
        # Conflitos são raros. Indexar só as exceções evita duas varreduras de
        # todas as velas por atualização, inclusive em bancos importados da V6.
        c.execute("CREATE INDEX IF NOT EXISTS excecoes_velas ON velas(conflito) WHERE conflito=1")
        antigos = {
            x["id"]: x
            for x in c.execute(
                "SELECT id,sha_json,sha_series,fim_us FROM rodadas ORDER BY fim_us,id"
            )
        }
        arquivos = sorted(pasta.glob("*.json"))
        ids = [p.stem for p in arquivos]
        if ids[: len(antigos)] != list(antigos):
            raise ValueError(
                "Faltam rodadas antigas ou há inserção retroativa. A base existente foi preservada."
            )
        prefixo = []
        novas = len(arquivos) - len(antigos)
        # Um único corte novo pode aproveitar o resultado do Professor já computado
        # pelo motor, sem reabrir os JSON e séries das rodadas anteriores.
        reutilizar = (
            novas == 1
            and corte_id == ids[-1]
            and isinstance(professor, dict)
            and isinstance(professor.get("versoes"), list)
            and not auditoria
        )
        ultimo = max((x["fim_us"] for x in antigos.values()), default=-1) if reutilizar else -1
        for arq in arquivos:
            rid = arq.stem
            if not re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", rid):
                raise ValueError("Nome de rodada inválido")
            anterior = antigos.get(rid)
            if anterior and (reutilizar or not (novas or auditoria)):
                continue
            conteudo = arq.read_bytes()
            hash_json = sha256(conteudo).hexdigest()
            if anterior and anterior["sha_json"] != hash_json:
                raise ValueError("Arquivo JSON já importado foi modificado: " + rid)
            r = json.loads(conteudo)
            fim = us(r["fim"])
            if r["id"] != rid or fim is None or fim < ultimo:
                raise ValueError("Identidade ou ordem temporal inválida: " + rid)
            ultimo = fim
            if r.get("sha256_series") or r.get("arquivo_series"):
                base = arq.with_suffix(".series.gz")
                if r.get("arquivo_series") != base.name or (
                    (auditoria or not anterior) and assinatura(base) != r.get("sha256_series")
                ):
                    raise ValueError("Série divergente: " + rid)
            prefixo.append(r)
            if anterior:
                continue
            indexar(c, r, hash_json, agora)
            # Nunca aplicar um resultado agregado atual a um corte anterior.
            if reutilizar:
                calibrar(c, rid, professor)
            elif any(x["modo"] == "simulacao" for x in prefixo):
                calibrar(c, rid, _modulos().revisar(prefixo, raiz))
        paginas = velas.sincronizar(c, raiz, agora)
        if auditoria:
            verificar(c)
            c.execute("INSERT INTO busca(busca) VALUES('integrity-check')")
    return dict(
        rodadas_novas=novas, paginas_atualizadas=paginas, segundos=round(perf_counter() - t0, 3)
    )


def verificar(c):
    validar_banco(c)
    if (
        c.execute("pragma integrity_check").fetchone()[0] != "ok"
        or c.execute("pragma foreign_key_check").fetchone()
    ):
        raise ValueError("A integridade do banco não foi confirmada.")


def memoria(c, versao, agente, simbolo, antes_us, termo=None, limite=5):
    """Recorte para revisão. Nada é enviado à IA ou ao exterior por esta função."""
    if (
        agente not in AUTORES
        or type(antes_us) != int
        or type(limite) != int
        or not 1 <= limite <= 20
    ):
        raise ValueError(
            "Use um papel válido, o corte UTC em microssegundos e de 1 a 20 resultados."
        )
    params = [versao, agente, simbolo, antes_us]
    sql = """SELECT m.rodada_id,m.disponivel_us,m.direcao,m.motivo,m.confianca,m.observado,
                  m.limite,m.invalida,m.reavaliar,m.fundamento FROM memoria m
           WHERE m.versao=? AND m.agente=? AND m.simbolo=? AND m.disponivel_us<?"""
    if termo:
        sql += """ AND EXISTS(SELECT 1 FROM busca WHERE busca MATCH ? AND tipo='leitura'
                    AND rodada_id=m.rodada_id AND agente=m.agente AND simbolo=m.simbolo)"""
        params.append(frase(termo))
    return [
        dict(row)
        for row in c.execute(
            sql + " ORDER BY m.disponivel_us DESC,m.rodada_id DESC LIMIT ?", (*params, limite)
        )
    ]


def frase(termo):
    if not termo.strip() or len(termo) > 150:
        raise ValueError("Digite até 150 caracteres.")
    return '"' + termo.strip().replace('"', '""') + '"'


def resumo(c):
    tab = [
        "rodadas",
        "retratos",
        "eventos",
        "leituras",
        "pareceres",
        "votos",
        "negocios",
        "ofertas_l1",
    ]
    res = {t: c.execute("select count(*) from " + t).fetchone()[0] for t in tab}
    res["teses"] = c.execute("select count(*) from pareceres where simbolo is not null").fetchone()[
        0
    ]
    res["conflitos"] = c.execute("select count(*) from velas where conflito=1").fetchone()[0]
    res["velas_validas"] = c.execute("select count(*) from velas").fetchone()[0] - res["conflitos"]
    # No painel principal este campo substitui o indicador inicial, apenas local.
    arquivo = c.execute("PRAGMA database_list").fetchone()[2]
    if arquivo:
        res["parquet"] = frio.indicadores(frio.raiz_do_banco(arquivo))
    return res


def backup(arquivo=ARQUIVO, pasta=None):
    arquivo = Path(arquivo)
    if pasta is not None:
        return _copiar(arquivo, Path(pasta))
    return frio.gravar(
        frio.raiz_do_banco(arquivo),
        "copias",
        lambda alvo: _copiar(arquivo, alvo),
        frio.RESERVA + arquivo.stat().st_size,
    )


def _copiar(arquivo, pasta):
    pasta = Path(pasta)
    pasta.mkdir(exist_ok=True, parents=True)
    tmp = pasta / ("mesa-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%fZ") + ".parcial")
    destino = tmp.with_suffix(".sqlite")
    if destino.exists():
        raise FileExistsError("Já existe uma cópia com essa marca de tempo.")
    tmp.touch(exist_ok=False)
    try:
        with abrir(arquivo, leitura=True) as origem, closing(sqlite3.connect(tmp)) as copia:
            origem.backup(copia)
            verificar(copia)
        tmp.rename(destino)
    finally:
        tmp.unlink(missing_ok=True)
    return destino


def iniciar(abrir_navegador=True):
    _modulos()
    import mesa
    import servidor

    servidor.iniciar(mesa.executar, abrir=abrir_navegador)


def gerar_resumo():
    if __package__:
        from . import painel_banco
    else:
        import painel_banco

    with abrir(leitura=True) as c:
        c.execute("BEGIN")
        painel_banco.salvar(c, resumo(c), ARQUIVO, MESA / "Estado-Banco.html")


def buscar(c, termo):
    return [
        dict(x)
        for x in c.execute(
            """SELECT r.id AS rodada,r.versao,b.tipo,b.simbolo,b.agente,substr(b.texto,1,240) AS trecho
        FROM busca b JOIN rodadas r ON r.id=b.rodada_id
        WHERE busca MATCH ? ORDER BY r.fim_us DESC, b.rowid DESC LIMIT 15""",
            (frase(termo),),
        )
    ]


def main():
    p = argparse.ArgumentParser(description="Memória local da Mesa. Não opera no mercado.")
    p.add_argument(
        "modo",
        choices=("atualizar", "auditar", "buscar", "backup", "abrir", "resumo", "painel"),
        default="resumo",
        nargs="?",
    )
    p.add_argument("termo", nargs="?")
    args = p.parse_args()
    if args.modo == "abrir":
        iniciar()
        return
    if args.modo in ("auditar", "atualizar", "backup", "painel"):
        import shutil

        if shutil.disk_usage(MESA).free < frio.RESERVA:
            raise OSError("Espaço insuficiente para sincronizar com folga.")
        resp = sincronizar(auditoria=args.modo in ("auditar", "backup"))
        print("Sincronização", codificar(resp))
        if args.modo == "backup":
            print("Cópia SQLite verificada em", backup())
        gerar_resumo()
    if args.modo == "backup":
        return
    if args.modo == "painel":
        import webbrowser

        webbrowser.open((MESA / "Estado-Banco.html").as_uri())
    elif args.modo == "buscar":
        termo = args.termo or input("Termo de pesquisa > ")
        with abrir(leitura=True) as c:
            rows = buscar(c, termo)
        for row in rows:
            print(codificar(row))
        print("Resultados exibidos", len(rows))
    else:
        with abrir(leitura=True) as c:
            print(json.dumps(resumo(c), ensure_ascii=False, indent=2))
        print("Banco", ARQUIVO)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, sqlite3.Error, OSError, KeyError) as exc:
        sys.exit("Não foi possível concluir. " + str(exc))
