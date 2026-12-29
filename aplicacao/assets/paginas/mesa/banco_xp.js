// Inventário local, arquivos e comunicação com o diagnóstico da XP.
function guia7() {
  return `<div class="passos7"><div>${cap7("01  /  Navegador")}<h3>Fontes públicas</h3><p>Abra <b>Iniciar.cmd</b> para consultar preços ou simular com os seis analistas. Verifique o horário do negócio antes de usar uma referência da B3.</p></div>
 <div>${cap7("02  /  Windows")}<h3>Conecte a XP no computador</h3><p>Abra o MetaTrader 5 para Windows, entre no servidor real da XP e exiba PETR4, BOVA11 e os ativos desejados em Observação do Mercado. O WebTerminal é separado da ponte Python.</p></div>
 <div>${cap7("03  /  Leitura local")}<h3>Verifique antes da coleta</h3><p>Use <b>Diagnosticar-XP.cmd</b> e depois <b>Iniciar-XP-local.cmd</b>. Selecione Coletar sem IA. A ponte exige negócio e ofertas de até 15 s. Sem ordens e sem acesso à senha.</p></div></div>`;
}
// O SQLite e o arquivo podem estar em discos diferentes. Preserve valores iguais a zero.
function armazenamento7(db) {
  const p = db.parquet || {};
  const local = ["SQLite", unit(db.tamanho_mib, " MiB", 1)];
  if (num(db.livre_gib)) local.push(unit(db.livre_gib, " GiB", 1) + " livres");
  const arquivo = [];
  if (p.externo && p.acessivel) arquivo.push("Arquivo no HD");
  if (p.acessivel === false) {
    arquivo.push("Arquivo indisponível");
  } else {
    if (num(p.arquivos))
      arquivo.push(n7(p.arquivos) + (p.arquivos === 1 ? " exportação Parquet" : " exportações Parquet"));
    if (num(p.copias))
      arquivo.push(n7(p.copias) + (p.copias === 1 ? " cópia do SQLite" : " cópias do SQLite"));
    if (num(p.livre_gib)) arquivo.push(unit(p.livre_gib, " GiB", 1) + " livres");
    if (!p.disponivel) arquivo.push("Parquet indisponível");
  }
  const avisos = [...new Set([p.aviso, ...lista(db.avisos)].filter(Boolean))];
  return pe6(local.join(" · ")) + (arquivo.length ? pe6(arquivo.join(" · ")) : "") +
    avisos.map((t) => `<p class="exp7">${esc(t)}</p>`).join("");
}

