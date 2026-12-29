// Resultados históricos da mesa. A carteira do MT5 demo tem uma página separada.
function irTese(i,j){
 abrir(i);
 indice=j;avaliador='';mudar('mesa');
}
function resultados(){
 const base=isDemo(rodada)?rodadas.filter(isDemo):simulacoes;
 const linhas=base.slice().reverse().flatMap(r=>lista(r.estudos).map(e=>({e,r})));
 if(!linhas.length){
  principal.innerHTML=box('Carteira fantasma vazia','As propostas aprovadas e rejeitadas serão acompanhadas após uma simulação. Volte a coletar depois do prazo das teses para atualizar os desfechos.','fantasma');
  return;
 }
 const grupos=['5/5','4/5','3/5','0–2/5'];
 if(!lista(professor.grupos).length){
  principal.innerHTML='';
 }else{
  principal.innerHTML=`<section class="panel pad"><div class="row"><h2>Resultado por placar</h2>${pill('Cobertura '+unit(professor.cobertura_pct,'%',1))}</div>
    <p class="soft">${demonstracao?'Apenas exemplos fictícios.':'Todas as simulações.'} Um placar de 5/5 ainda pode ter sido bloqueado por risco ou evidências.</p>
    <div class="grupos">${professor.grupos.map(g=>`<div><div class="row"><b>${esc(g.grupo)}</b><strong class="nums ${cor(g.expectativa_r)}">${signed(g.expectativa_r,' R')}</strong></div>
      <progress max="${Number(g.total)||1}" value="${Number(g.conclusivos)||0}" aria-label="Estudos conclusivos"></progress>
      <small>${fmt(g.conclusivos)} de ${fmt(g.total)} com desfecho · ${unit(g.acerto_pct,'%')} de acerto</small></div>`).join('')}</div>
    <p class="soft annotation">R médio por entrada com desfecho após custos. Uma unidade R representa o risco planejado. As velas não comprovam a execução.</p></section>`;
 }
 const opcoes=[['todos','Todos os grupos'],...grupos.map(g=>[g,'Placar '+g]),['aprovadas','Aprovadas'],['rejeitadas','Rejeitadas'],['conclusivas','Com desfecho'],['pendentes','Pendentes']];
 principal.insertAdjacentHTML('beforeend',`<section class="panel pad"><div class="row"><h2>Carteira fantasma</h2><select id="grupo" aria-label="Filtrar estudos">${opcoes.map(([v,s])=>`<option value="${v}" ${v===carteira?'selected':''}>${s}</option>`).join('')}</select></div>
  <p class="soft">Estudos de até 40 rodadas recentes. Selecione o ativo para rever a proposta. Os estudos não alteram a decisão.</p>
  <div id="resultados" class="list"></div></section>`);
 const refresh=()=>{
  const visiveis=linhas.filter(({e})=>carteira==='todos'||carteira===e.grupo||
   (carteira==='aprovadas'&&e.principal)||(carteira==='rejeitadas'&&!e.principal)||
   (carteira==='conclusivas'&&num(e.r))||(carteira==='pendentes'&&e.estado==='pendente'));
  $('resultados').innerHTML=visiveis.map(({e,r})=>{
   const pos=propostas(r).findIndex(p=>p.id===e.id);
   return `<article class="study">
    <div>${pos<0?esc(e.simbolo):`<button class="textbtn" data-ver="${rodadas.indexOf(r)}" data-pos="${pos}">${esc(e.simbolo)} ${ico('frente')}</button>`}<small>${stamp(r.fim)}</small></div>
    <div>${pill(e.placar,e.principal?'good':'neutral')}<small>${esc(e.categoria)}</small></div>
    <div><b>${esc(e.resultado)}</b><small>${nome(e.autor,1)} · ${esc(e.padrao)} · ${esc(e.regime)}</small>${e.cancelamento?`<small>${esc(e.cancelamento)}</small>`:''}</div>
    <div><strong class="nums ${cor(e.r)}">${signed(e.r,' R')}</strong><small>${num(e.minutos)?unit(e.minutos,' min'):'Sem duração'}</small></div>
   </article>`;
  }).join('')||'<p class="pad soft">Nenhuma hipótese neste grupo.</p>';
  for(const b of document.querySelectorAll('[data-ver]'))b.onclick=()=>irTese(+b.dataset.ver,+b.dataset.pos);
 };
 $('grupo').onchange=e=>{carteira=e.target.value;refresh()};
 refresh();
}
