// Visão geral, mandatos e estratégias. A aba Banco e XP fica em banco_xp.js.
let foco7 = "";
const privado7 = () => professor.modo7?.xp && !professor.modo7?.ia_xp;
const abre7 = (aba, t) =>
  `<button class="textbtn" data-abrir-aba="${aba}">${esc(t)} ${ico("frente")}</button>`;
const h7 = (t, a = "") => `<div class="h7"><h2>${esc(t)}</h2>${a}</div>`;
const cap7 = (s) => `<span class="cap7">${esc(s)}</span>`;
const selo7 = (t, c = "soft") => `<span class="selo7" style="--tom:var(--${c})">${esc(t)}</span>`;
const cor7 = (x) =>
  x === "alta" ? "green" : x === "baixa" ? "red" : x === "neutra" || x === "lateral" ? "b5" : "soft";
const n7 = (n) => fmt(n, 0);
const barreira7 = (n, total, c = "green") =>
  `<div class="trilho7"><i style="width:${total ? maxmin5((n * 100) / total) : 0}%;background:var(--${c})"></i></div>`;
const ico7 = (id) => `<span class="ico7">${iconeAgente(id)}</span>`;
const irAtivo7 = (s, t, classe = "") => `<button class="${classe}" data-ativo7="${esc(s)}">${t}</button>`;
function barra7(r) {
  const db = professor.banco7,
    xp = r.mt57,
    demo = isDemo(r);
  const fonte = xp?.habilitado
    ? xp.conectado
      ? "XP · Terminal conectado"
      : "XP · Indisponível"
    : "Fontes públicas";
  const banco = demo
    ? "Amostra isolada"
    : !db
      ? "Sem inventário"
      : db.estado === "ok"
        ? `SQLite · ${n7(db.rodadas)} registros de rodada`
        : "Confira o banco";
  return `<div class="estado7"><div><span>${ico("tempo")} ${stamp(r.inicio, onlyTime)} BRT</span><span>${ico("mundo")} ${demo ? "Cenário fictício" : fonte}</span><span>${ico("dados")} ${banco}</span></div><div>${abre7("b3","Bolsa brasileira")}${go6("banco7", "Banco e conexão")}</div></div>`;
}
function anel7(n, total) {
  const pct = total ? (n / total) * 100 : 0;
  return `<div class="anel7">
 <svg viewBox="0 0 142 142" aria-hidden="true"><circle cx="71" cy="71" r="69" stroke="var(--soft)" stroke-width="2" stroke-dasharray="1 4.78" opacity=".42"/><circle cx="71" cy="71" r="58" stroke="var(--line)" stroke-width="12"/>
 <circle class="arco7" cx="71" cy="71" r="58" pathLength="100" stroke="var(--green)" stroke-width="12" stroke-linecap="${pct ? "round" : "butt"}" stroke-dasharray="${pct} 100" transform="rotate(-90 71 71)"/></svg>
 <div><b>${unit(pct, "%", 1)}</b><span>elegíveis</span></div></div>`;
}
function caminho7(r, a) {
  const total = ativos(r).filter((x) => !x.somente_referencia).length,
    n = disponiveis(r).length,
    f = a.selecionados.length;
  const os = lista(r.fila6?.itens),
    prontas = os.filter((x) => x.estado === fases6[3]).length;
  const vetos = new Map();
  for (const b of a.autores)
    for (const [, d] of b.dados) {
      const s = d.motivo_primario;
      if (s) vetos.set(s, (vetos.get(s) || 0) + 1);
    }
  const top = [...vetos].sort((a, b) => b[1] - a[1])[0];
  const tese =
    r.modo === "coleta"
      ? "Os finalistas desta coleta podem seguir para análise com preços públicos atualizados."
      : a.t
        ? `${n7(a.t)} de 6 autores apresentaram tese. Aprovação exige cinco votos favoráveis e revalidação.`
        : !f
          ? "A triagem encerrou a rodada antes dos analistas. Confira a idade dos preços e os bloqueios no Radar."
          : `${a.n} de 6 analistas responderam. ${top ? "Motivo mais frequente nas leituras: " + ({ espaco: "espaço insuficiente para o alvo", catalisador: "falta de fato novo", preco: "preço sem confirmação", conflito: "sinais conflitantes" }[top[0]] || top[0]) + " (" + top[1] + " de " + a.leituras + ")." : "Sem uma tese, a votação fica fechada."}`;
  return `<section class="panel pad funil7">${h7("Da cotação à tese", go6("fila6", "Ver fila"))}
 <div class="cont7">${anel7(n, total)}<div class="etapas7">${[
   ["Instrumentos", total],
   ["Elegíveis", n],
   ["Finalistas", f],
   ["Prontos na triagem", prontas],
 ]
   .map(
     ([label, v], i) => `<div><span><span class="ponto7 p7${i}"></span>${label}</span><b>${n7(v)}</b></div>`,
   )
   .join("")}</div></div>
 <div class="exp7">${ico("lupa")}<span>${esc(tese)}</span></div>
 ${r.modo === "coleta" && coletaRegistrada8(r) ? convocar5() : ""}
 ${vinculoColeta8(r)}
 ${cobertura8(r)}</section>`;
}
function vinculoColeta8(r) {
  if (!r.origem_coleta) return "";
  const i = rodadas.findIndex(c => c.id === r.origem_coleta && c.modo === "coleta");
  const info = r.continuacao8 || {};
  const pendentes = Object.entries(info.indisponiveis || {});
  const detalhe = pendentes.length ? `<details><summary>Finalistas fora desta análise</summary>
     ${pendentes.map(([simbolo, motivo]) => `<p><b>${esc(simbolo)}</b> · ${esc(motivo)}</p>`).join("")}</details>` : "";
  const vinculo = i < 0 ? "" : `<button class="textbtn" type="button" data-sim5="${i}">${ico("historico")} Coleta de origem · ${stamp(rodadas[i].fim)} BRT</button>`;
  return `<div class="aux">${vinculo}
   <p class="soft">${lista(info.revalidados).length} de ${lista(info.simbolos).length} finalistas públicos passaram pela revalidação.</p>${detalhe}</div>`;
}
function matriz7(r, a) {
  const q = r.inteligencia7,
    ss = a.selecionados.map((x) => x.simbolo);
  return `<section class="panel pad mat7">${h7("Leituras dos analistas", abre7("mesa", "Ver votação"))}
 <div class="leg7"><span>Direção inicial por ativo</span>${[
   ["↑ Alta", "green"],
   ["↓ Baixa", "red"],
   ["• Lateral", "b5"],
   ["? Incerta", "soft"],
   ["– Sem leitura", "soft"],
 ]
   .map((x) => selo7(...x))
   .join("")}</div>
 ${
   ss.length
     ? `<div class="rol7"><table class="t7 leit7"><thead><tr><th>Autor</th>${ss.map((s) => `<th>${irAtivo7(s, esc(s.replace(".SA", "").replace("-USD", "")), "link7")}</th>`).join("")}<th>Decisão</th></tr></thead><tbody>
 ${a.autores
   .map(
     (x) =>
       `<tr><th>${iconeAgente(x.id)} ${esc(nome(x.id, 1))}</th>${ss
         .map((s) => {
           const d = r.diagnosticos?.[x.id]?.[s],
             l = d?.leitura || "",
             c = cor7(l);
           const desc =
             nome(x.id, 1) +
             " · " +
             s +
             " · " +
             (l || "Sem leitura") +
             (d?.reavaliar ? " · " + d.reavaliar : "");
           return `<td><button class="cel7" data-ativo7="${esc(s)}" style="--tom:var(--${c})" title="${esc(desc)}" aria-label="${esc(desc)}">${c === "green" ? "↑" : c === "red" ? "↓" : c === "b5" ? "•" : l ? "?" : "–"}</button></td>`;
         })
         .join("")}<td>${esc(x.status)}</td></tr>`,
   )
   .join("")}</tbody></table></div>`
     : '<p class="soft">Nenhum finalista neste retrato.</p>'
 }
 <div class="res7"><span>${num(q?.concordancia_pct) ? `Concordância de <b>${unit(q.concordancia_pct, "%", 1)}</b> em ${q.direcionais} pares direcionais` : "Sem pares direcionais suficientes"}</span><span>${a.v} votos emitidos</span></div></section>`;
}
function mandatos7(info, a) {
  return `<section class="panel pad mand7">${h7("Os dez agentes", abre7("equipe", "Memória individual"))}
 <p class="soft">Indicadores da rodada por função. Uma fração mede a ocorrência descrita, sem atribuir nota ao agente.</p>
 <div class="dez7">${ids
   .map((id, i) => {
     const m = lista(info.mandatos).find((x) => x.id === id);
     return `<div><div class="ag7">${ico7(id)}<div><b>${esc(nome(id, 1))}</b><small>${i < 6 ? esc(a.autores[i].status) : "Especialista"}</small></div><strong>${m?.total ? `${m.valor}/${m.total}` : "—"}</strong></div>${barreira7(m?.valor, m?.total, i < 6 ? "green" : "b5")}<p>${esc(m?.medida || nome(id, 3))}</p></div>`;
   })
   .join("")}</div></section>`;
}
function central7(el, r) {
  const a = atividade5(r),
    q = r.inteligencia7 || {},
    wait = lista(q.observacoes).filter((x) => x.estado === "Aguardando").length;
  el.innerHTML = `<div class="v7">${barra7(r)}<div class="dupla7">${caminho7(r, a)}${matriz7(r, a)}</div>
 <div class="atalhos7">${[
   ["velas", "Padrões observados", n7(q.padroes), "Estratégias", "metodos7"],
   [
     "tempo",
     "Condições em espera",
     q.observacoes ? n7(wait) : "—",
     "Reavaliar na próxima rodada",
     "metodos7",
   ],
   ["lupa", "Casos recuperados", n7(q.memorias), "Mesma versão e agente", "prof6"],
   [
     "sinal",
     "Leituras posteriores",
     r.pulso7 ? n7(r.pulso7.length) : "—",
     "Até 15 s no encerramento",
     "metodos7",
   ],
 ]
   .map(
     ([ic, n, v, t, tab]) =>
       `<button data-tab5="${tab}" class="panel"><span>${ico(ic)}${esc(n)}${ico("frente")}</span><b>${v}</b><small>${esc(t)}</small></button>`,
   )
   .join("")}</div>
 ${lista(q.alertas).length ? `<div class="exp7">${ico("alerta")}<div>${q.alertas.map((t) => `<p>${esc(t)}</p>`).join("")}</div></div>` : ""}
 ${mandatos7(q, a)}${motivosRodada6(r)}</div>`;
}

