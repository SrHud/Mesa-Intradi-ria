// V4 · Leituras imutáveis por rodada. O navegador usa apenas o servidor local.
const cartao4=(i,k,n,t,btn='')=>`<${btn?'button':'div'} class="v4card" ${btn?`data-social="${esc(btn)}"`:''}><span>${ico(i)} ${esc(k)}</span><b>${esc(n)}</b><small>${esc(t)}</small></${btn?'button':'div'}>`;
const v4cor=t=>/indisponível|falha|incompatível|vencida|incomplet|recusad|expirad|HTTP [45]/i.test(t)?'err':/desativad|sem |fora |não configurad/i.test(t)?'off':'on';
const chances4=r=>Object.entries(r?.social?.ativos||{}).sort((a,b)=>Number(!!b[1].alerta)-Number(!!a[1].alerta)||(b[1].mencoes??-1)-(a[1].mencoes??-1)||a[0].localeCompare(b[0]));
function faixaV4(r){
 if(!r||isDemo(r))return '';
 const a=r.social||{},f=r.fluxo||{},n=f.mensagens||{},eventos=lista(r.eventos), erros=Object.values(r.status_fontes||{}).filter(v=>v4cor(v)==='err').length;
 const top=chances4(r).find(([_,d])=>d.alerta);
 return `<div class="v4strip">
 ${cartao4('sinal','Fluxo cripto',fmt((n.Coinbase||0)+(n.Kraken||0),0),'Atualizações na rodada','qualidade')}
 ${cartao4('social','Atenção social',num(a.cobertura?.alertas)&&a.cobertura.encontrados?fmt(a.cobertura.alertas,0)+(a.cobertura.alertas===1?' alerta':' alertas'):'Sem base',top?top[0]+' · investigar origem':fmt(a.cobertura?.encontrados,0)+' códigos no ranking','radar')}
 ${cartao4('noticia','Fontes e notícias',fmt(eventos.length,0)+' registros',eventos.filter(e=>e.pista).length+' pistas para conferir','noticias')}
 ${cartao4('shield','Qualidade',erros?erros+' avisos':'Ver cobertura',disponiveis(r).length+' ativos elegíveis','qualidade')}
 </div>`;
}
function detalheV4(q,r){
 const d=r?.social?.ativos?.[q.simbolo],c=q.comparacao;
 if(!d&&!c&&!q.via)return '';
 return `<details class="v4info"><summary>${ico('sinal')} Origem do preço e atenção social</summary>
 ${stats([['Preço via',q.via||'Consulta'],['Idade registrada',idade(q.idade_s)],['Última vela',stamp(q.fim_5m,onlyTime)],['Recebimento',stamp(q.recebido_em,onlyTime)],['Menções em 24 h',fmt(d?.mencoes)],['Bluesky',fmt(d?.bluesky)]])}
 ${c?`<p class="annotation">${esc(c.fonte)} · ${esc(c.estado)} · diferença ${signed(c.diferenca_pct)} · ${stamp(c.instante)}</p>`:''}
 <button class="textbtn" data-social="radar" data-nome="${esc(q.simbolo)}">Ver no radar social ${ico('frente')}</button></details>`;
}
function explicacao4(r){
 if(!r||isDemo(r))return '';
 const all=ativos(r),itens=propostas(r);
 const grupos=new Map();
 for(const a of all){
  const motivo=a.valido?'Elegível':(a.motivo||a.erro||'Sem dados');
  grupos.set(motivo,1+(grupos.get(motivo)||0));
 }
 const rows=Array.from(grupos).sort((a,b)=>b[1]-a[1]);
 const title=r.modo==='coleta'?'Coleta sem votação':teses(r).length?'Pareceres dos autores':'Por que ninguém propôs uma operação?';
 return `<div class="v4split v4exp"><section class="panel pad"><h2>Destino dos símbolos</h2><p class="soft">${all.length} no radar · um resultado por símbolo</p>
 ${rows.map(([k,v])=>`<div class="v4line"><div class="row"><span>${esc(k)}</span><b>${v} · ${fmt(v/all.length*100,1)}%</b></div><div class="v4bar"><i style="width:${v/all.length*100}%"></i></div></div>`).join('')}</section>
 <section class="panel pad"><h2>${title}</h2>${itens.length?itens.map(p=>`<details><summary>${esc(nome(p.autor,1))} · ${esc(p.simbolo||'Sem tese')}</summary><p>${esc(p.tese)}</p>${p.objecao?`<p class="annotation">${esc(p.objecao)}</p>`:''}</details>`).join(''):`<p class="soft">“Coletar sem IA” consulta dados e faz a triagem. Para obter os pareceres dos autores, use “Analisar esta coleta”.</p>${stats([['Elegíveis',disponiveis(r).length],['Ampliados',all.filter(a=>a.selecionado).length],['Eventos',lista(r.eventos).length]])}`}</section></div>`;
}
let sub4='radar', busca4='', grupo4='todos', escolhido4='', apifyBusy=false;
const menu4=[['radar','Menções'],['noticias','Notícias'],['qualidade','Qualidade'],['efeito','Resultados'],['apify','Apify']];
function compararMencoes(d){
 if(!num(d.mencoes))return '<p class="annotation">Sem total verificável de 24 horas para este código.</p>';
 const pico=Math.max(1,d.mencoes,d.anterior||0),fluxo=lista(d.x?.por_minuto);
 const linha=(k,n)=>`<div class="v4comp"><small>${k}</small><span class="v4bar"><i style="width:${(n||0)*100/pico}%"></i></span><b>${fmt(n,0)}</b></div>`;
 let x='';
 if(fluxo.length===10&&fluxo.every(num)){
 const teto=Math.max(1,...fluxo);
 x=`<div class="v4velocidade" role="img" aria-label="X, menções por minuto: ${esc(fluxo.join(', '))}">${fluxo.map(n=>`<i title="${fmt(n,0)}" style="height:${100*n/teto}%"></i>`).join('')}</div><small>X · 10 minutos até ${stamp(d.x.fim,onlyTime)}</small>`
 }
 return `<div class="v4compare">${linha('24 h atuais',d.mencoes)}${linha('Há 24 h',d.anterior)}${x}</div>`
}
function pulsoSocial(){
 const r=rodada,meta=r?.social,bl=meta?.bluesky||{};
 principal.innerHTML=`<div class="v4top row"><div><h2>Radar social</h2><p class="soft">${meta?`Consulta de ${stamp(meta.consultado_em)} BRT · atenção não indica direção`:'Leitura de mercado por rodada manual'}</p></div><div class="v4seg">${menu4.map(([id,t])=>`<button data-sub4="${id}" aria-pressed="${id===sub4}">${t}</button>`).join('')}</div></div><div id="v4body"></div>`;
 for(const b of principal.querySelectorAll('[data-sub4]'))b.onclick=()=>{sub4=b.dataset.sub4;pulsoSocial()};
 const corpo=$('v4body');
 if(sub4==='apify'){apifyUI4(corpo);return}
 if(sub4==='efeito'){resultados4(corpo);return}
 if(!r||isDemo(r)){corpo.innerHTML=box('Aguardando coleta','Escolha Coletar sem IA no painel local para consultar as fontes. A demonstração não usa dados públicos.','social');return}
 if(sub4==='qualidade'){qualidade4(corpo,r);return}
 if(sub4==='noticias'){noticias4(corpo,r);return}
 const sel=chances4(r);
 corpo.innerHTML=`<div class="v4strip">
 ${cartao4('social','ApeWisdom',fmt(meta?.cobertura?.encontrados)+' / '+sel.length,'Códigos encontrados · 24 h')}
 ${cartao4('sinal','Bluesky',fmt(bl.posts,0),bl.disponivel?'Posts em '+fmt(bl.segundos,1)+' s':'Fluxo indisponível')}
 ${cartao4('lupa','Investigar',meta?.cobertura?.encontrados||meta?.cobertura?.alertas?fmt(meta.cobertura.alertas):'—','Alertas de atenção')}
 ${cartao4('alerta','Repetição',sel.some(([,v])=>typeof v.risco_repeticao==='boolean')?fmt(sel.filter(([,v])=>v.risco_repeticao).length):'—','Alertas em amostras do Reddit')}
 </div><div class="v4cols"><article class="panel pad"><div class="row"><h2>Atividade por ativo</h2><div class="bar"><input id="v4search" class="v4search" type="search" placeholder="Buscar símbolo" aria-label="Buscar símbolo social" maxlength="20" value="${esc(busca4)}"><select id="v4filter" aria-label="Filtro de atenção">${[['todos','Todos'],['alerta','Investigar'],['encontrados','No ranking'],['abertos','Elegíveis'],['sem','Sem ranking']].map(([k,v])=>`<option value="${k}" ${k===grupo4?'selected':''}>${v}</option>`).join('')}</select></div></div>
 <div class="v4head"><span>Ativo</span><span>Menções · 24 h</span><span>Há 24 h</span><span>Variação</span><span>Bluesky</span></div><div class="v4scroll" id="sinais4"></div><p class="annotation" id="conta4"></p>
 </article><aside id="v4det" class="panel pad"></aside></div>
 <details class="panel pad v4gap"><summary>Critérios de leitura e cobertura</summary><p>O ranking agregado do ApeWisdom compara menções com o valor de 24 horas atrás. O X compara janelas de cinco minutos quando configurado. O alerta exige pelo menos cinco menções na base e o dobro no período atual. O fluxo do Bluesky cobre apenas os segundos indicados. Uma lacuna é exibida como traço. Fontes opcionais são verificadas na aba Qualidade.</p><p>O saldo de textos com posição explicitamente declarada é apenas uma pista. Abaixo de 20 mensagens, 75% distintas e dez posições classificadas, o saldo fica ausente. Um alerta pode acrescentar uma série à pesquisa. Não aprova teses e não aumenta a nota financeira. Repetição é um indício para revisão. A mesa exige comprovação primária de um fato.</p></details>`;
 const render=()=>{
 const q=busca4.trim().toUpperCase(),linhas=sel.filter(([s,v])=>s.includes(q)&&(grupo4==='todos'||grupo4==='alerta'&&v.alerta||grupo4==='encontrados'&&num(v.mencoes)||grupo4==='abertos'&&r.mercado[s]?.valido||grupo4==='sem'&&!num(v.mencoes)));
 const max=Math.max(1,...linhas.map(([,d])=>d.mencoes||0))
 $('sinais4').innerHTML=linhas.map(([s,d])=>`<button data-item4="${esc(s)}" class="v4r"><b>${d.alerta?'◆ ':''}${esc(s)}</b><span>${fmt(d.mencoes)}<span class="v4bar"><i style="width:${(d.mencoes||0)/max*100}%"></i></span></span><span>${fmt(d.anterior)}</span><span>${num(d.razao)&&d.anterior>=5?signed((d.razao-1)*100,'%',1):'—'}</span><span>${fmt(d.bluesky)}</span></button>`).join('')||'<p class="soft">Nenhuma correspondência neste filtro.</p>';
 $('conta4').textContent=linhas.length+' símbolos · A variação exige base de pelo menos cinco menções.';
 const pick=s=>{
 escolhido4=s;
 for(const b of principal.querySelectorAll('[data-item4]'))b.setAttribute('aria-pressed',String(s===b.dataset.item4));
 const d=meta?.ativos?.[s],a=r.mercado[s];
 if(!d||!a){$('v4det').innerHTML='<p class="soft">Selecione um ativo para examinar o sinal.</p>';return}
 const rel=lista(r.eventos).filter(e=>e.simbolo===s), x=d.x||{};
 $('v4det').innerHTML=`<div class="row"><h2>${esc(s)}</h2>${pill(d.atencao,d.alerta?'warn':'info')}</div>
 <p class="soft">${esc(d.status)} · ${esc(a.valido?'Elegível':a.motivo||'Bloqueado')}</p>
 ${compararMencoes(d)}${stats([['Ranking',d.posicao?'#'+fmt(d.posicao):'—'],['Volume relativo',unit(a.volume_relativo,'×')],['Preço em 15 min',signed(a.variacao_15m_pct)],['Bluesky',fmt(d.bluesky)],['X · 5 min',fmt(x.atual)],['X · anterior',fmt(x.anterior)],['X por minuto',num(x.atual)?fmt(x.atual/5):'—'],['Posts Reddit',fmt(d.reddit?.mencoes)],['Saldo explícito',signed(d.sentimento)],['Repetição',unit(d.repeticao_pct,'%')],['Eventos do ativo',rel.length],['Com reação medida',rel.filter(e=>e.reacao).length],['Demais registros',rel.filter(e=>!e.pista).length]])}
 <div class="v4hint">${d.risco_repeticao?'Alta repetição. Procure o fato original antes de considerar a repercussão.':d.alerta?'A atenção aumentou. Confira a notícia original e o momento da reação no gráfico.':num(d.mencoes)?'Volume de discussão não mede posições ou intenção de compra.':'Sem base comparável. Não inferir neutralidade.'}</div>
 ${rel.slice(0,2).map(e=>`<p class="annotation">${esc(e.titulo)} ${link(e.url,e.fonte)}</p>`).join('')}
 <button class="btn primary v4gap" data-grafico4="${esc(s)}">Abrir no radar ${ico('frente')}</button>`;
 };
 for(const b of principal.querySelectorAll('[data-item4]'))b.onclick=()=>pick(b.dataset.item4);
 pick(linhas.some(([s])=>s===escolhido4)?escolhido4:linhas[0]?.[0]||'');
 };
 $('v4search').oninput=e=>{busca4=e.target.value;render()};
 $('v4filter').onchange=e=>{grupo4=e.target.value;render()};
 render()
}
function noticias4(corpo,r){
 const eventos=lista(r.eventos).slice().sort((a,b)=>(Date.parse(b.instante)||0)-(Date.parse(a.instante)||0));
 corpo.innerHTML=`<section class="panel pad"><div class="row"><h2>Notícias, comunicados e agenda</h2><div class="bar"><select aria-label="Selecionar notícias" id="n4tipo"><option value="tudo">Todos</option><option value="pista">Pistas</option><option value="original">Demais registros</option><option value="agenda">Agenda</option><option value="critico">Incidentes críticos</option></select><input type="search" class="v4search" id="n4busca" aria-label="Buscar notícia" placeholder="Assunto, ativo ou fonte"></div></div><p class="soft">Pistas exigem confirmação. Uma repetição do mesmo documento conta uma vez.</p><div id="n4lista"></div></section>`;
 const filtrar=()=>{
 const q=$('n4busca').value.toLocaleLowerCase(),tipo=$('n4tipo').value;
 $('n4lista').innerHTML=eventos.filter(e=>(tipo==='tudo'||tipo==='pista'&&e.pista||tipo==='original'&&!e.pista||tipo==='agenda'&&e.agenda||tipo==='critico'&&e.critico)&&[e.titulo,e.fonte,e.simbolo].join(' ').toLowerCase().includes(q)).map(e=>`<article class="v4news"><div>${pill(e.simbolo)} <small>${e.agenda?'Agenda':e.pista?'Pista':'Registro'} · ${stamp(e.agendado_em||e.instante)==='—'?esc(e.referencia||'Hora incerta'):stamp(e.agendado_em||e.instante)}</small></div><div><b>${esc(e.titulo)}</b><small>${link(e.url,e.fonte)||esc(e.fonte)} · Consultado em ${stamp(e.consultado_em)} ${e.repeticoes?' · '+fmt(e.repeticoes)+' repetições':''}</small>
 ${e.forecast!=null?`<p>Consenso ${fmt(e.forecast)} · Anterior ${fmt(e.previous)} · Divulgado ${fmt(e.actual)}</p>`:''}
 ${e.reacao?`<p>Antes ${signed(e.reacao.antes_pct)} · Impulso ${signed(e.reacao.impulso_pct)} · Residual ${signed(e.reacao.residual_pct)}</p>`:''}</div></article>`).join('')||'<p class="soft">Sem eventos neste recorte.</p>';
 };
 $('n4busca').oninput=$('n4tipo').onchange=filtrar;filtrar()
}
function qualidade4(corpo,r){
 const a=Object.entries(r.status_fontes||{}).sort(([,v],[,w])=>v4cor(v).localeCompare(v4cor(w)));
 const f=r.fluxo||{}, n=f.mensagens||{};
 corpo.innerHTML=explicacao4(r)+`<div class="v4strip">
 ${cartao4('sinal','Coinbase',fmt(n.Coinbase),'Mensagens recebidas')}
 ${cartao4('sinal','Kraken',fmt(n.Kraken),'Negócios recebidos')}
 ${cartao4('tempo','Relógio',unit(f.adiantamento_max_s,' s'),'Adiantamento máximo da fonte')}
 ${cartao4('refresh','Velas',fmt(f.releituras),'Releituras na virada')}
 </div><section class="panel pad"><div class="row"><h2>Cobertura da rodada</h2><button id="problemas4" class="textbtn" aria-pressed="false">Ver só lacunas</button></div>
 <p class="soft">${esc(f.estado||'Sem transmissão registrada')} · ${fmt(f.comparacoes)} comparações de preço. A ausência de resposta não prova ausência de eventos.</p><div class="v4sources">${a.map(([k,v])=>`<div data-cond4="${v4cor(v)}"><b>${esc(k)}</b><small>${esc(v)}</small></div>`).join('')}</div></section>`;
 $('problemas4').onclick=e=>{const b=e.currentTarget,ativo=b.getAttribute('aria-pressed')!=='true';b.textContent=ativo?'Mostrar todas':'Ver só lacunas';b.setAttribute('aria-pressed',String(ativo));for(const el of document.querySelectorAll('[data-cond4="on"]'))el.hidden=ativo}
}
function resultados4(corpo){
 const ob=professor?.observacao_social||{};
 corpo.innerHTML=`<article class="panel pad"><h2>Atenção e movimento posterior</h2><p class="soft">Estudo acumulado das rodadas V4. Variação absoluta média após o alerta, sem assumir uma direção.</p>
 <div class="v4split v4gap">${lista(ob.resumo).map(x=>`<div class="v4hint"><b>Após ${fmt(x.minutos)} min</b>${stats([['Com alerta · '+x.alertas,unit(x.media_abs_alertas,'%')],['Controle · '+x.controle,unit(x.media_abs_controle,'%')]])}</div>`).join('')}</div>
 ${bullets(ob.avisos)}<p class="annotation">${esc(ob.erro||ob.metodo||'Faça novas coletas para verificar as janelas de 5, 15 e 30 minutos. O estudo só utiliza séries posteriores com cobertura verificável.')}</p></article>
 <article class="panel pad v4gap"><h2>Últimas observações</h2>${lista(ob.linhas).map(x=>`<div class="v4news"><div><b>${esc(x.simbolo)}</b> · ${x.alerta?'Alerta':'Controle'}<small>${stamp(x.inicio)}</small></div><div>${['5','15','30'].map(k=>k+' min · '+signed(x.retornos?.[k])).join(' &nbsp; ')}<small>${esc(x.motivo)}</small></div></div>`).join('')||'<p class="soft">Ainda sem amostra de comparação. O sistema não preenche lacunas com zeros.</p>'}</article>`
}
let msgApify4='';
function apifyUI4(corpo){
 const r=rodada,mercado=ativos(r).filter(x=>!x.somente_referencia).map(x=>x.simbolo).sort();
 if(!mercado.length)mercado.push('BTC-USD','ETH-USD','PETR4.SA','NVDA','EURUSD=X');
 const cad=[['noticias','Google News','one_dollar_store/google-news-articles-scraper','Última hora · até 15 manchetes'],['agenda','Investing.com','superslowsloth/investingcom-calendar','Hoje e amanhã · até 20 eventos de alto impacto'],['reddit','Reddit','harshmaur/reddit-scraper','Até 20 posts · ordenados por data'],['lite','Reddit Lite','trudax/reddit-scraper-lite','Até 20 posts · indexação sujeita a atraso']];
 corpo.innerHTML=`<div class="v4split"><section class="panel pad"><div class="row"><h2>Consultas manuais</h2>${pill('Apify · OAuth','info')}</div><p class="soft">Escolha um serviço. A coleta padrão não dispara estes Actors.</p>
 ${cad.map(([k,n,id,t],i)=>`<label class="v4service"><input type="radio" name="actor4" value="${k}" ${i?'':'checked'}><span><b>${n}</b><small>${t}</small><small>${esc(id)}</small></span></label>`).join('')}
 <label class="row v4gap">Instrumento<select aria-label="Símbolo para consulta" id="apSymbol">${mercado.map(s=>`<option ${s===escolhido4?'selected':''}>${esc(s)}</option>`).join('')}</select></label>
 <button id="pre4" class="btn primary v4gap" ${!online||apifyBusy?'disabled':''}>Revisar consulta</button>
 </section><section class="panel pad"><h2>Antes de usar créditos</h2><p class="soft">A prévia é local e gratuita. Cada clique em executar inicia uma consulta que pode consumir créditos. O conector solicita até 20 itens, 100 s de execução e US$ 0,10 para cobrança por evento. A cobrança por resultado e infraestrutura pode seguir outras regras.</p>
 <p>${link('https://console.apify.com/billing','Consultar saldo')} · ${link('https://console.apify.com/actors/runs','Ver execuções')}</p>
 <p class="annotation">Para Reddit, use apenas com autorização para a finalidade escolhida. Os textos sociais são processados em memória. A mesa armazena somente contagens agregadas.</p>
 <div id="response4" role="status" class="v4hint">${esc(!online?'Abra a V4 por Iniciar.cmd para usar este recurso.':msgApify4||'Nenhuma execução disparada. Revise o pedido antes de enviar.')}</div>
 <div id="confirm4"></div></section></div>`;
 const atual=()=>document.querySelector('input[name="actor4"]:checked').value;
 const informar=m=>{msgApify4=m;if($('response4'))$('response4').textContent=m};
 function limpar(){if($('confirm4'))$('confirm4').replaceChildren();if($('apSymbol'))$('apSymbol').disabled=atual()==='agenda'}
 for(const b of principal.querySelectorAll('input[name=actor4],#apSymbol'))b.onchange=limpar;
 const api=async payload=>{
 const res=await fetch('/apify',{method:'POST',headers:{'X-Mesa':token,'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(195000)});
 const json=await res.json();
 if(!res.ok)throw Error(json.erro||'Falha na solicitação. Confira o Console.');
 return json;
 };
 $('pre4').onclick=async()=>{
 if(!online||emEspera||apifyBusy)return;
 limpar();const tipo=atual(),simbolo=$('apSymbol').value,el=$('confirm4');
 try{
 const pre=await api({tipo,simbolo});
 if($('confirm4')!==el||tipo!==atual()||simbolo!==$('apSymbol').value)return;
 informar('Prévia local · '+pre.ator);
 el.innerHTML=`<pre class="v4json">${esc(JSON.stringify(pre.entrada,null,2))}</pre><label class="v4service"><input id="aceite4" type="checkbox"><span>Autorizo uma execução com possível cobrança${['reddit','lite'].includes(tipo)?' e confirmo que tenho autorização para este uso do Reddit':''}.</span></label><button disabled id="run4" class="btn primary v4gap">Executar na Apify</button>`;
 $('aceite4').onchange=e=>$('run4').disabled=!e.target.checked;
 $('run4').onclick=async()=>{
 if(apifyBusy||emEspera||!$('aceite4').checked)return;
 apifyBusy=true;limpar();$('pre4').disabled=true;
 informar('Solicitação enviada. Aguarde a resposta da Apify…');
 try{const ret=await api({chave:pre.chave,autorizar:true});informar('Consulta concluída · '+ret.recebidos+' itens retornados · '+ret.aceitos+' registros válidos após os filtros. Faça uma coleta para incorporar o resultado. Notícias expiram em 15 min. Agenda e agregados expiram em 30 min.')}
 catch(e){informar(e.message+' Confira a execução antes de repetir.')}
 finally{apifyBusy=false;if($('pre4'))$('pre4').disabled=false}
 };
 }catch(e){informar(e.message)}
 };
}
principal.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.social){sub4=b.dataset.social;escolhido4=b.dataset.nome||'';busca4='';grupo4='todos';mudar('social')}
 if(b.dataset.grafico4){filtro=ativo=b.dataset.grafico4;seletor='todos';mudar('radar')}
});
