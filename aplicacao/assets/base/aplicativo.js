// Navegação e resumo. Arquivos locais nunca enviam requisições.
const paginas={b3:painelB3,demo7:painelDemo7,central:central5,radar,social:pulsoSocial,mesa:matriz,equipe,fantasma:resultados,treino:treinamento,lab:laboratorio,historico};
function coletaRegistrada8(r) {
 return r?.modo === 'coleta' && /^\d{8}T\d{12}Z$/.test(r.id) && !isDemo(r);
}
function ajustarAcaoAgentes8() {
 const botao = $('chamarAgentes8');
 if (!botao) return;
 const coleta = coletaRegistrada8(rodada);
 const escolher = !coleta && privado7();
 botao.hidden = escolher && !rodadas.some(coletaRegistrada8);
 botao.dataset.modo = coleta ? 'analisar_coleta' : escolher ? 'escolher_coleta' : 'simulacao';
 botao.innerHTML = ico('play') + (coleta ? 'Analisar esta coleta' : escolher ? 'Escolher coleta para análise' : 'Simular com agentes');
}
function cabecalho(){
 ajustarAcaoAgentes8();
 const r=rodada, coleta=r?.modo==='coleta',demo=isDemo(r);
 const elegiveis=disponiveis(r).length,referencias=ativos(r).filter(q=>q.somente_referencia).length;
 const universo=ativos(r).length-referencias;
 const quantidade=aprovadas(r).length, pp=teses(r);
 const decisao=quantidade?quantidade===1?'1 hipótese aprovada':quantidade+' hipóteses aprovadas':'Nenhuma hipótese aprovada';
 const atividade=r?.modo==='simulacao'?atividade5(r):null;
 const semTeses=atividade&&!pp.length;
 const titulo=semTeses?(atividade.n===6?'Mesa em observação':!atividade.n&&!atividade.selecionados.length?'Sem finalistas para analisar':'Análise incompleta'):!r?'Mesa pronta para começar':coleta?'Triagem de mercado':decisao;
 const descricao=!r?'Pesquise o mercado ou explore o fluxo com dados fictícios.':
  demo?'Demonstração com dados fictícios. Resultados excluídos da memória.':
  coleta?'Triagem concluída · Analistas de IA não acionados':
  semTeses?`${atividade.n}/6 respostas · ${atividade.leituras} leituras · Sem proposta para votação`:
  quantidade?'Simulação histórica. Cada aprovação recebeu cinco votos favoráveis.':
  !pp.length?'Nenhuma tese apresentada. Consulte os motivos de cada agente.':'Relatório vazio. Confira os vetos e as evidências.';
 const label=r?(String(r.versao||"").startsWith("4.")?"Arquivo V4 · ":String(r.versao||"").startsWith("5.")?"Arquivo V5 · ":eh6(r)?"Arquivo V6 · ":"")+modo(r)+(demo?'':r.amplo?' ampla':' rápida')+' · '+stamp(r.fim)+' BRT':'SIMULAÇÃO LOCAL';
 const indicadores=coleta||!r?[
  ['Instrumentos',universo],['Elegíveis',elegiveis],['Bloqueados',universo-elegiveis],['Referências',referencias]
 ]:[
  ['Propostas',pp.length],['Votos',pp.flatMap(votos).filter(v=>['aprovar','vetar'].includes(v.decisao)).length],
  ['Com 4/5',pp.filter(p=>placar(p)===4).length],['Aprovadas',quantidade]
 ];
 const contexto=r?.contexto;
 const acervo=reproduzivel(r),sinais=coleta?['dados','marcar','shield','mundo']:['lista','mesa','alerta','marcar'];
 const iniciais=[['Agentes',10],['Votantes',6],['Quórum','5/5'],['Auxiliares',4]];
 const numeros=semTeses?[['Respostas',atividade.n+'/6'],['Leituras',atividade.leituras],['Teses',0],['Votos',0]]:r?indicadores:iniciais;
 const legendas=r?sinais:['equipe','mesa','marcar','shield'];
 $('resumo').innerHTML=`<div class="hero row">
  <div><div class="eyebrow">${esc(label)}</div><h1>${esc(titulo)}</h1>
    <div class="bar subtitulo"><p>${esc(descricao)}</p>${acervo?`<button type="button" id="replay" class="historicoBtn">${ico('play')}${demo?'Animar exemplo':'Rever etapas'}</button>`:''}</div></div>
   <dl class="counters">${numeros.map(([n,x],i)=>`<div><dt>${ico(legendas[i])}${n}</dt><dd>${x}</dd></div>`).join('')}</dl>
  </div>`;
 if($('replay')){$('replay').disabled=emEspera;$('replay').onclick=reproduzir;}
 const avisos=lista(r?.avisos);
 $('avisos').innerHTML=`${!online&&!demo?`<div class="offline bar">${ico('folder')}<span>Arquivo local. Execute <b>Iniciar.cmd</b> para coletar preços ou iniciar uma simulação com a cota do Codex.</span></div>`:''}
  ${avisos.length===1?`<div class="warnings bar">${ico('alerta')}<span>${esc(avisos[0])}</span></div>`:avisos.length?`<details class="warnings"><summary>${avisos.length} avisos da rodada</summary>${bullets(avisos)}</details>`:''}
  <div id="contexto">${regimes(contexto)}</div>`;
 ligarContexto();
}
function abrir(i){
 if(reproduzindo)ocultarMonitor();
 const manterB3=pagina==='b3';
 rodada=rodadas[i];
 filtro='';seletor='todos';ativo='';limiteLista=40;carteira='todos';
 const pp=propostas(rodada);
 indice=pp.findIndex(p=>p.simbolo&&votos(p).some(v=>v.decisao==='vetar'));
 if(indice<0)indice=Math.max(0,pp.findIndex(p=>p.simbolo));
 avaliador=pp[indice]?votos(pp[indice]).find(v=>v.decisao==='vetar')?.agente:'';
 if($('rodada'))$('rodada').value=String(rodadas.indexOf(rodada));
 foco5='';limpar6();foco7='';tab5=novo6(rodada)?'central7':'planos';cabecalho();mudar(manterB3?'b3':novo6(rodada)?'central':(isDemo(rodada)||rodada?.modo==='simulacao')?'mesa':'central');
}

