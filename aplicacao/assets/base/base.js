// Leia os dados da rodada antes de montar as páginas. O histórico pesado é aberto sob demanda.
const $ = id => document.getElementById(id);
const {rodadas,professor,token} = JSON.parse($('dados').textContent);
rodadas.forEach((r,i)=>{
 if (!r._adiado5)return;
 const chaves=r._adiado5;delete r._adiado5;
 const abrirDetalhes=()=>{const f=$('foto5-'+i);const dados=JSON.parse(f.textContent);
  for(const k of chaves)Object.defineProperty(r,k,{value:dados[k],enumerable:true,configurable:true});f.remove();};
 for(const k of chaves)Object.defineProperty(r,k,{configurable:true,enumerable:true,get(){abrirDetalhes();return r[k]}})
});
$('dados').remove();
const online = !!token && /^https?:$/.test(location.protocol);
const esc = value=>String(value??'').replace(/[<>"&']/g,c=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[c]));
const lista = v=>Array.isArray(v)?v:[];
const num = v=>typeof v==='number' && Number.isFinite(v);
const form = {0:0,1:1,2:2,3:3,4:4,5:5,6:6,7:7,8:8};
for(const k in form)form[k]=new Intl.NumberFormat('pt-BR',{maximumFractionDigits:Number(k)});
const fmt=(n,d=2)=>num(n)?form[d].format(n):'—';
const preco=n=>fmt(n,n>=100?2:n>=1?5:8);
const unit=(n,s,d=2)=>num(n)?fmt(n,d)+s:'—';
function signed(n,s='%',d=2){
 if(!num(n))return '—';
 const decimals=n===0?d:Math.min(8,Math.max(d,Math.ceil(-Math.log10(Math.abs(n)))+1));
 return (n>0?'+':'')+unit(n,s,decimals);
}
const cor=n=>num(n)?(n>0?'pos':n<0?'neg':''):'';
const dtfmt=options=>new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',...options});
const fullDate=dtfmt({dateStyle:'short',timeStyle:'medium'});
const onlyTime=dtfmt({hour:'2-digit',minute:'2-digit'});
const stamp=(s,f=fullDate)=>s&&!isNaN(Date.parse(s))?f.format(new Date(s)):'—';
const idade=x=>!num(x)?'—':x<0?'No futuro':x<60?fmt(x)+' s':x<3600?Math.floor(x/60)+' min '+Math.floor(x%60)+' s':x<86400?Math.floor(x/3600)+' h '+Math.floor(x/60%60)+' min':Math.floor(x/86400)+' d '+Math.floor(x/3600%24)+' h';
const simbolos={
  b3:'M3 20h18M5 17v-5h3v5M11 17V8h3v9M17 17V4h3v13',
  demo7:'M3 4h18v13H3z M8 21h8 M12 17v4 M6 13l4-5 4 3 4-5',
  central:'M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z',
  social:'M3 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M15 6a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M15 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M9 11l6-4M9 13l6 4',
  treino:'M2 9l10-5 10 5-10 5L2 9 M6 12v5q6 4 12 0v-5 M22 10v6',
  sol:'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  lua:'M20 15A9 9 0 0 1 9 3a9.5 9.5 0 1 0 11 12',
  sinal:'M2 12h5l3-8 4 16 3-8h5',soma:'M17 6V4H6l7 8-7 8h11v-2',
  mundo:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2q-9 10 0 20q9-10 0-20',
  noticia:'M3 4h15v14q0 2 2 2H5q-2 0-2-2V4M18 8h4v10q0 2-2 2 M7 8h7M7 12h7M7 16h4',
  lupa:'M16 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M6 10l2 2 4-4M14 15l7 6',
  balanca:'M12 3v17M8 20h8M3 6h18M6 6l-4 8q4 5 8 0L6 6M18 6l-4 8q4 5 8 0L18 6M2 14h8m4 0h8',
  reduzir:'M5 15l7-7 7 7', parar:'M5 5h14v14H5z',pausa:'M8 4v16M16 4v16',
  marcar:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M8 12l3 3 5-6',
  radar:'M22 12a10 10 0 1 1-5-8.66 M18 12a6 6 0 1 1-6-6 M12 12 21 3 M13 12a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
  mesa:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 18l2.5 2.5L22 15',
  equipe:'M16 21v-2c0-3-3-5-7-5s-7 2-7 5v2 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M17 4a3 3 0 0 1 0 6 M18 14q4 1 4 6',
  fantasma:'M4 6h14l-1-3L4 5q-2 0-2 3v10q0 2 2 2h17V8H4q-2 0-2-1 M21 12h-5a2 2 0 0 0 0 4h5',
  lab:'M8 3h8M10 3v7L4 19q-1 2 1 2h14q2 0 1-2l-6-9V3M7 15h10',
  historico:'M3 5v5h5M3 10a9 9 0 1 1 1 7M12 7v5l4 2',
  ajuda:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M9 9a3 3 0 1 1 5 2.2Q12 12.5 12 14M12 17h.01',
  play:'M6 4l13 8-13 8z', dados:'M3 6a9 3 0 1 1 18 0 9 3 0 1 1-18 0M3 6v12a9 3 0 0 0 18 0V6M3 12a9 3 0 0 0 18 0',
  refresh:'M20 10a8.5 8.5 0 1 0-.3 6M20 4v6h-6', fora:'M14 4h6v6M10 14 20 4M19 15v5H4V5h5',
  ok:'M4 12l5 5L20 6', nao:'M6 6l12 12M18 6 6 18', ausente:'M12 5v8M12 17v1',
  branco:'M5 12h14', busca:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  velas:'M7 3v4m-3 0h6v8H4zM7 15v5M17 5v6m-3 0h6v7h-6zM17 18v3',
  linha:'M2 17 8 8l5 5 9-10', cima:'M4 16l7-7 5 5 6-6m0 5V8h-5',
  frente:'M9 6l6 6-6 6', ver:'M2 12Q12-3 22 12 12 27 2 12zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  tempo:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8 11l3 3 5-5',
  lista:'M4 6h.1M4 12h.1M4 18h.1M9 6h11M9 12h11M9 18h11',
  folder:'M3 5h7l2 2h9v13H3z', alerta:'M12 3 2 21h20zM12 10v4M12 17h.01'
};
const ico=id=>`<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${simbolos[id]||''}"/></svg>`;
const abas=[['central','Visão geral'],['b3','Bolsa brasileira'],['demo7','Demo MT5'],['radar','Radar'],['social','Social'],['mesa','Votação'],['equipe','Agentes'],['fantasma','Carteira fantasma'],['treino','Treino'],['lab','Laboratório'],['historico','Histórico']];
const tipos={simulacao:'Simulação',coleta:'Coleta',demonstracao:'Demonstração'};
const classes={acao_br:'Ações BR',acao_us:'Ações EUA',forex:'Câmbio',cripto:'Cripto',commodity:'Commodities',indice:'Índices'};
const papeis={
  scout:['Escoute de mercado','Escoute','Esc','Procura anomalias no volume, na força relativa e na velocidade dos preços.'],
  macro:['Analista macro','Macro','Mac','Confronta a tese com a agenda econômica e a reação dos mercados a juros e inflação.'],
  noticias:['Caçador de notícias','Notícias','Not','Rastreia a fonte original do evento e investiga quanto da informação já chegou aos preços.'],
  tecnico:['Analista técnico','Técnico','Téc','Avalia a estrutura em diferentes períodos, a liquidez e os níveis de entrada, alvo e invalidação.'],
  sentimento:['Analista de sentimento','Sentimento','Sen','Examina posicionamento, pressão de compra e venda e a concentração das apostas.'],
  risco:['Gestor de risco','Risco','Ris','Confere custos, risco líquido, exposição conjunta e cenários adversos.'],
  quantitativo:['Quantitativo','Quantitativo','Qua','Mede o desempenho de situações comparáveis, a cobertura da amostra e os cenários de perda.'],
  auditor:['Auditor de evidências','Auditor','Aud','Confronta as referências apresentadas com o ativo, o horário e o conteúdo da fonte.'],
  advogado:['Advogado do Diabo','Advogado','Adv','Formula a objeção mais importante contra a tese e exige uma resposta antes da decisão.'],
  professor:['Professor','Professor','Pro','Analisa os resultados posteriores e registra lições individuais sem alterar as regras por conta própria.']
};
const ids=Object.keys(papeis);
const votantes=ids.slice(0,6);
const nome=(id,i=0)=>Object.hasOwn(papeis,id)?papeis[id][i]:'Agente';
const pill=(t,c='neutral',i='')=>`<span class="pill ${c}">${i?ico(i):''}${esc(t)}</span>`;
const box=(t,p,i='radar')=>`<div class="panel empty">${ico(i)}<h2>${esc(t)}</h2><p>${esc(p)}</p></div>`;
const stat=(t,v,u='')=>`<div><dt>${esc(t)}</dt><dd class="${u}">${esc(v)}</dd></div>`;
const stats=arr=>`<dl class="stats">${arr.map(a=>stat(...a)).join('')}</dl>`;
const bullets=xs=>lista(xs).length?`<ul class="bullets">${xs.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:'';
const sec=(title,body,hint='')=>`<section class="panel pad"><h2>${esc(title)}</h2>${hint?`<p class="soft">${esc(hint)}</p>`:''}${body}</section>`;
const link=(href,label='')=>{
 try{
  const u=new URL(href);
  if(u.protocol==='https:'&&!u.username&&!u.password)
   return `<a href="${esc(u.href)}" target="_blank" rel="noopener noreferrer">${esc(label||u.hostname)} ${ico('fora')}</a>`;
 }catch{}
 return '';
};
const propostas=r=>lista(r?.propostas);
const teses=r=>propostas(r).filter(p=>p.simbolo);
const votos=p=>lista(p.votos).filter(v=>v.agente!==p.autor);
const placar=p=>votos(p).filter(v=>v.decisao==='aprovar').length;
const aprovadas=r=>lista(r?.relatorio);
const ativos=r=>Object.values(r?.mercado||{});
const disponiveis=r=>ativos(r).filter(q=>q.valido&&!q.somente_referencia);
const isDemo=r=>r?.modo==='demonstracao';
const modo=r=>Object.hasOwn(tipos,r?.modo)?tipos[r.modo]:'Registro';
const demonstracao=rodadas.length&&rodadas.every(isDemo);
const simulacoes=demonstracao?rodadas:rodadas.filter(x=>x.modo==='simulacao');
const visto=(id,selecionado)=>`aria-pressed="${id===selecionado}"`;
const custo=p=>unit(p.custo_bps,' pb');
const principal=$('area');
let rodada=rodadas.at(-1), pagina='', seletor='todos', filtro='', ativo='', indice=0, avaliador='', agente='scout', carteira='todos', modoGrafico='velas';
function atualizarSeNecessario(id){
 const el=$(id);
 if(matchMedia('(max-width:950px)').matches&&el&&el.getBoundingClientRect().top>innerHeight*.6)
   el.scrollIntoView({block:'start'});
}
function fontes(refs){
 if(!lista(refs).length)return '';
 return `<details><summary>Fontes e evidências (${refs.length})</summary>${refs.map(s=>`<div class="ref">${s.fato?`<p>${esc(s.fato)}</p>`:''}${link(s.url)||'<small>Sem link disponível</small>'}${s.origem===''?' · Sem rastreio':''}${s.instante?`<small>${stamp(s.instante)}</small>`:''}</div>`).join('')}</details>`;
}
function seletorRodada(){
 $('selecao').innerHTML=rodadas.length?`<label for="rodada">Rodada</label><select id="rodada" aria-label="Selecionar rodada">${rodadas.map((r,i)=>`<option value="${i}" ${r===rodada?'selected':''}>${String(r.versao||"").startsWith("4.")?"V4 · ":String(r.versao||"").startsWith("5.")?"V5 · ":String(r.versao||"").startsWith("6.")?"V6 · ":String(r.versao||"").startsWith("7.")?"V7 · ":String(r.versao||"").startsWith("8.")?"V8 · ":""}${modo(r)} · ${stamp(r.fim)}</option>`).reverse().join('')}</select>`:'';
 if($('rodada'))$('rodada').onchange=e=>abrir(Number(e.target.value));
}