function tabela7(titulos, linhas) {
  return `<div class="rol7"><table class="t7"><thead><tr>${titulos.map((t) => `<th>${esc(t)}</th>`).join("")}</tr></thead><tbody>${linhas.map((l) => `<tr>${l.map((t) => `<td>${t}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function condicoes7(r, info) {
  const obs = lista(info.observacoes);
  const pulsos = lista(r.pulso7);
  return `<section class="panel pad">${h7("Condições de reavaliação", selo7(obs.length + " registros", "b5"))}
 <p class="soft">Situação ao final desta rodada. A verificação depende de outra rodada manual dentro do prazo, na mesma versão.</p>
 ${
   obs.length
     ? tabela7(
         ["Ativo", "Autor", "Condição", "Até · BRT", "Estado", "Avaliação"],
         obs.map((x) => [
           esc(x.simbolo),
           esc(nome(x.autor, 1)),
           esc(x.indicador + " " + x.sentido) + " " + preco(x.nivel),
           stamp(x.validade, onlyTime),
           selo7(
             x.estado,
             x.estado === "Aguardando" ? "amber" : x.estado === "Gatilho observado" ? "green" : "soft",
           ),
           esc(x.motivo),
         ]),
       )
     : '<p class="vazio7">Nenhum gatilho com prazo registrado.</p>'
 }</section>
 ${
   pulsos.length
     ? `<section class="panel pad">${h7("Depois das análises", selo7("Amostra de encerramento"))}<p class="soft">Última observação disponível no fluxo até 15 segundos antes do corte. A variação usa o preço inicial da rodada e preserva os pareceres originais.</p>
 ${tabela7(
   ["Ativo", "Origem", "BRT", "Preço", "Variação"],
   pulsos.map((x) => [
     esc(x.simbolo),
     esc(x.fonte),
     stamp(x.instante, onlyTime),
     preco(x.preco),
     selo7(unit(x.variacao_pct, "%", 3), x.variacao_pct >= 0 ? "green" : "red"),
   ]),
 )}</section>`
     : ""
 }`;
}
function metodos7(el, r) {
  const info = r.inteligencia7 || {},
    ls = Object.keys(info.ativos || {}),
    s = ls.includes(foco7) ? foco7 : ls[0],
    q = info.ativos?.[s],
    d = r.mercado?.[s] || {};
  const agente = votantes.map((id) => [id, r.diagnosticos?.[id]?.[s]]).filter((x) => x[1]);
  el.innerHTML = `<div class="v7">${
    q
      ? `<section class="panel pad op7">
 ${h7("Estratégias por finalista", go6("criterios6", "Comparar critérios"))}
 <div class="tick7">${ls.map((x) => irAtivo7(x, `${esc(x)} <b>${info.ativos[x].estrategias.filter((z) => z.estado === "Padrão observado").length}</b>`, s === x ? "ativo7" : "")).join("")}</div>
 <div class="par7"><div>${cap7(classes[d.classe] || "Ativo")}<h2>${esc(s)} · ${preco(d.preco)} ${esc(d.moeda)}</h2><p class="soft">${esc(d.fonte)} · ${stamp(d.instante, onlyTime)} BRT · ${esc(q.regime)}</p>${graf6(d)}
 ${stats([
   ["Custo estimado", unit(q.custo_bps, " pb", 1)],
   ["Teto na compra", unit(q.tetos_bps?.compra, " pb", 1)],
   ["Teto na venda", unit(q.tetos_bps?.venda, " pb", 1)],
 ])}
 ${pe6("Os tetos usam a primeira barreira e o pior desvio permitido. Padrões técnicos são pistas de pesquisa.")}
 ${lista(q.alertas)
   .map((x) => `<p class="exp7">${esc(x)}</p>`)
   .join("")}</div>
 <div><div class="h7"><h3>Testes de mercado</h3><small>Clique para ver o critério</small></div>
 ${q.estrategias
   .map(
     (
       x,
     ) => `<details class="check7"${x.estado === "Padrão observado" ? " open" : ""}><summary><b>${esc(x.nome)}</b>${selo7(x.estado, x.estado === "Padrão observado" ? "green" : x.estado === "Sem confirmação" ? "amber" : "soft")}</summary>
 ${x.lado ? `<strong>${esc(x.lado)} · ${preco(x.nivel)}</strong>` : ""}<p>${esc(x.motivo)}</p><p><b>Hipótese alternativa</b> · ${esc(x.rival)}</p></details>`,
   )
   .join("")}</div></div></section>
 ${agente.length ? `<section class="panel pad">${h7("O que mudaria a leitura", abre7("mesa", "Pareceres"))}<div class="test7">${agente.map(([id, y]) => `<article><div>${iconeAgente(id)}<b>${esc(nome(id, 1))}</b>${selo7(y.leitura, cor7(y.leitura))}</div><p>${esc(y.reavaliar || y.motivo || "Sem condição adicional.")}</p>${y.invalida ? `<p><b>Invalidação</b> · ${esc(y.invalida)}</p>` : ""}</article>`).join("")}</div></section>` : ""}`
      : `<section class="panel pad">${h7("Estratégias por finalista", go6("fila6", "Ver fila"))}<p>${r.inteligencia7 ? "Sem finalistas neste retrato." : "Registro anterior à V7. Os sete testes só são produzidos em novas rodadas."}</p></section>`
  }
 ${condicoes7(r, info)}</div>`;
}