function mudar(id){
 if(professor.somenteDemo7)id='demo7';
 document.body.classList.toggle('emDemo7',id==='demo7');
 if(id!=='demo7'&&pagina==='demo7')descartarDemo7();
 pagina=id;
 for(const el of document.querySelectorAll('[data-page]'))el.setAttribute('aria-pressed',String(id===el.dataset.page));
 $('contexto').hidden=id!=='radar'&&!(id==='mesa'&&teses(rodada).length);
 try {
  paginas[id]();
 } catch(erro) {
  // A falha de uma seção não deve interromper o monitor de conexão nem a navegação.
  console.error("Falha ao exibir a seção", id, erro);
  principal.innerHTML='<section class="panel pad" role="alert"><h2>Não foi possível exibir esta seção</h2><p>As rodadas permanecem no computador. Recarregue a página ou consulte o histórico.</p><button type="button" class="btn borda" id="reabrir8">Recarregar página</button></section>';
  $("reabrir8").onclick=()=>location.reload();
  return;
 }
 if(novo6(rodada)&&['mesa','treino','lab','equipe'].includes(id))principal.insertAdjacentHTML('afterbegin',acesso6(rodada,id));
 principal.dataset.aba=id;
 for(const a of principal.querySelectorAll('[data-configurar],[data-sim5]'))a.disabled=emEspera;
 const sel=document.querySelector('nav button[aria-pressed="true"]');
 const nav=$('abas');
 if(sel&&nav.scrollWidth>nav.clientWidth)nav.scrollTo({left:sel.offsetLeft-(nav.clientWidth-sel.offsetWidth)/2,behavior:'instant'});
 if(window.scrollY>0)window.scrollTo({top:0,behavior:'instant'});
}
$('abas').innerHTML=(professor.somenteDemo7?abas.filter(x=>x[0]==='demo7'):abas).map(([id,t])=>`<button data-page="${id}" aria-label="${t}">${ico(id)}${id==='fantasma'?'Carteira<span class="estendido"> fantasma</span>':t}</button>`).join('');
for(const b of document.querySelectorAll('[data-page]'))b.onclick=()=>mudar(b.dataset.page);
function cabecalhoAcoes(){
 const exemplo=isDemo(rodada),uri=online?'/exemplo':'Exemplo.html';
 const amostra=exemplo?'':`<a href="${uri}" class="btn transparent" target="_blank" rel="noopener">${ico('ver')}Ver exemplo</a>`;
 $('acoes').innerHTML=online?`${amostra}<button type="button" data-modo="coleta" class="btn borda">${ico('dados')}Coletar sem IA</button><button type="button" id="chamarAgentes8" data-modo="simulacao" class="btn launch">${ico('play')}Simular com agentes</button>`:
 `${amostra}<span class="mode">${exemplo?'Dados fictícios':'Somente leitura'}</span><button class="btn borda" id="reler" title="Recarregar arquivo" aria-label="Recarregar arquivo">${ico('refresh')}</button>`;
 if($('reler'))$('reler').onclick=()=>location.reload();
 $('acoes').insertAdjacentHTML('afterbegin','<button class="btn borda" id="tema" type="button"></button>');
 iniciarTema();
}
let origemAnalise8=null;
let acao='',enviando=false,timer=0,lendo=false,emEspera=online,sequencia=0,atualizando=false;
const modal=$('config');
function configurar(modo){
 if(!online||emEspera||reproduzindo)return;
 if (modo === 'escolher_coleta') {
  const i = rodadas.findLastIndex(coletaRegistrada8);
  if (i < 0) return;
  abrir(i);
  modo = 'analisar_coleta';
 }
 origemAnalise8 = modo === 'analisar_coleta' && coletaRegistrada8(rodada) ? rodada : null;
 if (modo === 'analisar_coleta' && !origemAnalise8) return;
 if (modo === 'simulacao' && privado7()) return;
 acao=origemAnalise8 ? 'simulacao' : modo;
 const ia=acao==='simulacao',treino=acao==='treinamento';
 $('universo').hidden=treino || Boolean(origemAnalise8);
 $('outroUniverso8').hidden=!origemAnalise8 || privado7();
 $('listaDaColeta8').hidden=!origemAnalise8;
 $('listaDaColeta8').open=false;
 if (origemAnalise8) {
  const ids = origemAnalise8.fila6?.finalistas ?? atividade5(origemAnalise8).selecionados.map(x=>x.simbolo);
  $('simbolosDaColeta8').textContent = lista(ids).join(' · ') || 'A triagem terminou sem finalistas.';
 }
 $('tituloConfig').textContent=origemAnalise8?'Analisar esta coleta com os agentes':ia?'Analisar com os seis agentes':treino?'Treinamento histórico':'Coletar sem IA';
 $('extraLab').hidden=!ia;
 $('segundaVotacao').checked=false;
 const explicar=()=>{
  const sessoes=$('segundaVotacao').checked?28:21;
  if (origemAnalise8) {
   const r = origemAnalise8;
   const n = atividade5(r).selecionados.length;
   $('explica').textContent = `Coleta ${r.amplo ? 'ampla' : 'rápida'} de ${stamp(r.fim)} BRT · ${n} finalistas na triagem. A mesa atualiza preços e evidências em fontes públicas e encaminha os finalistas públicos válidos aos seis analistas. Os dados da XP ficam no PC. Até ${sessoes} sessões da cota do Codex.`;
   return;
  }
  $('explica').textContent=ia?
    `Novos preços e seis análises independentes se houver finalistas. Cada proposta recebe cinco avaliações externas. Sem tese, a mesa exibe os pareceres. Até ${sessoes} sessões da cota do Codex. Sem envio de ordens.`:
    treino?'Reproduza as séries da última coleta disponível em ordem cronológica e compare estratégias. Não usa IA nem altera a carteira.':
    'Apenas preços, notícias, radar social e triagem. Sem pareceres ou votos. Depois da triagem, use Analisar esta coleta para chamar os agentes. Nenhum Actor da Apify será iniciado.';
 };
 $('segundaVotacao').onchange=explicar;
 explicar();
 $('confirmar').textContent=origemAnalise8?'Confirmar análise':ia?'Confirmar simulação':treino?'Iniciar treinamento':'Coletar sem IA';
 modal.querySelector('input[value="'+(ia&&rodada?.amplo?'amplo':'rapido')+'"]').checked=true;
 modal.showModal();
}
function travar(valor){
 emEspera=valor;
 for(const b of document.querySelectorAll('[data-modo],[data-configurar],[data-sim5],#replay'))b.disabled=valor;
 if($('rodada'))$('rodada').disabled=reproduzindo&&valor;
 $('confirmar').disabled=valor;
}
function alerta(msg){
 $('erro').innerHTML=msg?`<div class="notice error">${esc(msg)}</div>`:'';
}
function conexao(txt,ok=true){
 const el=$('conexao');
 if(el.textContent===txt)return;
 el.innerHTML=`<span class="dot ${ok?'':'exception'}"></span>${esc(txt)}`;
}
async function enviar(){
 if(!online||enviando||emEspera||!acao)return;
 sequencia++;
 enviando=true;
 clearTimeout(timer);
 const amplo=origemAnalise8 ? Boolean(origemAnalise8.amplo) : acao!=='treinamento'&&modal.querySelector('input[name="universo"]:checked').value==='amplo';
 const pedido={modo:acao,amplo};
 if(origemAnalise8)pedido.coleta_id=origemAnalise8.id;
 if(acao==='simulacao'&&$('segundaVotacao').checked)pedido.laboratorio=true;
 modal.close();travar(true);alerta('');
 window.scrollTo({top:0,behavior:'instant'});
 monitor({modo:acao,amplo,progresso:0,mensagem:'Solicitando início…'});
 let mensagem='';
 try{
  const r=await fetch('/rodada',{method:'POST',headers:{'X-Mesa':token,'Content-Type':'application/json'},
     body:JSON.stringify(pedido),signal:AbortSignal.timeout(10000)});
  if (r.status !== 202) {
   const resposta = await r.json().catch(() => ({}));
   mensagem = r.status === 409 ? 'Já existe uma rodada em andamento.' :
    typeof resposta.erro === 'string' ? resposta.erro :
    origemAnalise8 && r.status === 400 ? 'A coleta selecionada não está disponível. Confira o histórico.' :
    'A rodada não iniciou. Recarregue a página e tente novamente.';
  }
 }catch{
  mensagem='Não recebemos a confirmação. Confira o estado da mesa antes de tentar novamente.';
 }finally{
  enviando=false;
  if(mensagem){alerta(mensagem);ocultarMonitor()}
  agendarEstado(50);
 }
}
function agendarEstado(intervalo){
 clearTimeout(timer);
 if(online&&!atualizando)timer=setTimeout(consultarEstado,intervalo);
}
let ultimaFalha='';
async function consultarEstado(){
 if(!online||enviando)return;
 if(lendo){agendarEstado(150);return}
 lendo=true;
 const pedidoAtual=sequencia;
 let intervalo=4000;
 try{
  const r=await fetch('/estado',{cache:'no-store',headers:{'X-Mesa':token},signal:AbortSignal.timeout(6000)});
  if(!r.ok)throw Error();
  const dados=await r.json();
  if(enviando||pedidoAtual!==sequencia)return;
  conexao(dados.ocupado?'Em atividade':'Servidor local');
  if(dados.geracao>geracaoInicial&&!dados.ocupado){
   atualizando=true;
   if(reproduzindo)ocultarMonitor();
   travar(true);
   if(dados.modo)monitor({...dados,progresso:100,mensagem:'Concluído. Abrindo resultados…'});
   if((dados.modo||acao)==='treinamento')history.replaceState(null,'','#treino');
   clearTimeout(timer);
   setTimeout(()=>location.reload(),semAnimacao.matches?80:740);
   return;
  }
  if(ultimaFalha!==dados.erro||dados.ocupado&&$('erro').textContent)alerta(dados.erro||'');
  ultimaFalha=dados.erro||'';
  if(dados.ocupado){
   if(modal.open)modal.close();
   if(reproduzindo)ocultarMonitor();
   travar(true);
   monitor(dados);
   intervalo=450;
  }else if(!reproduzindo){
   travar(false);
   if(ultimoEstado)ocultarMonitor();
  }
 }catch{
  if(!enviando&&pedidoAtual===sequencia){
   ultimaFalha='A conexão local foi interrompida. Abra Iniciar.cmd se a janela da mesa estiver fechada.';
   alerta(ultimaFalha);conexao('Desconectado',false);ocultarMonitor();travar(true);
  }
 }finally{
  lendo=false;
  if(!enviando)agendarEstado(pedidoAtual===sequencia?intervalo:80);
 }
}
topografia();
conexao(online?'Conectando':demonstracao?'Exemplo':'Arquivo local',false);
cabecalhoAcoes();
seletorRodada();
abrir(rodadas.length-1);
if(location.hash==='#animar'&&demonstracao&&!semAnimacao.matches)reproduzir();
function atalho6(){
 const h=location.hash,tab={'#central':'central7','#banco':'banco7','#estrategias':'metodos7','#fila':'fila6','#criterios':'criterios6','#professor':'prof6'}[h];
 if(h==='#b3')mudar('b3');
 if(h==='#demo')mudar('demo7');
 if(h==='#pesquisa'){abaWallet7='pesquisa';mudar('demo7')}
 if(h==='#votacao')mudar('mesa');
 if(tab&&novo6(rodada)){tab5=tab;mudar('central')}
}
window.addEventListener('hashchange',atalho6);atalho6();
if(location.hash==='#radar')mudar('radar');
if(location.hash.startsWith('#coleta-')){
 const i=rodadas.findIndex(r=>coletaRegistrada8(r)&&r.id===location.hash.slice(8));
 if(i>=0){abrir(i);history.replaceState(null,'',location.pathname)}
}
if(location.hash==='#social')mudar('social');
if(location.hash==='#treino'){
 mudar('treino');
 if(online)history.replaceState(null,'',location.pathname);
}
principal.addEventListener('click',e=>{
 const alvo=e.target.closest('button');
 if(alvo?.dataset.configurar)configurar(alvo.dataset.configurar);
 if(alvo?.dataset.abrirAba)mudar(alvo.dataset.abrirAba);
});
if(online){
 $('fechar').innerHTML=ico('nao');
 $('cancelar').onclick=$('fechar').onclick=()=>modal.close();
 $('confirmar').onclick=enviar;
 $('outroUniverso8').onclick=()=>{modal.close();configurar('simulacao')};
 for(const b of document.querySelectorAll('[data-modo]'))b.onclick=()=>configurar(b.dataset.modo);
 travar(true);
 consultarEstado();
}