function banco7(el, r) {
  const db = professor.banco7 || {},
    x = r.mt57,
    ligado = x?.habilitado,
    demo = isDemo(r);
  const estado = demo
    ? "Demonstração"
    : db.estado === "ok"
      ? "Sincronizado"
      : db.estado === "parcial"
        ? "Parcial"
        : "Indisponível";
  const dados = [
    ["Rodadas", db.rodadas],
    ["Retratos", db.retratos],
    ["Velas válidas", db.velas_validas],
    ["Conflitos", db.conflitos],
    ["Pareceres", db.pareceres],
    ["Leituras", db.leituras],
    ["Teses", db.teses],
    ["Votos", db.votos],
    ["Negócios", db.negocios],
    ["Ofertas L1", db.ofertas_l1],
  ];
  const cortes = lista(db.cortes),
    cal = lista(db.calibracao);
  el.innerHTML = `<div class="v7"><div class="par7"><section class="panel pad">
 ${h7("Memória local", selo7(estado, db.estado === "ok" ? "green" : "amber"))}
 <p class="soft">${demo ? "Dados fictícios excluídos do histórico." : "Banco completo na última atualização do painel."}</p>
 ${
   demo
     ? ""
     : `<div class="db7">${dados.map(([t, v]) => `<div><small>${t}</small><b>${n7(v)}</b></div>`).join("")}</div>
 ${armazenamento7(db)}`
 }</section>
 <section class="panel pad">${h7("XP · MetaTrader 5", selo7(demo ? "Exemplo" : ligado ? (x.conectado ? "Conectado na rodada" : "Sem conexão") : "Desligado na rodada", x?.conectado ? "green" : "soft"))}
 <p class="soft">Origem do registro selecionado · ${stamp(r.inicio)} BRT</p>
 <div class="xp7">${ico("shield")}<div><b>${demo ? "Ambiente de demonstração" : ligado ? esc(x.status) : "Nenhuma leitura do MT5 nesta rodada"}</b><p>${demo ? "Sem acesso à corretora." : professor.modo7?.xp ? (privado7() ? "Os dados da XP ficam no PC. Use Analisar esta coleta para reavaliar os finalistas com fontes públicas." : "Modo XP com análise externa habilitada pelo operador.") : "Para a conexão local, use o programa do Windows e o inicializador da XP."}</p></div></div>
 ${
   ligado
     ? stats([
         ["Consultados", n7(x.simbolos)],
         ["Válidos", n7(x.validos)],
         ["Eventos", n7(x.eventos)],
         ["Descartados", n7(x.descartados)],
       ])
     : pe6(
         "A V8 não lê contas ou cotações de abas abertas no navegador. A conexão é encerrada após a coleta.",
       )
 }
 ${Object.entries(x?.motivos || {})
   .map(([k, v]) => `<p>${n7(v)} · ${esc(k)}</p>`)
   .join("")}
 ${online && !demo ? '<div class="dx7"><button id="dx7" class="textbtn">' + ico("sinal") + ' Testar conexão XP</button><small>Consulta local de PETR4 e BOVA11, sem gravação ou IA.</small><output id="retorno7" aria-live="polite"></output></div>' : ""}</section></div>
 <section class="panel pad">${h7("Como usar no seu PC")}${guia7()}</section>
 <section class="panel pad">${h7("Atualidade das cotações", abre7("radar", "Abrir radar"))}
 <p class="soft">Idade do último preço no início da análise, inclusive os bloqueados com horário conhecido. P95 é o tempo que abrange 95% da amostra. Referências ficam de fora.</p>
 ${
   r.qualidade7
     ? tabela7(
         ["Mercado", "Símbolos", "Elegíveis", "Com ofertas válidas", "Mediana", "P95", "Principal bloqueio"],
         r.qualidade7.map((g) => [
           esc(classes[g.classe]),
           n7(g.total),
           n7(g.validos),
           n7(g.ofertas),
           unit(g.mediana_s, " s", 1),
           unit(g.p95_s, " s", 1),
           esc(g.motivos?.[0]?.[0] || "—"),
         ]),
       )
     : '<p class="vazio7">Registro sem medições da V8.</p>'
 }</section>
 ${
   cortes.length
     ? `<section class="panel pad">${h7("Histórico indexado", abre7("historico", "Ver histórico"))}${tabela7(
         ["Corte BRT", "Versão", "Etapa", "Finalistas", "Leituras", "Teses", "Votos"],
         cortes.map((c) => [
           stamp(c.fim),
           esc(c.versao),
           c.modo === "coleta" ? "Coleta" : "Simulação",
           n7(c.finalistas),
           n7(c.leituras),
           n7(c.teses),
           n7(c.votos),
         ]),
       )}
 ${
   cal.length
     ? `<h3 class="cal7">Calibração por versão</h3>${tabela7(
         ["Versão", "Dias", "Leituras", "Mensuradas", "Acertos", "Pendentes", "Lacunas"],
         cal.map((k) => [
           esc(k.versao),
           n7(k.dias),
           n7(k.leituras),
           n7(k.medidas),
           n7(k.acertos),
           n7(k.pendentes),
           n7(k.lacunas),
         ]),
       )}`
     : ""
 }
 ${pe6("Backup-Banco.cmd cria uma cópia do SQLite. Arquivar-Parquet.cmd mantém os originais. Use Pesquisar-Banco.cmd para pesquisar localmente.")}</section>`
     : ""
 }</div>`;
}
principal.addEventListener("click", async (ev) => {
  const dx = ev.target.closest("#dx7");
  if (dx && online && !dx.disabled) {
    dx.disabled = true;
    const out = $("retorno7");
    out.textContent = "Verificando o terminal aberto no Windows…";
    try {
      const res = await fetch("/diagnostico-xp", {
        method: "POST",
        headers: { "X-Mesa": token, "Content-Type": "application/json" },
        body: "{}",
        signal: AbortSignal.timeout(39000),
      });
      if (res.status === 409) out.textContent = "Aguarde a conclusão da consulta em curso.";
      else if (!res.ok) throw Error();
      else {
        const v = await res.json();
        out.textContent = v.mensagem;
        out.dataset.ok = String(v.ok);
      }
    } catch {
      out.textContent = "Falha na consulta local. Abra Diagnosticar-XP.cmd ou atualize a página.";
    } finally {
      dx.disabled = false;
    }
    return;
  }
  const b = ev.target.closest("button[data-ativo7]");
  if (!b) return;
  foco7 = b.dataset.ativo7;
  tab5 = "metodos7";
  central5();
  const s = principal.querySelector(".ativo7");
  s?.focus({ preventScroll: true });
  if (s && s.getBoundingClientRect().top < 65) s.scrollIntoView({ block: "center" });
});
