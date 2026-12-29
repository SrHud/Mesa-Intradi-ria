// Fila da triagem, critérios, observações pendentes e diagnósticos.

const fases6=['Em formação','Aguardando confirmação','Aguardando entrada','Pronta para votação','Invalidada'];
const etiquetas6=['Formação','Confirmação','Entrada','Pronta para votação','Invalidada'];
const icones6=['radar','tempo','velas','marcar','shield'];
const botoes6=[['fila6','Fila','radar'],['criterios6','Critérios','lab'],['prof6','Professor','equipe'],['planos','Triagem','lista'],['mapa','Mercados','mundo'],['sinais','Catalisadores','sinal'],['evolucao','Memória','treino']];
let escopo6='todos';
let etapa6=-1,foco6='',busca6='',mercado6='',pivo6=5,cenario6=0,versao6='';
function limpar6(){escopo6='todos';etapa6=-1;foco6='';busca6='';mercado6='';versao6='';cenario6=0;pivo6=5}
const pe6=x=>`<p class="rodape6">${x}</p>`;
const novo6=r=>!!(r&&r.fila6);
const eh6=r=>String(r?.versao||'').startsWith('6.');
const tag6=x=>`<span class="tag6 t6${fases6.indexOf(x.estado)}">${esc(x.estado)}</span>`;
const go6=(id,label)=>`<button class="textbtn" data-tab5="${id}">${esc(label)} ${ico('frente')}</button>`;
function acesso6(r,secao){
 if(!novo6(r))return '';
 const n=lista(r.fila6.itens).length,e=lista(r.esperas6).filter(x=>x.estado!==fases6[4]).length;
 const t=secao==='lab'||secao==='treino';
 return `<section class="bar6"><div>${ico(t?'lab':'radar')}<b>${t?'Laboratório de critérios':`${n} ativos acompanhados`}</b><span>${t?'3 metas · 4 janelas · 2 períodos de pivôs':e?`${e} estudos condicionais de autores`:fmt(r.fila6.indicativos,0)+' finalistas com preço indicativo'}</span></div><div>${t?'':go6('central7','Ver central')}${go6('criterios6','Comparar critérios')}${go6('prof6','Ver Professor')}</div></section>`;
}
function topo6(r,qs){
 const menu=seg5([['central7','Central','central'],botoes6[0],['metodos7','Estratégias','velas'],['banco7','Banco e XP','dados'],...botoes6.slice(1)],tab5,'data-tab5');
 return `<div class="sub5 nova6 nav7">${menu}<span class="stamp5">${ico('tempo')} ${stamp(r.inicio,onlyTime)} BRT</span></div>`;
}
function listaFila6(r){
 const itens=lista(r.fila6.itens);
 const chave=x=>[3,2,1,0,4].indexOf(fases6.indexOf(x.estado));
 return [...itens].sort((a,b)=>chave(a)-chave(b)||Number(b.finalista)-Number(a.finalista)||Number(b.executavel)-Number(a.executavel)||(r.mercado?.[a.simbolo]?.leitura?.posicao_final||999)-(r.mercado?.[b.simbolo]?.leitura?.posicao_final||999)||a.simbolo.localeCompare(b.simbolo));
}
function fila6(el,r){
 const itens=listaFila6(r),cl=[...new Set(itens.map(x=>r.mercado?.[x.simbolo]?.classe).filter(Boolean))];
 el.innerHTML=`<div class="estados6">${fases6.map((f,i)=>{
  const n=itens.filter(x=>x.estado===f).length,p=itens.length?100*n/itens.length:0;
  return `<button data-etapa6="${i}" class="etapa6 t6${i}" ${visto(etapa6,i)} title="${f}"><span>${ico(icones6[i])}${etiquetas6[i]}</span><div><b>${n}</b><small>${unit(p,'%',1)}</small></div><i style="--valor:${p}%"></i></button>`;
 }).join('')}</div>
 <div class="carteira6"><section class="panel lista6"><div class="linha6"><div><h2>Fila de oportunidades</h2><p id="total6" class="soft"></p></div><button id="todas6" class="textbtn">Limpar filtros</button></div>
 <div class="filtros6"><label>${ico('lupa')}<input type="search" id="buscar6" aria-label="Filtrar oportunidades por ativo" placeholder="Buscar ativo" value="${esc(busca6)}"></label><select id="mercado6" aria-label="Filtrar mercado"><option value="">Todos os mercados</option>${cl.map(k=>`<option value="${esc(k)}" ${k===mercado6?'selected':''}>${esc(classes[k]||k)}</option>`).join('')}</select></div>
 <div class="escopo6">${seg5([['todos','Todos'],['final','Finalistas · '+lista(r.fila6.finalistas).length],['duplas','Bid e ask · '+itens.filter(x=>x.executavel).length],['indicativo','Indicativos · '+itens.filter(x=>!x.executavel).length]],escopo6,'data-escopo6')}</div>
 <div id="lista6"></div><div class="rodape6">Os estados são registrados na hora da rodada. Só uma nova rodada manual reavalia os gatilhos.</div></section><section id="detalhe6" class="panel"></section></div>
 ${esperas6(r)}
 <div class="atalhos6">${faixa5(r,ativos(r).filter(d=>d.selecionado))}</div>`;
 const desenhar=()=>{
  const xs=itens.filter(x=>(escopo6==='todos'||(escopo6==='duplas'?x.executavel:escopo6==='final'?x.finalista:!x.executavel))&&(etapa6<0||x.estado===fases6[etapa6])&&(!mercado6||r.mercado?.[x.simbolo]?.classe===mercado6)&&x.simbolo.toLowerCase().includes(busca6.trim().toLowerCase()));
  if(!xs.some(x=>x.simbolo===foco6))foco6=xs[0]?.simbolo||'';
  $('total6').textContent=`${xs.length} de ${itens.length} ativos · ${fmt(r.fila6.indicativos,0)} finalistas indicativos`;
  $('lista6').innerHTML=xs.length?`<div class="l6 cap6"><span>Instrumento</span><span>Últimas velas</span><span>Preço · 15 min</span><span>Situação</span></div><div class="corpo6">${xs.map(x=>{
   const d=r.mercado?.[x.simbolo]||{};
   return `<button class="l6" data-foco6="${esc(x.simbolo)}" ${visto(foco6,x.simbolo)}><span><b>${esc(x.simbolo)}</b><small>${esc(classes[d.classe]||'Em estudo')}${x.finalista?' · Finalista':''}</small></span>
   <span class="linhaMini6">${curva(d)}</span><span class="num6"><b>${preco(d.preco)}</b><small class="${cor(d.variacao_15m_pct)}">${signed(d.variacao_15m_pct)}</small></span><span>${tag6(x)}</span></button>`;
  }).join('')}</div>`:`<div class="vazio6">${ico('lupa')}<h3>${itens.length?'Nenhum ativo neste filtro':'Sem ativos para acompanhar'}</h3><p class="soft">${itens.length?'Escolha outro estado ou limpe os filtros.':'Consulte as exclusões no Histórico.'}</p></div>`;
  for(const b of el.querySelectorAll('[data-escopo6]'))b.setAttribute('aria-pressed',String(b.dataset.escopo6===escopo6));
  detalhe6(xs.find(x=>x.simbolo===foco6),r);
  for(const b of el.querySelectorAll('[data-etapa6]'))b.setAttribute('aria-pressed',String(+b.dataset.etapa6===etapa6))
 };
 for(const b of el.querySelectorAll('[data-escopo6]'))b.onclick=()=>{escopo6=b.dataset.escopo6;desenhar()};
 $('buscar6').oninput=e=>{busca6=e.target.value;desenhar()};
 $('mercado6').onchange=e=>{mercado6=e.target.value;desenhar()};
 $('todas6').onclick=()=>{escopo6='todos';etapa6=-1;mercado6='';busca6='';$('mercado6').value='';$('buscar6').value='';desenhar()};
 for(const b of el.querySelectorAll('[data-etapa6]'))b.onclick=()=>{etapa6=etapa6===Number(b.dataset.etapa6)?-1:Number(b.dataset.etapa6);desenhar()};
 $('lista6').onclick=e=>{
  const b=e.target.closest('[data-foco6]');if(!b)return;
  foco6=b.dataset.foco6;
  for(const n of $('lista6').querySelectorAll('[data-foco6]'))n.setAttribute('aria-pressed',String(n===b));
  detalhe6(itens.find(x=>x.simbolo===foco6),r);
  if(innerWidth<970)$('detalhe6').scrollIntoView({block:'start'});
 };
 desenhar();
}
function graf6(d){
 const bars=lista(d.serie_5m).filter(b=>Array.isArray(b)&&b.length>=4&&b.slice(0,4).every(num)).slice(-21);
 if(bars.length<2)return '<p class="soft">Faltam velas consecutivas para o gráfico.</p>';
 const hi=Math.max(...bars.map(b=>b[1])),lo=Math.min(...bars.map(b=>b[2])),f=x=>Math.round(10+(hi-x)*112/(hi-lo||1)),w=392/bars.length,last=bars.at(-1)[3];
 return `<svg viewBox="0 0 480 142" class="chart6" role="img" aria-label="${bars.length} velas de 5 minutos fechadas. Mínima ${preco(lo)} e máxima ${preco(hi)}.">
 ${[0,1,2,3,4].map(i=>`<path d="M1 ${i*28+10} H398" stroke="var(--border)" opacity=".65"/>`).join('')}
 ${bars.map(([o,h,l,c],i)=>{const x=3+w*(i+.5);return `<g class="c6" style="--i:${i};color:var(--${c>=o?'green':'red'})"><title>${esc('Vela '+(i+1)+' · abertura '+preco(o)+' · máxima '+preco(h)+' · mínima '+preco(l)+' · fechamento '+preco(c))}</title><path stroke="currentColor" d="M${x} ${f(h)}V${f(l)}"/><rect x="${x-w*.28}" y="${Math.min(f(o),f(c))}" width="${w*.56}" rx="1.2" height="${Math.max(1.5,Math.abs(f(o)-f(c)))}" fill="currentColor"/></g>`}).join('')}
 <path d="M0 ${f(last)} H400" stroke="var(--b5)" stroke-dasharray="3 4"/><text x="474" y="13" text-anchor="end">${preco(hi)}</text><text x="474" y="125" text-anchor="end">${preco(lo)}</text>
 ${f(last)>25&&f(last)<106?`<text x="474" y="${f(last)+4}" style="fill:var(--b5)" text-anchor="end">${preco(last)}</text>`:''}</svg>`;
}
function detalhe6(x,r){
 const el=$('detalhe6');
 if(!x){el.innerHTML=`<div class="vazio6">${ico('radar')}<h3>Como funciona a fila</h3><p>O sistema verifica a estrutura e os preços disponíveis. A prontidão técnica ainda exige uma tese, as provas e os cinco votos externos.</p>${go6('criterios6','Ver critérios')}</div>`;return}
 const d=r.mercado?.[x.simbolo]||{},c=x.custo||{};
 el.innerHTML=`<div class="pad enter5"><div class="linha6"><div><div class="eyebrow">${esc(x.fonte||d.fonte)} · ${esc(x.moeda||d.moeda)}</div><h2>${esc(x.simbolo)}</h2></div>${tag6(x)}</div>
 <div class="cot6"><b>${preco(d.preco)}</b><span class="${cor(d.variacao_15m_pct)}">${signed(d.variacao_15m_pct)} em 15 min</span><small>${stamp(d.instante,onlyTime)} BRT</small></div>
 ${graf6(d)}
 <div class="linha6"><small>Velas fechadas · 5 min</small>${d.simbolo?`<button class="textbtn" data-grafico4="${esc(x.simbolo)}">Abrir gráfico ${ico('frente')}</button>`:''}</div>
 <div class="dec6 t6${fases6.indexOf(x.estado)}"><b>${x.anterior&&x.anterior!==x.estado?esc(x.anterior)+' → '+esc(x.estado):'Critério observado'}</b><p>${esc(x.motivo)}</p>
 ${x.gatilho?`<p>${esc(x.gatilho)}</p>`:''}</div>
 ${num(x.entrada)?stats([['Entrada',preco(x.entrada)],['Invalidação',preco(x.stop)],['Alvo',preco(x.alvo)],['Retorno / risco',unit(x.rr,'×')],['Distância do stop',unit(x.stop_atr,' ATR')],['Até',stamp(x.validade,onlyTime)]]):''}
 <div class="nivel6"><span>Período</span><span>Suporte</span><span>Resistência</span><span>Velas</span>${lista(x.niveis).map(n=>`<b>${esc(n.periodo)}</b><b>${preco(n.suporte)}</b><b>${preco(n.resistencia)}</b><b>${fmt(n.barras,0)}</b>`).join('')}</div>
 <details><summary>Custos · ${unit(c.total_bps,' pb')} &nbsp; / &nbsp; ${esc(c.origem)}</summary>
 ${stats([['Piso',unit(c.piso_bps,' pb')],['Spread',unit(c.spread_bps,' pb')],['Taxa de entrada',unit(c.entrada_bps,' pb')],['Taxa de saída',unit(c.saida_bps,' pb')],['Deslizamento',unit(c.deslizamento_bps,' pb')],['Cotação',x.executavel?'Dupla':'Indicativa']])}
 <p class="rodape6">Oferta · ${esc(x.oferta6?.fonte||(x.executavel?d.fonte:'Sem oferta'))} ${x.oferta6?stamp(x.oferta6.instante):''}</p>
 ${pe6('Valores de simulação. O piso prevalece se for maior que as taxas somadas ao spread e ao deslizamento. Taxas sem configuração não representam gratuidade.')}</details>
 ${lista(x.agenda6).length?`<details><summary>Agenda · ${x.agenda6.length} impedimentos</summary>${bullets(x.agenda6)}</details>`:''}
 ${leiturasFila6(x,r)}
 ${pe6('A prontidão técnica exige uma nova análise e cinco votos externos antes de qualquer aprovação.')}</div>`;
}
function esperas6(r){
 const planos=lista(r.esperas6),fim=lista(r.fila6?.encerradas);
 if(!planos.length&&!fim.length)return '';
 return `<section class="panel box5 mt6">${titulo5('Acompanhamento','Planos dos autores e estudos encerrados. A confirmação não cria uma operação automaticamente.')}
 ${[...planos,...fim].map(p=>`<details><summary>${esc(p.simbolo)} · ${p.autor?esc(nome(p.autor,1)):'Fila técnica'} · ${esc(p.estado)} · ${stamp(p.validade)}</summary><p>${esc(p.gatilho)}</p><p>${esc(p.motivo)}</p><p>${esc(p.tese)}</p></details>`).join('')}</section>`;
}

