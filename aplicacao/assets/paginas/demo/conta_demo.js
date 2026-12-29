// Consulta de demonstração do MT5 e exibição das cotações da sessão.
let sessaoDemo7 = null,
  simboloDemo7 = "",
  periodoDemo7 = 5,
  consultaDemo7 = 0,
  ocupadoDemo7 = false;
function descartarDemo7() {
  suspenderCarteira();
  sessaoDemo7 = null;
  simboloDemo7 = "";
  periodoDemo7 = 5;
  consultaDemo7++;
  ocupadoDemo7 = false;
}
function painelDemo7() {
  abrirCarteira();
}
function painelCotacoes7() {
  $("mercadoDemo7").innerHTML =
    `<div class="v7 demo7"><div class="panel pad inicioDemo7"><div>${cap7("MetaTrader 5  /  Windows")}<h1>Conta de demonstração</h1>
 <p>Amostra manual em memória. Para conferir entradas ou encerrar posições, use Atualizar posições.</p></div>
 <div class="comando7"><button type="button" id="lerDemo7" class="btn launch" ${online ? "" : "disabled"}>${ico("sinal")}Ler conta demo</button><button id="zerar7" class="textbtn" hidden>Limpar dados</button></div></div>
 <div id="amostraDemo7" aria-live="polite"></div></div>`;
  desenharDemo7();
}
function introducaoDemo7() {
  return `<section class="panel pad"><div class="passos7"><div>${cap7("01  /  Terminal")}<h3>Abra o MT5 para Windows</h3><p>Entre na conta demo pelo próprio terminal. A V8 rejeita contas reais nesta área.</p></div>
 <div>${cap7("02  /  Símbolos")}<h3>Use a Observação do Mercado</h3><p>Mostre os símbolos que deseja verificar. A lista depende da corretora e do servidor. A mesa não altera suas preferências.</p></div>
 <div>${cap7("03  /  Conferência")}<h3>Confira ofertas e horários</h3><p>${online ? "Clique em Ler conta demo e compare as velas de 1 e 5 minutos." : "Abra Iniciar-Demo.cmd para consultar o terminal pelo navegador."} A amostra desaparece quando você sai desta aba.</p></div></div></section>`;
}
function medicaoRelogio8(relogio) {
  const linhas = Object.entries(relogio?.diagnostico || {});
  if (!linhas.length) return "";
  const status = {
    confirmado: "Confirmado", futuro: "Tick à frente", sem_avanco: "Sem novo tick",
    retrocesso: "Horário retrocedeu", fuso_divergente: "Desvios incompatíveis",
    intervalo_invalido: "Fora da janela", atrasado: "Tick atrasado",
    serie_indisponivel: "Série indisponível"
  };
  return `<details class="teseW7"><summary>Como o relógio foi medido</summary>
    <p class="soft">Cada linha compara a hora do tick, já ajustada pelo fuso candidato, com o relógio do PC. Um valor positivo indica que o tick ainda estava no futuro naquele instante.</p>
    ${tabela7(["Ativo", "Na chegada", "Espera", "Após a espera", "Resultado"],
      linhas.map(([simbolo, d]) => [esc(simbolo), unit(d.residuo_ms," ms"),
        unit(d.espera_ms," ms"), unit(d.residuo_final_ms," ms"), esc(status[d.resultado] || "Indeterminado")]))}</details>`;
}
function desenharDemo7() {
  const el = $("amostraDemo7");
  if (!el) return;
  const r = sessaoDemo7,
    ls = lista(r?.instrumentos);
  $("zerar7").hidden = !r;
  $("lerDemo7").disabled = ocupadoDemo7 || !online || estadoWallet7.ocupado;
  $("lerDemo7").innerHTML =
    ico("sinal") + (ocupadoDemo7 ? "Consultando…" : r ? "Atualizar amostra" : "Ler conta demo");
  if (ocupadoDemo7) {
    el.innerHTML = `<div class="xp7 painelEspera7">${ico("tempo")}Verificando a conta e comparando dois instantes no terminal local…</div>`;
    return;
  }
  if (!ls.length || !r?.ok) {
    el.innerHTML =
      (r ? `<div class="exp7">${ico("alerta")}<p>${esc(r.mensagem)}</p></div>` : "") + introducaoDemo7();
    return;
  }
  const d = ls.find((x) => x.simbolo === simboloDemo7) || ls[0];
  simboloDemo7 = d.simbolo;
  const variacoes = ls.filter((x) => x.mudanca).length,
    falhas = ls.filter((x) => !x.apto).length;
  const barras = lista(d["velas" + periodoDemo7]),
    tempos = barras.map((b) => b[0]);
  const lacunas = tempos.slice(1).filter((t, i) => t - tempos[i] !== periodoDemo7 * 60).length;
  const dec = (x) => (Number.isInteger(x.digitos) && x.digitos >= 0 && x.digitos <= 8 ? x.digitos : 6);
  const bid = fmt(d.bid, dec(d)),
    ask = fmt(d.ask, dec(d)),
    diff = signed(d.desvio_s, " s", 1);
  const horaBruta = (t) =>
    num(t) && Math.abs(t) < 8.64e12 ? new Date(t * 1000).toISOString().slice(11, 19) : "—";
  el.innerHTML = `<div class="estado7"><div>${selo7("Demo conectada", "green")}<span>${ico("tempo")} Consulta em ${stamp(r.consulta_utc)} BRT</span><span>${ico("sinal")}${variacoes} de ${ls.length} com mudança entre leituras</span></div>${selo7(r.b3 ? "Amostra de ações BR" : "Sem amostra B3", r.b3 ? "green" : "amber")}</div>
 <div class="demoGrid7"><section class="panel pad">${h7("Observação do mercado", selo7(n7(ls.length) + " ativos", "b5"))}
 <div class="cotDemo7 cabDemo7"><span>Ativo</span><span>Compra</span><span>Venda</span><span>Spread · pts</span></div>
 ${ls.map((x) => `<button class="cotDemo7" data-simbolo-demo="${esc(x.simbolo)}" ${visto(x.simbolo, d.simbolo)}><b>${esc(x.simbolo)}</b><span>${fmt(x.bid, dec(x))}</span><span>${fmt(x.ask, dec(x))}</span><span>${fmt(x.spread_pontos, 1)}</span></button>`).join("")}
 ${pe6("Selecione um ativo para conferir as velas. Spread em pontos do símbolo, conforme a precisão informada pelo terminal.")}
 ${lista(r.ausentes).length ? `<details class="listaDemo7"><summary>Sem amostra · ${r.ausentes.length}</summary>${lista(r.ausentes).map(s=>`<p><b>${esc(s)}</b> · ${esc(r.motivos_ausentes?.[s]||"Sem série válida ou indisponível neste servidor.")}</p>`).join("")}</details>` : ""}</section>
 <section class="panel pad gdemo7">${h7(
   d.simbolo + " · " + (d.classe === "forex" ? "Câmbio" : "Ações BR"),
   seg5(
     [
       ["1", "1 min"],
       ["5", "5 min"],
     ],
     String(periodoDemo7),
     "data-janela-demo",
   ),
 )}
 <div class="dprecos7"><div><span>Compra</span><b>${bid}</b></div><div><span>Venda</span><b>${ask}</b></div>${selo7(d.mudanca ? "Mudança observada" : "Sem mudança", d.mudanca ? "green" : "soft")}</div>
 ${graf6({ serie_5m: barras.map((b) => b.slice(1)) }).replace("velas de 5 minutos", "velas de " + periodoDemo7 + " min")}
 <div class="res7"><span>${barras.length} velas fechadas · ${periodoDemo7} min</span><span>${lacunas ? lacunas + " intervalos com lacuna" : "Sequência contínua"}</span></div>
 <div class="horaDemo7">${stats([
   ["Hora bruta do tick", horaBruta(d.tick_s)],
   ["Desvio bruto", diff],
   ["UTC corrigido", horaBruta(d.tick_utc_s)],
   ["Velas M1 / M5", lista(d.velas1).length + " / " + lista(d.velas5).length],
 ])}</div></section></div>
 <section class="panel pad">${h7("Conferência dos relógios", selo7(falhas ? falhas + " fora da tolerância" : "Dentro da tolerância", falhas ? "amber" : "green"))}
 <p class="soft">${esc(textoRelogio7(r.relogio))} Somente ticks confirmados no próprio símbolo com idade de até 15 segundos podem entrar na análise. O relógio do PC e o do terminal permanecem inalterados.</p>
 ${tabela7(
   ["Ativo", "Hora bruta", "UTC ajustado", "Desvio bruto", "M1", "M5", "Mudança", "Validação", "Motivo"],
   ls.map((x) => [
     esc(x.simbolo),
     horaBruta(x.tick_s),
     horaBruta(x.tick_utc_s),
     signed(x.desvio_s, " s", 1),
     n7(lista(x.velas1).length),
     n7(lista(x.velas5).length),
     x.mudanca ? "Sim" : "Não",
     selo7(x.apto ? "Confirmado" : "Bloqueado", x.apto ? "green" : "amber"),
     esc(x.motivo || "—"),
   ]),
 )}${medicaoRelogio8(r.relogio)}</section>`;
}
principal.addEventListener("click", async (ev) => {
  const botao = ev.target.closest("button");
  if (!botao || pagina !== "demo7") return;
  if (botao.id === "zerar7") {
    sessaoDemo7 = null;
    consultaDemo7++;
    ocupadoDemo7 = false;
    simboloDemo7 = "";
    desenharDemo7();
    return;
  }
  if (botao.dataset.simboloDemo) {
    simboloDemo7 = botao.dataset.simboloDemo;
    desenharDemo7();
    principal.querySelector('[data-simbolo-demo][aria-pressed="true"]')?.focus({ preventScroll: true });
    return;
  }
  if (botao.dataset.janelaDemo) {
    periodoDemo7 = Number(botao.dataset.janelaDemo);
    desenharDemo7();
    principal.querySelector('[data-janela-demo][aria-pressed="true"]')?.focus({ preventScroll: true });
    return;
  }
  if (botao.id !== "lerDemo7" || ocupadoDemo7 || !online) return;
  const atual = ++consultaDemo7;
  ocupadoDemo7 = true;
  avisoWallet7();
  sessaoDemo7 = null;
  desenharDemo7();
  try {
    const resposta = await fetch("/demo-mt5", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Mesa": token },
      body: "{}",
      signal: AbortSignal.timeout(45000),
    });
    const valor =
      resposta.status === 409
        ? { ok: false, mensagem: "Aguarde a outra consulta terminar." }
        : await resposta.json();
    if (atual === consultaDemo7) sessaoDemo7 = valor;
  } catch {
    if (atual === consultaDemo7)
      sessaoDemo7 = {
        ok: false,
        mensagem: "O serviço local não respondeu. Confira o terminal para Windows e atualize a página.",
      };
  } finally {
    if (atual === consultaDemo7) {
      ocupadoDemo7 = false;
      atualizarWallet7();
      desenharDemo7();
    }
  }
});
