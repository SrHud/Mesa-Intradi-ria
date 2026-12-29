// Tema e componentes compartilhados de diagnóstico, contexto e desempenho.
const reproduzivel=r=>lista(r?.progresso_eventos).length>0;

function iniciarTema(){
 const html=document.documentElement;
 function definir(noturno){
  html.dataset.tema=noturno?'noite':'dia';
  $('tema').innerHTML=ico(noturno?'sol':'lua');
  $('tema').title=noturno?'Ativar tema claro':'Ativar tema escuro';
  $('tema').setAttribute('aria-label',$('tema').title);
 }
 let tema='noite';
 try{tema=localStorage.getItem('tema-mesa-v3')||tema}catch{}
 definir(tema!=='dia');
 $('tema').onclick=()=>{
  definir(html.dataset.tema==='dia');
  try{localStorage.setItem('tema-mesa-v3',html.dataset.tema)}catch{}
 };
}
// Trama decorativa, sem eixos ou dados de preços.
function topografia(){
 const linhas=Array.from({length:29},(_,i)=>`<path d="M-5 ${46+i*2.2} C150 ${190+i*1.3} 206 ${-128+i*4.1} 376 ${7+i*3.7} S586 ${94-i*.45} 755 ${90-i*1.6}"/>`).join('');
 $('relevo').innerHTML=`<svg viewBox="0 0 750 140" preserveAspectRatio="none" fill="none" stroke="currentColor" stroke-width=".85">${linhas}</svg>`;
}
function regimes(contexto){
 const locais=lista(contexto?.locais);
 if(!locais.length)return contexto?.regime?`<div class="context bar"><strong class="bar">${ico('mundo')}${esc(contexto.regime)}</strong><span>${esc(contexto.detalhe)}</span></div>`:'';
 const itens=[{mercado:'Global',regime:contexto.regime,detalhe:contexto.detalhe},...locais];
 return `<section aria-label="Contexto de mercado" class="faixaContexto">
   <div class="regimes">${itens.map((m,i)=>{
    const status=m.regime||'Indeterminado';
    const cor=/alta|apetite/i.test(status)?'pos':/baixa|aversão/i.test(status)?'neg':/indeterm|fechad|desconhec/i.test(status)?'soft':'aviso';
    return `<button data-cenario="${i}" aria-expanded="false" aria-controls="mercado${i}"><span>${esc(m.mercado)}${ico('frente')}</span><b class="${cor}">${esc(status)}</b></button>`;
   }).join('')}</div>
   ${itens.map((m,i)=>`<div class="detalheRegime" id="mercado${i}" hidden><b>${esc(m.mercado)} · ${esc(m.regime)}</b> ${esc(m.detalhe)}
    ${i?`<small>${esc(m.sessao)} · ${fmt(m.n)} leituras · ${m.hora?stamp(m.hora)+' BRT':'Horário indisponível'}</small>`:''}</div>`).join('')}
  </section>`;
}
function ligarContexto(){
 const botoes=document.querySelectorAll('[data-cenario]');
 for(const b of botoes)b.onclick=()=>{
  const ativa=b.getAttribute('aria-expanded')!=='true';
  for(const c of botoes){
   const sim=b===c&&ativa;c.setAttribute('aria-expanded',String(sim));
   $('mercado'+c.dataset.cenario).hidden=!sim;
  }
 };
}
function primeiroUso(){
 const linkExemplo=online?'/exemplo#animar':'Exemplo.html#animar';
 const fluxo=[
  ['dados','Coletar sem IA','Veja a triagem, o cenário por mercado e a agenda. Esta etapa não usa IA.',online?'data-configurar="coleta"':'data-abrir-aba="historico"'],
  ['equipe','Conhecer a equipe','Examine o papel dos dez agentes e o que cada um avalia antes de votar.','data-abrir-aba="equipe"'],
  ['treino','Explorar o treinamento','Compare estratégias com séries já coletadas e meça os resultados após custos.','data-abrir-aba="treino"']
 ];
 if(!online)fluxo[0]=['folder','Abrir histórico','Consulte as coletas e simulações deste arquivo local.','data-abrir-aba="historico"'];
 return `<div class="layout general inicio">
   <section class="panel pad abertura">
    <div class="escaneamento" aria-hidden="true">
      <div class="gradeScan"></div>
      <div class="feixe"></div>
      ${[[23,57],[33,32],[53,24],[64,77],[75,42],[59,60],[38,55],[40,77],[70,27],[77,66]].map(([x,y],i)=>`<i style="left:${x}%;top:${y}%;animation-delay:-${i*.57}s"></i>`).join('')}
      <span>${ico('sinal')}</span>
    </div>
    <div><div class="eyebrow">Simulação de mercado</div><h2>Do radar à decisão</h2>
     <p class="soft">Acompanhe a coleta, as objeções e os cinco votos exigidos por hipótese. Conheça o fluxo numa demonstração com dados fictícios.</p>
     <a class="btn primary" target="_blank" rel="noopener" href="${linkExemplo}">${ico('play')}Abrir demonstração</a>
    </div>
   </section>
   <section class="panel pad primeiros"><h2>Primeiros passos</h2>
    ${fluxo.map(([icone,t,d,acao])=>`<button class="passo" ${acao}><span class="avatar">${ico(icone)}</span><span><b>${t}</b><small>${d}</small></span>${ico('frente')}</button>`).join('')}
   </section>
  </div>`;
}
function alcance(q){
 const v=q.viabilidade,l=q.leitura;
 if(!v&&!l)return '';
 const sinais=l?`<h3>${esc(l.familia)}</h3><p class="soft">${esc(l.resumo)}</p>
 ${stats([['Triagem',unit(l.pontos,'/100',1)],['Spread',unit(l.spread_bps,' pb',3)]])}${num(l.posicao_inicial)?`<small>Posição na triagem · ${fmt(l.posicao_inicial)}ª → ${num(l.posicao_final)?fmt(l.posicao_final)+'ª':'sem classificação final'}</small>`:''}<small>Fluxo · ${esc(l.fluxo)}</small><small>Preço · ${esc(l.qualidade)}</small>`:'';
 const historico=v?`<div class="row"><h3>Espaço para o movimento</h3>${pill(unit(v.horizonte_min,' min'))}</div>
 <div class="bar histFreq"><strong>${unit(v.frequencia_pct,'%',1)}</strong>
 <span>${fmt(v.qualquer)} de ${fmt(v.n)} janelas superaram o piso de ${unit(v.piso_pct,'%',3)} em alguma direção.</span></div>
 ${num(v.frequencia_pct)?`<progress value="${v.frequencia_pct}" max="100" aria-label="Janelas acima do piso"></progress>`:''}
 ${stats([['Alta',fmt(v.alta)],['Baixa',fmt(v.baixa)],['Ambas',fmt(v.ambos)],['Mesma sessão',unit(v.frequencia_sessao_pct,'%',1)]])}
 <p class="annotation soft">${esc(v.resumo)} Frequência histórica de oscilação. Não estima a chance de ganho.</p>`:'';
 return `<div class="alcance">${sinais}${historico}</div>`;
}
function diagnostico(v){
 const d=v?.diagnostico;
 if(!d?.leitura&&!v?.categoria&&!v?.mudanca)return '';
 return `<div class="diagnostico">
   ${d?.leitura?`<b>Leitura inicial · ${esc(d.leitura)}</b>
    <p>${esc(d.fundamento)}</p>
    ${d.invalida?`<small>Invalidação · ${esc(d.invalida)}</small>`:''}${diagnostico6(d)}`:''}
   ${v.mudanca?`<p><b>${v.mudou?'Leitura alterada':'Reavaliação'}</b> · ${esc(v.mudanca)}</p>`:''}
   ${v.categoria?`<small>Classificação · ${esc(v.categoria==='merito'?'Mérito':v.categoria)}</small>`:''}
  </div>`;
}
function independencia(r){
 const d=r?.independencia;
 if(!d||!d.pares)return '';
 return `<div class="independencia"><h3>Independência dos pareceres</h3>${stats([
   ['Pares',fmt(d.pares)],['Coincidências',fmt(d.coincidentes)],['Repetições',fmt(d.repeticoes)],['Mudanças',fmt(d.mudancas)]
 ])}<small>O alinhamento de leituras não comprova que as fontes são independentes.</small></div>`;
}
function regraExecutavel(p){
 const r=p.regra;
 if(!r)return '';
 return `<small>Regra · ${esc(String(r.modo).replaceAll('_',' '))}${r.periodo?' · '+esc(r.periodo.replace('m',' min')):''}${num(r.volume_min)&&r.volume_min>0?' · Volume mínimo '+fmt(r.volume_min):''}${r.prazo_min?' · Validade '+fmt(r.prazo_min)+' min':''}</small>`;
}
function verificacoes(au){
 const v=lista(au.verificacoes);
 if(!v.length)return '';
 return `<details><summary>Checagem individual · ${v.length} itens</summary>${v.map(x=>`<div class="ref">${x.ok?pill('Confirmado','good','ok'):pill('Pendente','bad','nao')} <b>${esc(x.item)}</b><p>${esc(x.motivo)}</p><small>Prova · ${esc(x.prova||'Ausente')}</small></div>`).join('')}</details>`;
}
function amostrasQuant(q){
 if(!num(q.taxa_stop_pct)&&!q.contextual)return '';
 const [lo,hi]=lista(q.ic_alvo_pct),c=q.contextual;
 return `<div class="distribuicao"><h3>Desfechos históricos</h3>
 ${distribuicao(q.taxa_alvo_pct,q.taxa_stop_pct,q.taxa_prazo_pct)}
 ${num(lo)&&num(hi)?`<p class="soft annotation">Intervalo da frequência de alvo · ${unit(lo,'%')} a ${unit(hi,'%')}</p>`:''}
 ${stats([['Cobertura',unit(q.cobertura_pct,'%')],['Amostra contextual',fmt(c?.n)],['Alvo no contexto',unit(c?.taxa_alvo_pct,'%')],['Média no contexto',signed(c?.expectativa_r,' R')]])}
 <small>${esc(q.confianca)} Resultados passados não garantem o próximo movimento.</small></div>`;
}
function desempenhoIndividual(d){
 if(!d)return '';
 const a=stats([['Desfechos',fmt(d.n)],['Acerto',unit(d.acerto_pct,'%')],['Média',signed(d.expectativa_r,' R'),cor(d.expectativa_r)],['Mudanças',fmt(d.mudancas)],['Vetos decisivos',fmt(d.vetos_decisivos)],['Perdas evitadas¹',fmt(d.perdas_evitadas)],['Erros em comum',fmt(d.erros_comuns)]]);
 return `<div class="aux"><h3>Desempenho simulado</h3>${a}
 <p class="annotation soft">¹ Comparação hipotética com o resultado após o veto. Não mede economia real.</p>
 ${d.melhor||d.pior?`<p>Melhor contexto · ${esc(d.melhor||'—')}</p><p>Pior contexto · ${esc(d.pior||'—')}</p>`:'<small>Amostra limitada para comparar contextos.</small>'}</div>`;
}
function paresAgentes(){
 const pares=lista(professor.pares).filter(x=>x.n>0);
 if(!pares.length)return '';
 return sec('Acordos entre agentes',`<div class="list">${pares.map(d=>`<div class="row ref"><b>${lista(d.agentes).map(a=>nome(a,1)).join(' × ')}</b>
 <span>${fmt(d.acordos)} de ${fmt(d.n)} · ${fmt(d.erros_comuns)} erros comuns</span></div>`).join('')}</div>`,'Pareceres comparáveis em hipóteses com resultado observado.');
}