function diagnostico6(d){
 if(!d?.motivo_primario)return '';
 const leg=professor.professor6?.legenda||{};
 return `<div class="diag6"><strong>${esc(leg[d.motivo_primario]||d.motivo_primario)} · confiança ${esc(d.confianca)}</strong>
 <p>${esc(d.base_confianca)}</p>${lista(d.secundarios).length?`<small>Também pesa · ${d.secundarios.map(k=>esc(leg[k]||k)).join(' · ')}</small>`:''}
 <dl>${[['Observado',d.observado],['Limite',d.limite],['Reavaliar',d.reavaliar]].map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></div>`;
}
function contagem6(lista){
 const max=Math.max(1,...lista.map(a=>a[1]));
 return lista.map(([k,n])=>`<div class="cont6"><div><span>${esc(k)}</span><b>${fmt(n,0)}</b></div><div><i style="--valor:${n*100/max}%"></i></div></div>`).join('')||pe6('Sem ocorrências registradas.');
}
const tx6=(v,u='R')=>Array.isArray(v)?v.map(x=>unit(x,u)).join(' a '):'Amostra insuficiente';
const alvo6=x=>unit(x,'R',Number.isInteger(x)?0:1);
function criterios6(el,r){
 const lab=r.laboratorio6||{},treino=professor.treinamento||{},h=treino.laboratorio6;
 const causas=Object.entries(lab.motivos||{}).sort((a,b)=>b[1]-a[1]);
 el.innerHTML=`<div class="grade6"><section class="panel pad"><div class="eyebrow">Foto da rodada · ${stamp(r.inicio)}</div>
 ${titulo5('Efeito de cada meta',`${fmt(lab.elegiveis,0)} elegíveis entre ${fmt(lab.total,0)} instrumentos. Candidatos estruturais antes dos pareceres.`)}
 <div class="rr6">${lista(lab.criterios).map(c=>`<article ${c.rr===2?'class="oficial6"':''}><span>${alvo6(c.rr)} · ${c.rr===2?'Atual':'Estudo'}</span>
 <b>${fmt(c.candidatos,0)}</b><small>${c.rr===2?'Base de comparação':`+${lista(c.novos).length} fora da base`}</small>
 ${lista(c.simbolos).length?`<details><summary>Ativos</summary>${esc(c.simbolos.join(' · '))}</details>`:''}</article>`).join('')}</div>
 ${pe6(esc(lab.metodo))}</section><section class="panel pad">${titulo5('Por que ficaram de fora','Bloqueios estruturais no cenário de 2R.')}
 ${contagem6(causas.slice(0,4))}${causas.length>4?`<details><summary>Mais ${causas.length-4} motivos</summary>${contagem6(causas.slice(4))}</details>`:''}</section></div>
 <section class="panel pad mt6 teste6"><div class="linha6">${titulo5('Retorno líquido por janela','Cada célula mostra a média em unidades de risco e o número de entradas simuladas.')}
 ${h?seg5([[5,'Pivôs de 5 min'],[15,'15 min']],pivo6,'data-pivo6'):''}</div>
 ${h?`<div class="origem6">${ico('treino')}<span>Treino de ${stamp(treino.corte)} BRT · ${esc(treino.versao)} ${treino.origem===r.id?'· Mesma rodada':'· Outra rodada'}</span></div>
 ${stats([['Ativos',fmt(h.ativos,0)],['Dias',fmt(h.dias,0)],['Janelas completas',fmt(h.completas,0)+' / '+fmt(h.janelas,0)],['Cobertura',unit(h.cobertura_pct,'%',1)]])}
 <p class="rodape6 resumoLab6">${lista(h.cenarios).concat(lista(h.cenarios15)).filter(x=>x.suficiente).length} de ${lista(h.cenarios).length+lista(h.cenarios15).length} cenários com amostra mínima. Cada cenário exige 30 resultados, cinco dias e 70% de cobertura entre os seus candidatos.</p>
 <div class="mat6"><div id="cel6"></div><div id="cen6" aria-live="polite"></div></div>
 ${bullets(h.avisos)}<details><summary>Método e limites</summary><p>${esc(h.metodo)}</p></details>`:
 `<p class="soft">Execute o treino local para comparar as 24 combinações usando as séries arquivadas.</p>`}
 <div class="linha6">${pe6('Somente pesquisa. O treino não altera os limites nem aprova propostas.')}<button class="textbtn" data-abrir-aba="treino">Abrir treino ${ico('frente')}</button></div></section>`;
 if(!h)return;
 const desenhar=()=>{
  const todos=lista(pivo6===5?h.cenarios:h.cenarios15);
  const ordem=arr=>[...new Set(arr)].sort((a,b)=>a-b);
  const prazos=ordem(todos.map(x=>x.prazo_min)),metas=ordem(todos.map(x=>x.rr));
  const atual=todos[cenario6]||todos[0];if(!atual){$('cel6').innerHTML=pe6('Sem dados no período.');$('cen6').innerHTML='';return}
  $('cel6').innerHTML=`<div class="mapa6"><span>Meta</span>${prazos.map(x=>`<span>${x} min</span>`).join('')}${metas.map(m=>`<span>${alvo6(m)}</span>${prazos.map(p=>{
   const i=todos.findIndex(x=>x.prazo_min===p&&x.rr===m),c=todos[i];
   return c?`<button data-cen6="${i}" ${visto(c,atual)} class="${cor(c.media_r)}" aria-label="Meta ${m}R em ${p} minutos, ${fmt(c.entradas,0)} entradas"><b>${signed(c.media_r,'R')}</b><small>${fmt(c.entradas,0)} entr.</small></button>`:'<span>—</span>'}).join('')}`).join('')}</div>
   ${pe6('Selecione uma célula para ver as perdas, o estresse e a cobertura. O traço indica ausência de medição.')}`;
  const a=atual;
  $('cen6').innerHTML=`<div class="linha6"><h3>${alvo6(a.rr)} em ${a.prazo_min} min</h3>${pill(a.suficiente?'Amostra mínima atendida':'Amostra limitada',a.suficiente?'neutral':'warn')}</div>
  ${stats([['Média',signed(a.media_r,'R')],['Estresse',signed(a.estresse_r,'R')],['Cobertura',unit(a.cobertura_pct,'%',1)],['Alvos',fmt(a.alvos,0)],['Stops',fmt(a.stops,0)],['Stops precoces',fmt(a.stops_precoces,0)]])}
  ${pe6(fmt(a.entradas,0)+' entradas em '+fmt(a.candidatos,0)+' candidatos · '+fmt(a.dias,0)+' dias · Intervalo de 95% de '+tx6(a.ic95_r))}
  <details><summary>Perdas de cobertura e bloqueios</summary>${contagem6(Object.entries(a.falhas||{}))}${contagem6(Object.entries(a.bloqueios||{}))}</details>`;
  for(const b of el.querySelectorAll('[data-pivo6]'))b.setAttribute('aria-pressed',String(+b.dataset.pivo6===pivo6));
 };
 el.onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.pivo6){pivo6=+b.dataset.pivo6;desenhar()}if(b.dataset.cen6!=null){cenario6=+b.dataset.cen6;desenhar();el.querySelector('[data-cen6][aria-pressed=true]')?.focus({preventScroll:true})}};
 desenhar();
}
function prof6(el,r){
 const info=professor.professor6||{},vs=lista(info.versoes);
 const v=vs.find(v=>v.versao===(versao6||r.versao))||vs[0];
 if(!v){el.innerHTML=`<section class="panel pad">${titulo5('Professor','Ainda não há simulações para medir. Uma coleta isolada não gera previsões.')}</section>`;return}
 const recus=v.recusados||{};
 const causas=a=>contagem6(lista(a.motivos).map(x=>[info.legenda?.[x.nome]||x.nome,x.n]));
 el.innerHTML=`<section class="panel pad professor6"><div class="linha6">${titulo5('Memória por versão',`${v.simulacoes} ${v.simulacoes===1?'simulação':'simulações'} · ${v.dias} ${v.dias===1?'dia':'dias'} com desfechos · ${v.versao===r.versao?'Versão desta rodada':'Outra versão do motor'}`)}
 <select id="versao6" aria-label="Versão do Professor">${vs.map(a=>`<option value="${esc(a.versao)}" ${a===v?'selected':''}>${esc(a.versao)}</option>`).join('')}</select></div>
 ${stats([['Leituras',fmt(v.leituras,0)],['Direcionais',fmt(v.direcionais,0)],['Medidas',fmt(v.avaliadas,0)],['Acerto direcional',unit(v.acerto_pct,'%',1)],['Pendentes',fmt(v.pendentes,0)],['Lacunas',fmt(v.lacunas,0)]])}
 ${pe6('Intervalo de acerto · '+tx6(v.intervalo_pct,'%'))}${bullets(v.alertas)}</section>
 <div class="grade6 mt6"><section class="panel pad">${titulo5('Confiança declarada e resultado','Abra cada analista para comparar as faixas de confiança e os motivos.')}
 ${lista(v.agentes).map(a=>`<details class="ag6"><summary>${iconeAgente(a.id)} <b>${esc(a.nome)}</b><span>${fmt(a.leituras,0)} leituras · ${fmt(a.avaliadas,0)} medidas</span></summary>
 ${lista(a.faixas).filter(f=>f.leituras).map(f=>`<p>${esc(f.nome)} · ${fmt(f.acertos,0)}/${fmt(f.avaliadas,0)} · ${unit(f.acerto_pct,'%')} · ${tx6(f.intervalo_pct,'%')}</p>`).join('')}${causas(a)}
 <button class="textbtn" data-perfil5="${esc(a.id)}">Abrir perfil ${ico('frente')}</button></details>`).join('')}</section>
 <section class="panel pad">${titulo5('Motivos principais','Um motivo estruturado por leitura.')}${causas(v)}
 <h3>Planos recusados</h3>${stats([['Medidos',fmt(recus.medidos,0)],['Positivos',fmt(recus.positivos,0)],['Média hipotética',signed(recus.media_r,'R')]])}
 ${pe6('A direção correta pode coexistir com uma perda após os custos. Resultados de planos recusados são hipotéticos.')}</section></div>
 <section class="panel pad mt6">${titulo5('Mercado, sessão e regime')}${lista(v.grupos).map(g=>`<p>${esc(classes[g.classe]||g.classe)} · ${esc(g.sessao)} · ${esc(g.regime)} · ${g.n} medidas · ${unit(g.acerto_pct,'%',1)}</p>`).join('')||pe6('Aguardando novas séries após os diagnósticos.')}
 <details><summary>Como o Professor mede</summary><p>${esc(info.metodo)}</p></details></section>`;
 $('versao6').onchange=e=>{versao6=e.target.value;prof6(el,r)};
}

