// Perfis dos agentes e memória individual da simulação.
function equipe(){
 const fases=atividade5(rodada).autores;
 const linha=(id,i)=>`<button class="membro" data-id="${id}"><span class="avatar">${iconeAgente(id)}</span>
 <span><b>${nome(id)}</b><small>${i<6&&rodada?.modo==='simulacao'?esc(fases[i].status)+' · '+fases[i].dados.length+' leituras':i<6?'Votante':'Auxiliar'}</small></span>${ico('frente')}</button>`;
 principal.innerHTML=resumoEquipe5(rodada)+`<div class="layout gridTeam"><section class="panel pad">
 <div class="row"><h2>Equipe de análise</h2>${pill('10 agentes')}</div>
 <p class="soft">Seis votantes e quatro especialistas auxiliares.</p>
 <div class="roster">${ids.map(linha).join('')}</div></section>
 <section class="panel pad" id="perfil"></section></div>`;
 for(const b of document.querySelectorAll('[data-id]'))b.onclick=()=>{agente=b.dataset.id;perfil();atualizarSeNecessario('perfil')};
 perfil();
}
function perfil(){
 for(const b of document.querySelectorAll('[data-id]'))b.setAttribute('aria-pressed',String(b.dataset.id===agente));
 const votante=votantes.includes(agente),memo=professor.memorias?.[agente]||{};
 const proposicao=propostas(rodada).find(p=>p.autor===agente);
 const recebido=propostas(rodada).flatMap(p=>votos(p)).filter(v=>v.agente===agente&&['aprovar','vetar'].includes(v.decisao));
 const desempenho=num(memo.votos)?stats([['Propostas',fmt(memo.propostas)],['Votos',fmt(memo.votos)],['Vetos',fmt(memo.vetos)],['Taxa de veto',memo.votos>0?unit(memo.vetos/memo.votos*100,'%',1):'—']]):'';
 const licoes=[['Curto prazo',memo.curto],['Longo prazo',memo.longo],['Erros observados',memo.erros]];
 $('perfil').innerHTML=`<div class="eyebrow">${votante?'Análise e votação':'Especialista sem voto'}</div>
 <h2>${nome(agente)}</h2><p class="soft">${nome(agente,3)}</p>${licao5(agente)}
 ${votante&&proposicao?`<div class="aux"><h3>Participação nesta rodada</h3>
 <p>${proposicao.simbolo?'Proposta de '+tituloTese(proposicao):'Sem proposta'} · ${Object.keys(rodada.diagnosticos?.[agente]||{}).length} leituras · ${recebido.length} votos emitidos · ${recebido.filter(v=>v.decisao==='vetar').length} vetos</p>
 <button class="textbtn" id="teseAutor">Conferir parecer ${ico('frente')}</button></div>`:''}
 ${votante?`<div class="aux"><h3>Memória individual</h3><p class="soft">Histórico consolidado de simulações. A frequência de veto não mede a qualidade de um parecer.</p>${desempenho}</div>${desempenhoIndividual(memo.desempenho)}
 ${Object.keys(rodada?.diagnosticos?.[agente]||{}).length?`<details><summary>Leituras independentes da rodada</summary>${Object.entries(rodada.diagnosticos[agente]).map(([s,d])=>`<div class="aux"><strong>${esc(s)}</strong>${diagnostico({diagnostico:d})}</div>`).join('')}</details>`:''}
 ${licoes.map(([nome,items])=>`<div class="aux"><h3>${nome}</h3>${bullets(items)||'<p class="soft">Ainda sem observações.</p>'}</div>`).join('')}
 ${memo.recomendacao?`<p class="notice">${esc(memo.recomendacao)}</p>`:''}`:
 `<div class="aux"><h3>${agente==='professor'?'Recomendações acumuladas':'Trabalho por hipótese'}</h3>
 ${agente==='professor'?(bullets(professor.recomendacoes)||'<p>Sem recomendações acumuladas.</p>'):`<p>Os pareceres de cada especialista acompanham a proposta na seção Votação.</p>`}
 <button id="apoio" class="textbtn">${agente==='professor'?'Abrir laboratório':'Consultar votação'} ${ico('frente')}</button></div>`}`;
 if($('teseAutor'))$('teseAutor').onclick=()=>{indice=propostas(rodada).indexOf(proposicao);avaliador='';mudar('mesa');const a=principal.querySelector('[data-autor5="'+agente+'"]');if(a){a.open=true;a.scrollIntoView({block:'center'})}};
 if($('apoio'))$('apoio').onclick=()=>mudar(agente==='professor'?'lab':'mesa');
}
