// Carteira experimental, pareceres e diário. Suspenda a consulta ao sair da página.
let estadoWallet7 = {},
  timerWallet7 = 0,
  abaWallet7 = "carteira",
  selecionadoWallet7 = "scout",
  sessaoWallet7 = 0;
const abasWallet7 = [
  ["carteira", "Carteira", "fantasma"],
  ["hipoteses", "Hipóteses", "radar"],
  ["pesquisa", "Pesquisa", "lab"],
  ["agentes", "10 agentes", "equipe"],
  ["teses", "Diário", "historico"],
  ["mercado", "Cotações e relógio", "tempo"],
];
const dataW7 = (t) => (num(t) ? stamp(new Date(t * 1000).toISOString()) : "—");
const valW7 = (v) =>
  num(v) ? v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—";
const txW7 = (v) => (num(v) ? `<span class="${cor(v)}">${signed(v, " R", 2)}</span>` : "—");
const relW7 = (r) =>
  r?.estado === "confirmado"
    ? `UTC${r.offset_s >= 0 ? "+" : "−"}${String(Math.floor(Math.abs(r.offset_s) / 3600)).padStart(2, "0")}:${String(Math.floor(Math.abs(r.offset_s) / 60) % 60).padStart(2, "0")}`
    : "Sem confirmação";
const textoRelogio7 = (r) =>
  r?.estado === "confirmado"
    ? `Deslocamento ${relW7(r)} confirmado em ${r.confirmacoes} ativos. Para obter UTC, a V8 subtrai ${fmt(r.offset_s, 0)} s dos horários brutos dos ticks e das velas.`
    : r?.mensagem || "Aguardando a primeira consulta ao terminal.";
let acompanharW7 = false,
  temporizadorW7 = 0;
