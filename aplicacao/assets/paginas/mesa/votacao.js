// Votos, objeções e detalhes da tese selecionada. Os perfis ficam em equipe.js.
const estados={aprovar:['ok','Aprovação','good'],vetar:['nao','Veto','bad'],ausente:['ausente','Ausente','warn'],sem_proposta:['branco','Sem proposta','neutral']};
const tituloTese=p=>p.simbolo?`${esc(p.simbolo)} · ${p.lado==='compra'?'Compra':p.lado==='venda'?'Venda':'Sem direção'}`:'Sem proposta';
const estado=v=>Object.hasOwn(estados,v?.decisao)?estados[v.decisao]:estados.ausente;
const pendencia=p=>p?.objecao?`<p class="notice"><b>Objeção em aberto</b> · ${esc(p.objecao)}</p>`:'';
function quadro(p){
 const moeda=rodada?.mercado?.[p.simbolo]?.moeda;
 return stats([['Entrada',preco(p.entrada)],['Invalidação',preco(p.stop)],['Alvo',preco(p.alvo)],['Relação líquida',unit(p.rr,'×')],['Exposição',unit(p.exposicao_pct,'%',4)],['Custo total',custo(p)],['Perda estimada',unit(p.perda_pct,'%',4)],['Estresse',unit(p.estresse_pct,'%',4)]])+
 `<p class="soft annotation">${moeda?esc(moeda)+' · ':''}Entrada ${p.tipo_entrada==='imediata'?'imediata':p.tipo_entrada==='condicional'?'condicional':'sem tipo indicado'} · Prazo da hipótese até ${stamp(p.validade)}</p>`;
}
function precoDecisao(p){
 const ref=p.referencia;
 if(!ref)return '';
 return `<div class="decisaoPreco"><b>Preço na decisão · ${preco(ref.preco)} ${esc(ref.moeda)}</b>
   <p>Fonte em ${stamp(ref.instante)} · Idade de ${idade(ref.idade_s)}</p>
   <p>Decisão em ${stamp(ref.decisao_em)}. Preço válido até ${stamp(ref.preco_expira_em)}.</p>
   ${link(ref.url,'Ver fonte')}</div>`;
}
function riscoTese(p){
 const r=p.risco;
 if(!r?.resumo)return '';
 const pares=Object.entries(r.correlacoes||{});
 return `<div class="aux"><h3>Risco da hipótese</h3><p>${esc(r.resumo)}</p>
   ${stats([['Teto da tese',unit(r.limite_pct,'%',4)],['Choque de custos',unit(r.choque_pct,'%',4)],['Distância ao alvo',unit(p.distancia_atr,' ATR')]])}
   ${lista(r.fatores).length?`<p>Fatores · ${esc(r.fatores.join(', '))}</p>`:''}
   ${lista(r.correlatos).length?`<p>Ativos relacionados · ${esc(r.correlatos.join(', '))}</p>`:''}
   ${r.cenarios?`<details><summary>Cenários de custo e estresse</summary><small>${esc(r.cenarios.fonte)}</small>${stats([['Spread',unit(r.cenarios.spread_bps,' pb')],['Com custo dobrado',unit(r.cenarios.rr_custo_duplo,'×')],['Perda com salto',unit(r.cenarios.perda_gap_pct,'%')],['Oscilação mínima',unit(r.cenarios.oscilacao_min_pct,'%')]])}</details>`:''}
   ${pares.length?`<details><summary>Correlações</summary>${pares.map(([s,d])=>`<div class="ref">${esc(s)} · ${signed(d.r,'',3)} · ${fmt(d.n)} observações</div>`).join('')}</details>`:''}
  </div>`;
}
function finalizadas(){
 const liberadas=aprovadas(rodada);
 if(!liberadas.length)return '';
 return `<section class="panel pad aprovadas"><h2>Relatório da simulação</h2><p class="soft">Decisões históricas com unanimidade e validação do risco.</p>
 ${liberadas.map(p=>`<details><summary>${tituloTese(p)} · ${nome(p.autor,1)} · ${placar(p)}/5</summary>
 <p>${esc(p.tese)}</p>${quadro(p)}
 ${precoDecisao(p)}${regraExecutavel(p)}${riscoTese(p)}
 ${fontes(p.fontes)}</details>`).join('')}</section>`;
}
function matriz(){
 const pp=propostas(rodada);
 if(!rodada){principal.innerHTML=primeiroUso();return}
 if(rodada.modo==='coleta'){
  principal.innerHTML=trilha5(rodada)+explicacao4(rodada);return;
 }
 if(!teses(rodada).length&&!isDemo(rodada)){
  principal.innerHTML=trilha5(rodada)+motivosRodada6(rodada)+quadroLeituras5(rodada)+pareceres5(rodada);return;
 }
 if(!pp.length){principal.innerHTML=box('Nenhuma proposta registrada','Consulte os avisos da rodada.','mesa');return}
 const cabeca=votantes.map(id=>`<th scope="col" title="${nome(id)}" aria-label="${nome(id)}"><span class="longo">${nome(id,1)}</span><span class="curto">${nome(id,2)}</span></th>`).join('');
 const linhas=pp.map((p,i)=>{
  const cells=votantes.map(id=>{
   if(p.autor===id)return '<td><span class="voto self" role="img" title="Voto próprio proibido" aria-label="Voto próprio proibido"></span></td>';
   const [icone,label,tema]=estado(votos(p).find(v=>v.agente===id));
   const texto=nome(id)+' · '+label+' na proposta de '+nome(p.autor,1);
   return `<td><button class="voto ${tema}" data-p="${i}" data-v="${id}" aria-label="${texto}" title="${texto}">${ico(icone)}</button></td>`;
  }).join('');
  return `<tr><th scope="row"><button data-p="${i}" class="autor" title="Abrir proposta de ${nome(p.autor,1)}"><b>${nome(p.autor,1)}</b><small>${esc(p.simbolo||'Sem tese')}</small></button></th>${cells}<td class="placar ${p.aprovada?'pos':''}">${p.simbolo?placar(p)+'<span>/5</span>':'—'}</td></tr>`;
 }).join('');
 principal.innerHTML=trilha5(rodada)+finalizadas()+`<div class="layout votos">
  <div class="stack">
   <section class="panel">
    <div class="head"><div class="row"><h2>Matriz de votos</h2>${pill('5 de 5','neutral','shield')}</div>
    <p class="soft">Cada linha representa um autor. Selecione uma célula para ler o voto.</p></div>
    <div class="gridwrap"><table class="matrix" aria-label="Autores nas linhas e avaliadores nas colunas">
     <thead><tr><th scope="col">Autor</th>${cabeca}<th scope="col">Sim</th></tr></thead><tbody>${linhas}</tbody></table>
    </div>
    <div class="key bar">${Object.values(estados).map(([i,t,c])=>`<span><i class="${c}">${ico(i)}</i>${t}</span>`).join('')}<span><i class="self"></i>Próprio</span></div>
   ${independencia(rodada)}</section>
   ${sec('Pareceres auxiliares',`<div id="revisoes"></div>`,'A equipe auxiliar investiga as hipóteses sem participar da votação.')}
  </div>
  <section class="panel pad" id="detalhe" aria-live="polite"></section>
 </div>${isDemo(rodada)?'':quadroLeituras5(rodada)+pareceres5(rodada)}`;
 for(const b of document.querySelectorAll('[data-p]'))b.onclick=()=>{
  indice=+b.dataset.p;avaliador=b.dataset.v||'';detalheTese();atualizarSeNecessario('detalhe');
 };
 detalheTese();
}
function avaliacaoExtra(p){
 if(!p.simbolo)return '<p class="annotation">Sem hipótese para investigar.</p>';
 const q=p.quantitativo_final||p.quantitativo||{},mc=q.monte_carlo,au=p.auditoria||{},co=p.contestacao||{};
 const item=(nome,corpo,status='')=>`<article class="aux"><div class="row"><h3>${nome}</h3>${status}</div>${corpo}</article>`;
 const cnt=amostrasQuant(q)+`<p>${esc(q.resumo||'Sem avaliação quantitativa registrada.')}</p>`+
 (num(q.n)?stats([['Amostra',q.n],['Acerto',unit(q.acerto_pct,'%')],['Ganho / perda',unit(q.payoff,'×')],['Expectativa',signed(q.expectativa_r,' R')],['Até o alvo',unit(q.tempo_alvo_min,' min')],['Toques no alvo',unit(q.taxa_alvo_pct,'%')],['Ganho médio',unit(q.ganho_medio_r,' R')],['Perda média',unit(q.perda_media_r,' R')],['MAE média¹',unit(q.mae_r,' R')],['MAE máxima¹',unit(q.mae_max_r,' R')],['Sem entrada',fmt(q.sem_entrada)],['Ambíguos',fmt(q.ambiguos)]])+
 '<p class="annotation soft">¹ MAE indica o maior movimento adverso observado em cada caso. R equivale ao risco planejado.</p>':'')+
 (mc?`<details><summary>Monte Carlo · ${fmt(mc.simulacoes)} simulações</summary><p class="soft">Distribuição simulada em ${fmt(mc.horizonte)} operações.</p>
 ${stats([['P5',unit(mc.p05_r,' R')],['Mediana',unit(mc.mediana_r,' R')],['P95',unit(mc.p95_r,' R')],['Queda P95',unit(mc.drawdown_p95_r,' R')]])}</details>`:'');
 const contestacao=co.pergunta?`<p><b>Objeção</b> · ${esc(co.pergunta)}</p>${co.alternativa?`<p><b>Alternativa</b> · ${esc(co.alternativa)}</p>`:''}${co.teste?`<p><b>Teste</b> · ${esc(co.teste)}</p>`:''}<p><b>Resposta</b> · ${esc(co.resposta||'Sem resposta.')}</p>`:'<p>Sem contestação registrada.</p>';
 return item('Quantitativo',cnt,num(q.n)?(q.suficiente?pill('Amostra suficiente','good'):pill('Amostra limitada','warn')):'')+
 item('Auditor de evidências',`<p>${esc(au.resumo||'Sem auditoria registrada.')}</p>${bullets(au.pendencias)}${verificacoes(au)}${fechamento5(p)}`,typeof au.ok==='boolean'?(au.ok?pill('Validada','good'):pill('Pendências','bad')):'')+
 item('Advogado do Diabo',contestacao+medicoes5(co)+fontes(co.fontes),typeof co.resolvida==='boolean'?(co.resolvida?pill('Resolvida','good'):pill('Em aberto','bad')):'')+
 item('Professor','<p>Acompanha o desfecho após novas coletas. Consulte a carteira fantasma para comparar placares e resultados.</p>');
}
function detalheTese(){
 const p=propostas(rodada)[indice];
 if(!p)return;
 for(const b of document.querySelectorAll('[data-p]')){
  const ativa=Number(b.dataset.p)===indice;
  b.setAttribute('aria-pressed',String(ativa&&(b.dataset.v||'')===avaliador));
  b.closest('tr').classList.toggle('marcada',ativa);
 }
 const voto=avaliador?votos(p).find(v=>v.agente===avaliador):undefined;
 const [i,t,c]=estado(voto);
 const resultado=!p.simbolo?pill('Sem tese'):p.aprovada?pill('Aprovada','good','ok'):pill('Rejeitada','bad','nao');
 $('detalhe').innerHTML=`<div class="eyebrow">${nome(p.autor)} · Proposta</div>
 <div class="row"><h2>${tituloTese(p)}</h2>${resultado}</div>
 ${avaliador?`<div class="aux"><div class="row"><h3>${nome(avaliador)}</h3>${pill(t,c,i)}</div><p>${esc(voto?.motivo||'Parecer indisponível.')}</p>${diagnostico(voto)}${pendencia(voto)}${fontes(voto?.fontes)}</div>`:''}
 <div class="aux"><h3>${p.simbolo?'Hipótese do autor':'Motivo da abstenção'}</h3><p>${esc(p.tese||'Sem justificativa registrada.')}</p>
 ${p.padrao?`<p><b>Padrão</b> · ${esc(p.padrao)}</p>`:''}${p.gatilho?`<p><b>Gatilho</b> · ${esc(p.gatilho)}</p>`:''}
 ${p.teste_contrario?`<p><b>O que invalidaria a tese</b> · ${esc(p.teste_contrario)}</p>`:''}
 ${regraExecutavel(p)}${pendencia(p)}${p.simbolo?quadro(p)+precoDecisao(p):''}${fontes(p.fontes)}</div>
 ${riscoTese(p)}
 ${lista(p.vetos).length?`<div class="aux"><h3>Bloqueios</h3>${bullets(p.vetos)}</div>`:''}`;
 $('revisoes').innerHTML=avaliacaoExtra(p);
}