function leiturasFila6(x,r){
 const pares=Object.entries(r.diagnosticos||{}).map(([a,v])=>[a,v[x.simbolo]]).filter(([,d])=>d?.leitura);
 if(!pares.length)return '';
 return `<details><summary>${pares.length} leituras · o que precisa mudar</summary>
 ${pares.map(([a,d])=>`<div class="rev6"><b>${esc(nome(a,1))} · ${esc(d.leitura)}</b><p>${esc(d.reavaliar||d.invalida)}</p></div>`).join('')}</details>`;
}
function motivosRodada6(r){
 if(!novo6(r))return '';
 const grupos=new Map();
 for(const [autor,b] of Object.entries(r.diagnosticos||{}))for(const [simbolo,d] of Object.entries(b)){
  const k=d.motivo_primario;if(!k)continue;
  if(!grupos.has(k))grupos.set(k,[]);
  grupos.get(k).push({autor,simbolo,d})
 }
 if(!grupos.size)return '';
 const listaG=[...grupos].sort((a,b)=>b[1].length-a[1].length);
 const lab=r.laboratorio6||{},duplas=lista(r.fila6.itens).filter(x=>x.executavel).length;
 const legend=professor.professor6?.legenda||{};
 return `<section class="panel pad razoes6"><div class="linha6">${titulo5('O que impediu as propostas','Motivo principal de cada leitura. Abra um grupo para ver as condições de reavaliação.')}
 ${go6('criterios6','Conferir as três metas')}</div>
 <div class="grade6"><div>${listaG.slice(0,4).map(([k,itens])=>`<details><summary>${contagem6rel(legend[k]||k,itens.length,listaG[0][1].length)}</summary>
 ${itens.map(({autor,simbolo,d})=>`<div class="rev6"><b>${esc(simbolo)} · ${esc(nome(autor,1))}</b><p>${esc(d.reavaliar||d.invalida)}</p></div>`).join('')}</details>`).join('')}
 ${listaG.length>4?`<details><summary>Outros ${listaG.length-4} motivos</summary>${contagem6(listaG.slice(4).map(([k,i])=>[legend[k]||k,i.length]))}</details>`:''}</div>
 <div class="causa6"><div class="eyebrow">Antes da votação</div>
 <h3>${duplas} de ${fmt(lab.elegiveis,0)} elegíveis com as duas ofertas</h3>
 <p>Para testar a entrada e a saída, a mesa precisa dos preços de compra e venda. Cotações indicativas servem apenas para pesquisa.</p>
 ${stats(lista(lab.criterios).map(c=>[alvo6(c.rr)+' · candidatos',fmt(c.candidatos,0)]))}
 ${pe6('Triagem estrutural na hora da coleta. A contagem não inclui os votos.')}
 </div></div></section>`;
}
function contagem6rel(k,n,max){
 return `<span class="rel6"><span>${ico('frente')}${esc(k)}<b>${n}</b></span><i style="width:${100*n/max}%"></i></span>`;
}