function agendarPosicoes7() {
  clearTimeout(temporizadorW7);
  if (!ativo8(estadoWallet7.carteira) || estadoWallet7.erro) acompanharW7 = false;
  if (!acompanharW7 || !online || pagina !== "demo7") return;
  temporizadorW7 = setTimeout(() => {
    if (!acompanharW7 || pagina !== "demo7") return;
    if (document.hidden || estadoWallet7.ocupado || ocupadoDemo7 || $("confirmarIA7")?.open)
      agendarPosicoes7();
    else iniciarWallet7("acompanhar");
  }, 30000);
}
function suspenderCarteira() {
  acompanharW7 = false;
  clearTimeout(temporizadorW7);
  clearTimeout(timerWallet7);
  sessaoWallet7++;
  par8 = autor8 = grupo8 = "";
  etapa8 = "todos";
  estadoWallet7 = {};
}
function abrirCarteira() {
  clearTimeout(timerWallet7);
  const sessao = ++sessaoWallet7;
  principal.innerHTML = `<div class="v7 w7">
 <section class="panel capaW7"><div><span class="cap7">${ico("shield")} MT5 &nbsp; / &nbsp; Conta demo</span><h1>Carteira experimental</h1><p>Operações simuladas no PC · Nenhuma ordem enviada ao MT5</p></div>
 <div class="comando7">
 <button class="btn borda" data-executar7="acompanhar">${ico("refresh")}Atualizar posições</button>
 <button class="btn borda" data-executar7="local">${ico("play")}Rodada local</button>
 <button class="btn launch" data-executar7="ia">${ico("equipe")}Analisar com IA</button></div>
 </section>
 <div id="progressoW7" role="status"></div>
 <div class="sub5 navW7">${seg5(abasWallet7, abaWallet7, "data-carteira7")}<span id="seloW7"></span></div>
 <div id="corpoW7" class="v7"></div><div id="mercadoDemo7" hidden></div>
 <dialog id="confirmarIA7"><h2>Rodada com seis pareceres de IA</h2><p>Envia ao Codex apenas cotações, indicadores e contextos públicos. Somente se houver plano elegível, usa até seis sessões da sua cota. Os quatro auxiliares rodam localmente.</p><p>A carteira registra só operações simuladas, com aprovação dos outros cinco autores e nova verificação de preço.</p>
 <form method="dialog" class="comando7"><button value="cancelar" class="btn borda" autofocus>Cancelar</button><button value="confirmar" class="btn launch">Confirmar uma rodada</button></form></dialog></div>`;
  $("confirmarIA7").addEventListener("close", (e) => {
    if (e.currentTarget.returnValue === "confirmar" && pagina === "demo7") iniciarWallet7("ia");
  });
  painelCotacoes7();
  atualizarWallet7();
  if (online) consultarWallet7(sessao);
}
function avisoWallet7() {
  if (!$("progressoW7")) return;
  const x = estadoWallet7,
    on = x.ocupado;
  principal
    .querySelectorAll("[data-executar7]")
    .forEach((b) => (b.disabled = !online || !!on || ocupadoDemo7));
  if ($("lerDemo7")) $("lerDemo7").disabled = !online || !!on || ocupadoDemo7;
  $("progressoW7").innerHTML = on
    ? `<div class="panel loadingW7"><div class="h7"><b>${esc(x.mensagem || "Verificando o terminal")}</b><b>${unit(x.n || 1, "%", 0)}</b></div>${barreira7(x.n, 100)}</div>`
    : x.erro
      ? `<div class="exp7">${ico("alerta")}<span>${esc(x.erro)} Os últimos dados salvos foram preservados.</span></div>`
      : !online
        ? `<div class="exp7">${ico("folder")} Abra Iniciar-Demo.cmd para consultar o banco de testes e a conta demo no Windows.</div>`
        : "";
}
async function consultarWallet7(sessao) {
  if (sessao !== sessaoWallet7 || pagina !== "demo7") return;
  try {
    const res = await fetch("/demo-estado", {
      cache: "no-store",
      headers: { "X-Mesa": token },
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) throw Error();
    const x = await res.json();
    if (sessao !== sessaoWallet7) return;
    const mudou = estadoWallet7.ocupado || estadoWallet7.versao !== x.versao;
    estadoWallet7 = x;
    if (x.ocupado) {
      avisoWallet7();
      timerWallet7 = setTimeout(() => consultarWallet7(sessao), 900);
      return;
    }
    if (mudou && x.amostra && !x.erro) {
      sessaoDemo7 = x.amostra;
      desenharDemo7();
    }
    atualizarWallet7();
  } catch {
    if (sessao === sessaoWallet7) {
      estadoWallet7.erro = "Servidor da demo indisponível. Verifique a janela local.";
      avisoWallet7();
      if (estadoWallet7.ocupado) timerWallet7 = setTimeout(() => consultarWallet7(sessao), 4000);
    }
  }
}
async function iniciarWallet7(acao) {
  if (!online || estadoWallet7.ocupado || ocupadoDemo7) return;
  clearTimeout(timerWallet7);
  const sessao = ++sessaoWallet7;
  Object.assign(estadoWallet7, { n: 1, mensagem: "Verificando o terminal local", ocupado: true, erro: "" });
  avisoWallet7();
  try {
    const res = await fetch("/demo-carteira", {
      method: "POST",
      headers: { "X-Mesa": token, "Content-Type": "application/json" },
      body: JSON.stringify({ acao, confirmar_ia: acao === "ia" }),
      signal: AbortSignal.timeout(10000),
    });
    if (sessao !== sessaoWallet7) return;
    if (res.status !== 202)
      throw Error(res.status === 409 ? "Outra consulta está em andamento." : "A solicitação não foi aceita.");
    await consultarWallet7(sessao);
  } catch (e) {
    if (sessao === sessaoWallet7) {
      estadoWallet7.ocupado = false;
      estadoWallet7.erro =
        e.message || "Sem retorno do servidor. Atualize a página antes de tentar outra vez.";
      avisoWallet7();
    }
  }
}
function posicaoW7(p) {
  const range = Math.abs(p.alvo - p.stop),
    sent = p.lado === "compra" ? 1 : -1,
    pos = (v) => (range ? maxmin5((100 * sent * (v - p.stop)) / range) : 0);
  return `<article class="posW7"><div class="h7"><h3>${esc(p.simbolo)} · ${esc(p.lado)}</h3>${selo7(nome(p.autor, 1), "b5")}<strong>${txW7(p.r)}</strong></div>
 <div class="reguaW7"><i style="left:${pos(p.entrada)}%" title="Entrada"></i><b style="left:${pos(p.preco)}%" title="Última marca"></b></div>
 ${stats([
   ["Stop", precoDemo8(p.stop)],
   ["Entrada", precoDemo8(p.entrada)],
   ["Última marca", precoDemo8(p.preco)],
   ["Alvo", precoDemo8(p.alvo)],
   ["Resultado", valW7(p.resultado)],
   ["Até · BRT", dataW7(p.validade_s)],
 ])}
 <p class="soft">Entrada em ${dataW7(p.abertura_s)} · Última marca em ${dataW7(p.marca_s)} BRT</p>
 ${p.lacuna ? `<p class="exp7">${esc(p.motivo || "Sem cobertura contínua. Tente atualizar novamente.")}</p>` : ""}</article>`;
}
function saidasW7(c) {
  return `<section class="panel pad">${h7("Operações encerradas", selo7(n7(c.inconclusivas || 0) + " inconclusivas"))}
 ${
   lista(c.historico).length
     ? tabela7(
         [
           "Saída · BRT",
           "Autor",
           "Ativo",
           "Lado",
           "Entrada",
           "Stop",
           "Alvo",
           "Saída",
           "Resultado",
           "R",
           "Desfecho",
         ],
         c.historico.map((p) => [
           dataW7(p.fechamento_s),
           esc(nome(p.autor, 1)),
           esc(p.simbolo),
           esc(p.lado),
           precoDemo8(p.entrada),
           precoDemo8(p.stop),
           precoDemo8(p.alvo),
           precoDemo8(p.saida),
           valW7(p.resultado),
           txW7(p.r),
           esc(p.motivo || p.estado),
         ]),
       )
     : '<p class="soft">As saídas por stop, alvo ou vencimento aparecerão aqui, com preço e horário.</p>'
 }</section>`;
}
function resumoW7(c, a) {
  const saldo = c.saldo ?? 10000,
    delta = c.resultado || 0,
    listaAtiva = lista(c.posicoes);
  const conj = lista(a.ativos),
    pend = lista(a.agentes).filter((x) => votantes.includes(x.id) && !x.propostas).length;
  const narr = !a.corte_s
    ? "Abra o MT5 com a conta demo e inicie uma rodada local para testar as regras dos dez agentes."
    : a.relogio && a.relogio.estado !== "confirmado" && a.avaliados === 0
      ? `Leitura bloqueada pelo relógio. ${textoRelogio7(a.relogio)} Use Atualizar posições para conferir uma nova leitura.`
      : a.propostas?.length
      ? `${a.propostas.length} planos na revisão final. Consulte a decisão de cada agente no Diário.`
      : `${pend} autores sem proposta. Não houve votação. Confira os motivos por par e os pareceres dos agentes.`;
  const med = (t, v, d) => `<div><span>${t}</span><strong>${v}</strong><small>${d}</small></div>`;
  return `<div class="painelW7"><section class="panel pad balW7">${h7("Patrimônio simulado", selo7("Unidades fictícias", "green"))}
 <div class="capitalW7">${valW7(c.patrimonio ?? saldo)} <span class="${cor(delta)}">${signed(delta, "", 2)} realizado</span></div>
 <div class="numerosW7">${med("Saldo", valW7(saldo), "Capital inicial 10.000")}${med("Em aberto", valW7(c.resultado_aberto || 0), `${c.abertas || 0} posições`)}${med("Resultado em R", txW7(c.r_total || 0), `${c.fechadas || 0} encerradas`)}</div>
 <div class="trilhosW7">${[
   ["Risco diário", c.risco_dia_pct || 0, 1],
   ["Exposição", c.exposicao_pct || 0, 10],
 ]
   .map(
     ([nome, v, total]) =>
       `<div><span>${nome}<b>${unit(v, "%", 2)} / ${total}%</b></span>${barreira7(v, total, v >= total ? "amber" : "green")}</div>`,
   )
   .join("")}</div></section>
 <section class="panel pad rondaW7">${h7("Última rodada", selo7(a.modo === "ia" ? "Com IA" : a.modo ? "Local" : "Aguardando", "b5"))}
 <div class="numerosW7">${med("Ativos", a.avaliados ?? "—", `de ${a.total ?? "—"} no corte`)}${med("Agentes", a.agentes?.length ?? "—", a.modo === "ia" ? `${Object.keys(a.pareceres_ia || {}).length}/6 com IA` : "Regras locais")}${med("Teses", a.propostas?.length ?? "—", `${a.votos || 0} avaliações`)}</div>
 <div class="exp7">${ico("lupa")}<span>${esc(narr)}</span></div>
 <div class="res7"><span>${a.corte_s ? dataW7(a.corte_s) + " BRT" : "Início manual"}</span><button class="textbtn" data-carteira7="agentes">Ver pareceres ${ico("frente")}</button></div></section></div>
 ${fluxo8(c, a)}
 <section class="panel pad">${h7("Posições abertas", selo7(listaAtiva.length + " em acompanhamento", listaAtiva.length ? "green" : "soft"))}
 ${listaAtiva.length ? listaAtiva.map(posicaoW7).join("") : `<p class="soft">Nenhuma posição aberta. A entrada exige cinco aprovações externas, pelo menos 2R líquidos e dados atuais.</p>`}
 ${auto8(c)}
 <p class="rodape6">O acompanhamento começa em modo manual. Use Atualizar posições durante a janela de 30 minutos e no vencimento. Sem uma sequência completa de ticks, o resultado pode ficar inconclusivo.</p></section>
 ${
   conj.length
     ? `<section class="panel pad">${h7("Triagem por ativo", `<button class="textbtn" data-carteira7="mercado">${ico("tempo")} Conferir relógios</button>`)}
 <p class="soft">${esc(textoRelogio7(a.relogio))}</p><div class="motivosW7">${conj.map((x) => `<div><strong>${esc(x.simbolo)}</strong>${selo7(x.estado, x.estado === "Bloqueado" ? "amber" : "b5")}<span>${esc(x.motivo)}</span></div>`).join("")}</div></section>`
     : ""
 }
 ${saidasW7(c)}`;
}

function equipeW7(c, a) {
  const ags = lista(a.agentes),
    id = selecionadoWallet7,
    item = ags.find((x) => x.id === id),
    aux = !votantes.includes(id);
  const perf = (k) => lista(c.agentes).find((x) => x.id === k) || {},
    p = perf(id),
    ia = a.pareceres_ia?.[id];
  const diags = lista(item?.diagnosticos);
  return `<div class="equipeW7">
 <section class="panel pad">${h7("Equipe da demo", selo7("6 autores · 4 auxiliares"))}
 <div class="autoresW7">${ids.map((k) => `<button data-perfilw7="${k}" ${visto(k, id)}>${ico7(k)}<span><b>${esc(nome(k, 1))}</b><small>${esc(ags.find((x) => x.id === k)?.estado || "Sem leitura")}</small></span>${ico("frente")}</button>`).join("")}</div>
 </section>
 <section class="panel pad">${h7(nome(id), selo7(aux ? "Especialista" : ia ? "Parecer de IA" : a.modo === "ia" ? "IA sem resposta" : "Autor local", ia ? "green" : "b5"))}
 <p class="soft">${esc(nome(id, 3))}</p>
 ${ia ? `<div class="exp7 opiniaoW7">${ico("equipe")}<div><b>Leitura inicial · ${a.leitura_inicial?.avaliados ?? "—"} ativos enviados à IA</b><p>${esc(ia.motivo)}</p></div></div>` : ""}
 ${item ? `<h3>Revisão local · ${item.leituras} leituras</h3><p class="soft">${esc(item.motivo)}</p>` : ""}
 <div class="motivosW7">${diags.map((d) => `<div><b>${esc(d.simbolo)}</b>${selo7(d.decisao || d.lado || "Triagem", d.decisao === "vetar" ? "red" : d.decisao === "aprovar" ? "green" : "soft")}<span>${esc(d.motivo)}</span></div>`).join("")}</div>
 <h3>Histórico do agente</h3>${stats(
   aux
     ? [
         ["Avaliações", n7(p.avaliacoes)],
         ["Vetos", n7(p.vetos)],
         ["Participações", n7(p.participacoes)],
       ]
     : [
         ["Propostas", n7(p.propostas)],
         ["Entradas", n7(p.aprovadas)],
         ["Encerradas", n7(p.fechadas)],
         ["Inconclusivas", n7(p.inconclusivas)],
         ["Resultado", p.fechadas ? valW7(p.resultado) : "—"],
         ["Média em R", unit(p.r_medio, " R", 2)],
       ],
 )}</section></div>
 <section class="panel pad">${h7("Resultados por agente")}
 <p class="soft">Só o autor recebe o resultado de cada posição. As avaliações dos demais participantes são contabilizadas separadamente. Operações inconclusivas ficam fora do cálculo de acerto.</p>
 ${tabela7(
   [
     "Agente",
     "Propostas",
     "Entradas",
     "Avaliações",
     "Vetos",
     "Abertas",
     "Fechadas",
     "Acerto",
     "R total",
     "Resultado",
   ],
   ids.map((k) => {
     const x = perf(k),
       autor = votantes.includes(k);
     return [
       esc(nome(k, 1)),
       autor ? n7(x.propostas) : "—",
       autor ? n7(x.aprovadas) : "—",
       n7(x.avaliacoes),
       n7(x.vetos),
       autor ? n7(x.abertas) : "—",
       autor ? n7(x.fechadas) : "—",
       unit(x.acerto_pct, "%", 1),
       x.fechadas ? txW7(x.r_total) : "—",
       x.fechadas ? valW7(x.resultado) : "—",
     ];
   }),
 )}</section>`;
}
function diarioW7(c, a) {
  const ls = lista(c.ultimas);
  const parecer = (x) =>
    `<div class="exp7"><b>${esc(nome(x.agente, 1))}</b>${selo7(x.decisao, x.decisao === "aprovar" ? "green" : x.decisao === "vetar" ? "red" : "amber")}<span>${esc(x.motivo)} ${esc(x.motivo_ia || "")}</span></div>`;
  return `<section class="panel pad">${h7("Registro de rodadas", selo7("Últimas 30", "b5"))}
 ${
   lista(c.registros).length
     ? tabela7(
         ["Horário · BRT", "Modo", "Avaliados", "Teses", "Avaliações", "Entradas"],
         c.registros.map((x) => [
           dataW7(x.instante),
           x.modo === "ia" ? "Com IA" : "Local",
           n7(x.avaliados) + " / " + n7(x.total),
           n7(x.propostas),
           n7(x.votos),
           n7(x.entradas),
         ]),
       )
     : '<p class="soft">Ainda sem rodada salva na demo.</p>'
 }</section>
 <section class="panel pad">${h7("Propostas recentes", selo7((c.rodadas || 0) + " rodadas · " + (c.propostas || 0) + " propostas", "b5"))}
 ${
   ls.length
     ? ls
         .map(
           (
             p,
           ) => `<details class="teseW7"><summary>${esc(p.simbolo + " · " + p.lado)} · ${esc(nome(p.autor, 1))} · ${dataW7(p.instante_s)} ${selo7(p.aprovada ? "Entrada simulada" : "Rejeitada", p.aprovada ? "green" : "amber")}</summary>
 ${stats([
   ["Entrada", precoDemo8(p.entrada)],
   ["Stop", precoDemo8(p.stop)],
   ["Alvo", precoDemo8(p.alvo)],
   ["Relação", unit(p.rr, " R", 2)],
 ])}
 ${p.risco_conjunto?stats([["Risco no fator",unit(p.risco_conjunto.comprometido_pct,"%")],["Reserva por tese",unit(p.risco_conjunto.reserva_pct,"%")],["Exposição",unit(p.exposicao_pct,"%")],["Estresse",unit(p.estresse_pct,"%")]]):""}
 <p>${esc(p.motivo)}</p><p class="soft">${esc(p.motivo_carteira)}</p>${lista(p.bloqueios)
   .map((x) => `<p class="soft">${esc(x)}</p>`)
   .join("")}
 <h3>Votos dos outros autores</h3>${lista(p.votos).map(parecer).join("")}<h3>Verificações auxiliares</h3>${lista(p.auxiliares).map(parecer).join("")}
 </details>`,
         )
         .join("")
     : '<p class="soft">Nenhum plano chegou à votação. Confira os pareceres por agente e os bloqueios por ativo.</p>'
 }
 ${lista(a.retiradas)
   .map((p) => `<div class="exp7">${esc(nome(p.autor, 1) + " · " + p.simbolo + " · " + p.motivo)}</div>`)
   .join("")}</section>
 ${saidasW7(c)}
 <section class="panel pad">${h7("Agenda e notícias da última rodada")}<p class="soft">A cobertura é exibida por ativo. As fontes da B3 são verificadas quando a conta disponibiliza ações brasileiras. Uma manchete isolada não comprova direção.</p>
 ${Object.keys(a.fontes_demo?.macro || {})
   .map((s) => {
     const m = a.fontes_demo.macro[s],
       n = a.fontes_demo.noticias[s];
     return `<details class="teseW7"><summary>${esc(s)} · ${selo7(m.bloqueio || n.bloqueio ? "Com restrições" : "Fontes presentes", m.bloqueio || n.bloqueio ? "amber" : "green")}</summary><p><b>${esc(m.fonte)}</b> · ${esc(m.motivo)}</p><p><b>${esc(n.fonte)}</b> · ${esc(n.motivo)} · ${dataW7(n.evento_s)}</p></details>`;
   })
   .join("")}</section>`;
}
function atualizarWallet7() {
  if (!$("corpoW7")) return;
  agendarPosicoes7();
  avisoWallet7();
  const c = estadoWallet7.carteira || {},
    a = c.ultima_analise || {},
    m = abaWallet7 === "mercado";
  document
    .querySelectorAll(".navW7 [data-carteira7]")
    .forEach((b) => b.setAttribute("aria-pressed", String(abaWallet7 === b.dataset.carteira7)));
  $("seloW7").innerHTML = a.relogio
    ? `${ico("tempo")} Última rodada · ${esc(relW7(a.relogio))} · ${a.relogio.confirmacoes} confirmações`
    : "Aguardando análise";
  const leitura = [sessaoDemo7, estadoWallet7.amostra]
    .filter(x => x?.ok && x.relogio && Number.isFinite(Date.parse(x.consulta_utc)))
    .sort((x,y) => Date.parse(y.consulta_utc) - Date.parse(x.consulta_utc))[0];
  if (leitura && (!a.corte_s || Date.parse(leitura.consulta_utc) > a.corte_s * 1000)) {
    const instante = stamp(leitura.consulta_utc);
    $("seloW7").innerHTML = `${ico("tempo")} Última leitura · ${esc(instante)} BRT · ${esc(relW7(leitura.relogio))} · ${esc(leitura.relogio.confirmacoes)} confirmações`;
  }
  $("mercadoDemo7").hidden = !m;
  $("corpoW7").hidden = m;
  if (m) {
    desenharDemo7();
    return;
  }
  $("corpoW7").innerHTML =
    lista(c.avisos)
      .map((x) => `<div class="exp7">${ico("alerta")}${esc(x)}</div>`)
      .join("") +
    (abaWallet7 === "pesquisa" ? pesquisa8(c) : abaWallet7 === "hipoteses" ? hipoteses8(a) : abaWallet7 === "agentes" ? equipeW7(c, a) : abaWallet7 === "teses" ? diarioW7(c, a) : resumoW7(c, a)) +
    `<details class="panel pad ajudaW7"><summary>Como usar a carteira e interpretar o risco</summary>
 <p><b>Rodada local</b> consulta o MT5, a agenda e as notícias. Aplica as regras dos dez agentes no PC, sem enviar cotações à IA. <b>Analisar com IA</b> exige confirmação e só consulta os seis perfis do Codex se houver plano elegível. Os auxiliares revisam as evidências, o risco e o histórico local.</p>
 <p><b>Atualizar posições</b> verifica apenas a conta demo e os ticks necessários para acompanhar as posições existentes. Não abre novas posições. Faça uma atualização antes de 30 minutos e outra logo após o vencimento. Sem histórico íntegro, o resultado pode ficar inconclusivo.</p>
 <p>Capital de teste de 10.000 unidades. Cada R corresponde ao risco inicial da posição. O risco por tese é limitado a 0,25%, com 1% diário e exposição total de 10%. Os dados ficam em dados/demo.sqlite, separados por conta. Preserve também demo.local para recuperar o vínculo. Não há envio de ordens.</p></details>`;
}
principal.addEventListener("change", (e) => {
  if (e.target.id === "autoW7") {
    acompanharW7 = e.target.checked;
    agendarPosicoes7();
  }
});
principal.addEventListener("click", (ev) => {
  const b = ev.target.closest("button");
  if (!b || pagina !== "demo7") return;
  if (b.dataset.carteira7) {
    abaWallet7 = b.dataset.carteira7;
    atualizarWallet7();
    document.querySelector('.navW7 [aria-pressed="true"]')?.focus({ preventScroll: true });
    if (!b.closest(".navW7")) document.querySelector(".navW7")?.scrollIntoView({block:"nearest"});
  }
  if (b.dataset.perfilw7) {
    selecionadoWallet7 = b.dataset.perfilw7;
    atualizarWallet7();
    principal.querySelector('[data-perfilw7][aria-pressed="true"]')?.focus({ preventScroll: true });
  }
  const acao = b.dataset.executar7;
  if (acao === "ia") {
    const d = $("confirmarIA7");
    d.returnValue = "";
    d.showModal();
  } else if (acao) iniciarWallet7(acao);
});
