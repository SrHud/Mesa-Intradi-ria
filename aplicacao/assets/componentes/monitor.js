// O mostrador só interpola entre valores confirmados pelo servidor.
// O relógio e os indicadores de atividade são independentes das porcentagens.
const semAnimacao=matchMedia('(prefers-reduced-motion: reduce)');
const iconesAgente=['radar','mundo','noticia','velas','sinal','shield','soma','lupa','balanca','treino'];
const iconeAgente=id=>ico(iconesAgente[ids.indexOf(id)]);
const cronometro=ms=>{
 const t=Math.max(0,Math.trunc(ms/1000));
 return [Math.floor(t/60),t%60].map(v=>String(v).padStart(2,'0')).join(':');
};
const tarefas={
 coleta:[[0,'Memória'],[7,'Radar'],[42,'Séries'],[82,'Viabilidade'],[92,'Fila'],[94,'Registro'],[100,'Fim']],
 simulacao:[[0,'Coleta'],[28,'Teses'],[42,'Revisão'],[61,'Preços'],[68,'Votação'],[87,'Decisão'],[100,'Fim']],
 treinamento:[[0,'Memória'],[10,'Séries'],[18,'Treino'],[64,'Critérios'],[90,'Resumo'],[97,'Painel'],[100,'Fim']]
};
const modais={simulacao:'Rodada em análise',coleta:'Coleta de mercado',treinamento:'Treinamento local'};
const strEstado={ativo:'Analisando',concluido:'Concluído',erro:'Com falha',fila:'Na fila'};
let ultimoEstado=null, animacao=0, relogio=0, amostraTimer=0, reproduzindo=false;
let valorExibido=0, inicioLocal=0,ultimoAlvo=-1;
function publicar(n){
 valorExibido=n;
 $('circulo').setAttribute('stroke-dashoffset',String(100-n));
 $('porcentagem').textContent=fmt(Math.floor(n),0);
 $('andamento').style.transform=`scaleX(${n/100})`;
}
function interpolar(valor){
 if(ultimoAlvo===valor)return;
 ultimoAlvo=valor;
 const origem=valorExibido,inicio=performance.now();
 cancelAnimationFrame(animacao);
 const quadro=t=>{
  const f=semAnimacao.matches?1:Math.min(1,Math.max(0,(t-inicio)/460));
  publicar(f===1?valor:origem+(valor-origem)*(1-(1-f)**3));
  if(f<1)animacao=requestAnimationFrame(quadro);
 };
 quadro(inicio);
}
function estruturaMonitor(modo,replay){
 const titulo=replay?(isDemo(rodada)?'Ensaio fictício':'Reprodução do histórico'):modais[modo];
 
 return `<div class="row liveHead">
  <span class="bar"><i class="pulse"></i>${titulo}<span id="submodo"></span></span>
  <div class="bar"><span class="bar decorrido">${ico('tempo')}<time id="decorrido">00:00</time></span>
    ${replay?`<button type="button" class="btn borda" id="pausar" title="Pausar reprodução" aria-label="Pausar reprodução">${ico("pausa")}</button><button id="parar" class="btn borda" aria-label="Fechar reprodução">${ico('nao')}Fechar</button>`:''}
    <button class="btn borda" id="minimizar" aria-label="Minimizar painel" aria-expanded="true">${ico('reduzir')}</button></div>
 </div>
 <div class="central">
  <div class="liveStatus">
   <div class="dial" id="dial" role="progressbar" aria-label="Etapas concluídas" aria-valuemin="0" aria-valuemax="100">
    <svg viewBox="0 0 126 126" aria-hidden="true" fill="none">
     <circle cx="63" cy="63" r="61" stroke="currentColor" stroke-width="3" stroke-dasharray="1 3" opacity=".36"/>
     <circle cx="63" cy="63" r="53" stroke="#ffffff1a" stroke-width="7"/>
     <circle id="circulo" cx="63" cy="63" r="53" stroke="currentColor" stroke-width="7" stroke-linecap="round" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100" transform="rotate(-90 63 63)"/>
    </svg>
    <div><b id="porcentagem">0</b>%</div>
   </div>
   <div class="progressBody">
    <div class="bar" id="etapa"></div>
    <h2 id="acaoAtual"></h2>
    <div class="pista"><div id="andamento"></div></div>
    <ol class="etapas">${tarefas[modo].map(([v,l])=>`<li data-fracao="${v}">${l}</li>`).join('')}</ol>
   </div>
  </div>
  <section class="atividade"><div class="row"><strong>Atividade recente</strong>${ico('sinal')}</div><ol id="ultimos"></ol></section>
 </div>
 ${modo==='simulacao'?`<div class="onlineTeam">${ids.map(id=>`<div data-agent="${id}" data-estado="fila">
   ${iconeAgente(id)}<div><b>${nome(id,1)}</b><small>Na fila</small></div><i></i></div>`).join('')}</div>`:''}
 <details id="todas"><summary>Ver registro de atividades</summary><ol id="timeline"></ol></details>`;
}
function montarMonitor(s,replay){
 ultimoAlvo=-1;
 valorExibido=0;
 const box=$('progresso');
 $('resumo').hidden=true;
 box.hidden=false;
 box.className='';
 box.innerHTML=estruturaMonitor(s.modo,replay);
 $('minimizar').onclick=()=>{
  const reduzido=box.classList.toggle('reduzido');
  $('minimizar').setAttribute('aria-label',reduzido?'Expandir painel':'Minimizar painel');
  $('minimizar').setAttribute('aria-expanded',String(!reduzido));
 };
 if($('parar'))$('parar').onclick=ocultarMonitor;
 if(!replay&&rodada)box.insertAdjacentHTML('beforeend',`<small id="historicoAtual">Enquanto a mesa trabalha, as seções abaixo mostram o histórico disponível.</small>`);
 if(!replay){
   inicioLocal=s.inicio_ms||Date.now();
   const clock=()=>{$('decorrido').textContent=cronometro(Date.now()-inicioLocal)};
   clearInterval(relogio);relogio=setInterval(clock,1000);clock();
 }
}
function ocultarMonitor(){
 clearTimeout(amostraTimer);clearInterval(relogio);cancelAnimationFrame(animacao);
 $('resumo').hidden=false;
 $('progresso').hidden=true;
 $('progresso').replaceChildren();
 if(reproduzindo){travar(false);$('replay')?.focus({preventScroll:true})}
 reproduzindo=false;
 ultimoEstado=null;
}
function exibirEventos(ev){
 return ev.slice().reverse().map(e=>`<li><time>${cronometro(e.ms||0)}</time><span>${esc(e.t)}</span></li>`).join('');
}
function monitor(s,replay=false){
 if(!Object.hasOwn(tarefas,s.modo))s.modo=acao||'simulacao';
 if(!ultimoEstado||ultimoEstado.modo!==s.modo||s.inicio_ms!==ultimoEstado.inicio_ms)montarMonitor(s,replay);
 const {mensagem,agentes={},modo}=s,ev=lista(s.eventos);
 const n=Math.max(0,Math.min(100,num(s.progresso)?s.progresso:0));
 interpolar(n);
 $('dial').setAttribute('aria-valuenow',String(n));
 if(replay)$('decorrido').textContent=cronometro(ev.at(-1)?.ms||0);
 if(s.mensagem!==ultimoEstado?.mensagem||n!==ultimoEstado?.progresso||s.fase!==ultimoEstado?.fase){
  $('submodo').textContent=replay?'· Reprodução por etapas':modo==='treinamento'?'· Sem IA':s.laboratorio?'· Experimento A/B':s.amplo?'· Universo amplo':'· Universo rápido';
  const fases=tarefas[modo],atual=fases.filter(([k])=>n>=k).length-1;
  $('etapa').textContent=n===100?'Processo concluído':`Etapa ${atual+1} de ${fases.length-1}  /  ${fases[atual][1]}`;
  $('acaoAtual').textContent=mensagem||'Preparando o ambiente…';
  $('anuncio').textContent=`${n}% · ${mensagem}`;
  const pulou=modo==='simulacao'&&n>=87&&(replay?!teses(rodada).length:ev.some(e=>e.t.includes('sem proposta para votar')||e.t.includes('IA dispensada')||e.t.includes('0 votos emitidos')&&!ev.some(e=>e.n===68)));
  for(const [i,li] of [...document.querySelectorAll('[data-fracao]')].entries()){
    const ignorada=pulou&&[42,61,68].includes(fases[i][0]);
    li.className=ignorada?'pulada5':i===atual?'current':i<atual?'done':'';
    li.textContent=fases[i][1]+(ignorada?' · dispensada':'');
  }
 }
 const anterior=lista(ultimoEstado?.eventos);
 if(ev.length!==anterior.length||ev.at(-1)?.ms!==anterior.at(-1)?.ms||ev.at(-1)?.t!==anterior.at(-1)?.t){
  $('ultimos').innerHTML=exibirEventos(ev.slice(-3));
  $('timeline').innerHTML=exibirEventos(ev);
 }
 for(const el of document.querySelectorAll('[data-agent]')){
  const id=el.dataset.agent,d=agentes[id]||{};
  const chave=Object.hasOwn(strEstado,d.estado)?d.estado:'fila';
  if(el.dataset.estado!==chave||(chave==='fila'&&n===ev[0]?.n)){
   el.dataset.estado=chave;
   el.querySelector('small').textContent=strEstado[chave];
  }
  const resumo=d.mensagem?.split(' · ')||[];
  if(chave==='fila'&&n>=100)el.querySelector('small').textContent='Sem etapa';
  if(chave==='ativo'&&resumo.length>=3){
   el.querySelector('small').textContent=resumo[1].replace('leitura independente','Leitura inicial').replace('auditoria final','Revisão final').replace('contestação','Contestação').replace('réplica','Réplica').replace('votação','Votação');
  }
  el.title=d.mensagem||nome(id,3);
 }
 ultimoEstado=s;
}
function reproduzir(){
 if(ultimoEstado||enviando)return;
 const ev=lista(rodada?.progresso_eventos).map(e=>({...e}));
 if(rodada?.modo==='coleta')for(const e of ev)if(e.n===94&&e.t.includes('votos'))e.t='Salvando preços e fontes. Sem análise dos seis autores.';
 if(!ev.length)return;
 if(ev.at(-1)?.n<100)ev.push({n:100,t:rodada.modo==='coleta'?'Coleta concluída · sem IA':!teses(rodada).length?'Sem proposta para votar':'Fim da simulação',ms:ev.at(-1).ms});
 window.scrollTo({top:0,behavior:'instant'});
 reproduzindo=true;travar(true);
 const agentes={},modo=rodada.modo==='coleta'?'coleta':'simulacao';
 let i=0,pausado=false;
 function passo(){
  const e=ev[i++];
  if(e.agente)agentes[e.agente]={estado:e.estado,mensagem:e.t};
  monitor({modo,progresso:e.n,mensagem:e.t,eventos:ev.slice(0,i),agentes},true);
  if(i===1){
   $('pausar').focus({preventScroll:true});
   $('pausar').onclick=()=>{
    clearTimeout(amostraTimer);
    if(i===ev.length){
     i=0;
     for(const k of Object.keys(agentes))delete agentes[k];
     publicar(0);ultimoAlvo=-1;
    }
    pausado=!pausado;
    $('pausar').innerHTML=ico(pausado?'play':'pausa');
    $('pausar').title=pausado?'Continuar reprodução':'Pausar reprodução';
    $('pausar').setAttribute('aria-label',$('pausar').title);
    $('progresso').classList.toggle('pausado',pausado);
    if(!pausado)passo();
   };
  }
  if(i<ev.length){
   amostraTimer=setTimeout(passo,Math.max(160,Math.min(760,18000/ev.length)));
  }else{
   pausado=true;
   $('progresso').classList.add('pausado');
   $('pausar').innerHTML=ico('refresh');
   $('pausar').title='Reproduzir novamente';
   $('pausar').setAttribute('aria-label',$('pausar').title);
  }
 }
 passo();
}
