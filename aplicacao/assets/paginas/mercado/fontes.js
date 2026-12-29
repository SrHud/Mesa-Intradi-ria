// Eventos e fontes do ativo em foco no radar.
function dataPublica(f){
 if(f.agendado_em)return stamp(f.agendado_em)+' BRT';
 if(f.instante)return stamp(f.instante);
 const ref=f.referencia||'';
 return /^\d{4}-\d{2}-\d{2}$/.test(ref)?ref.split('-').reverse().join('/'):esc(ref||'Sem horário');
}
function eventos(){
 const itens=lista(rodada?.eventos),fontes=Object.entries(rodada?.status_fontes||{});
 if(!itens.length&&!fontes.length)return '';
 const nomes=[...new Set(itens.map(e=>e.fonte).filter(Boolean))].sort();
 return `<section class="panel pad calendar" id="eventos" tabindex="-1"><div class="row">
  <h2>Agenda e comunicados</h2><button class="textbtn" id="voltarRadar">Voltar ao radar ${ico('radar')}</button></div>
  <p class="soft">Datas sem horário indicam apenas a referência informada na fonte.</p>
  ${fontes.length?`<details class="cobertura"><summary>Estado das fontes · ${fontes.length}</summary>
    <div class="sourcesGrid">${fontes.map(([n,t])=>`<div><b>${esc(n)}</b><small>${esc(String(t).replace(/^1 registros$/,'1 registro'))}</small></div>`).join('')}</div></details>`:''}
  <div class="row menuEventos"><div class="bar"><select id="tipoEvento" aria-label="Tipo de publicação">
    <option value="todos">Todas as publicações</option><option value="agenda">Agenda</option><option value="publicacao">Comunicados e dados</option>
   </select><select id="origemEvento" aria-label="Filtrar por fonte"><option value="">Todas as fontes</option>
    ${nomes.map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('')}</select>
   <label class="search">${ico('busca')}<input type="search" id="pesquisaEventos" aria-label="Buscar publicação" placeholder="Ativo ou texto"></label></div>
   <small id="quantidadeEventos"></small></div>
  <div id="publicacoes" class="list"></div></section>`;
}
function ligarEventos(){
 const agenda=$('eventos');
 if(!agenda)return;
 $('voltarRadar').onclick=()=>{$('busca').focus({preventScroll:true});$('abas').scrollIntoView({block:'start'})};
 if($('irAgenda'))$('irAgenda').onclick=()=>{agenda.focus({preventScroll:true});agenda.scrollIntoView({block:'start'})};
 const chave=s=>String(s).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 function atualizar(){
  const f=chave($('pesquisaEventos').value.trim()),tipo=$('tipoEvento').value,n=$('origemEvento').value;
  const tempo=e=>Date.parse(e.agendado_em||e.instante||e.referencia)||0;
  const itens=lista(rodada.eventos).filter(e=>(tipo==='todos'||!!e.agenda===(tipo==='agenda'))&&(!n||e.fonte===n)&&
    (!f||chave([e.titulo,e.simbolo,e.fonte,e.referencia].join(' ')).includes(f))).sort((a,b)=>
     Number(!!b.agenda)-Number(!!a.agenda)||(a.agenda?tempo(a)-tempo(b):tempo(b)-tempo(a)));
  $('quantidadeEventos').textContent=itens.length+(itens.length===1?' resultado':' resultados');
  $('publicacoes').innerHTML=itens.map(e=>`<article>
    <div><time>${dataPublica(e)}</time><small>${e.agenda?'Agenda':'Publicação'} · ${esc(e.simbolo)}</small></div>
    <div><b>${esc(e.titulo)}</b>${e.pista?pill("Pista · conferir original","warn"):""}${e.repeticoes?pill(fmt(e.repeticoes)+" repetições"):""}${e.forecast!=null?`<small>Consenso ${fmt(e.forecast)} · Anterior ${fmt(e.previous)} · Divulgado ${fmt(e.actual)}</small>`:""}<small>${link(e.url,e.fonte)||esc(e.fonte)} · Consulta em ${stamp(e.consultado_em)}</small>
    ${e.agenda?`<small>${e.agendado_em?'Fuso da fonte · '+esc(e.fuso||'—'):'Horário sem confirmação'}</small>`:''}
    ${e.reacao?`<p class="annotation">${esc(e.reacao.resumo)}</p>
    <small>Antes · ${signed(e.reacao.antes_pct)} &nbsp; Impulso · ${signed(e.reacao.impulso_pct)} &nbsp; Residual · ${signed(e.reacao.residual_pct)}</small>`:''}</div>
   </article>`).join('')||'<p class="annotation">Nenhum evento disponível nesta seleção.</p>';
  $('publicacoes').scrollTop=0;
 }
 $('tipoEvento').onchange=$('origemEvento').onchange=$('pesquisaEventos').oninput=atualizar;
 atualizar();
}
function dadosExtras(q){
 const book=q.livro,der=q.derivativos,sent=q.sentimento_extra||{},pos=Object.values(q.posicionamento||{});
 const bloco=(t,body)=>`<details><summary>${t}</summary>${body}</details>`;
 const avisos=[...lista(q.avisos_radar),...lista(sent.avisos)];
 const liquidez=book?bloco('Profundidade do livro',
  `<p class="soft">${esc(book.praca)} · ${stamp(book.instante)} · ${link(book.url,'Fonte')}</p>`+
  stats([['Compra',preco(book.bid)],['Venda',preco(book.ask)],['Spread',unit(book.spread_bps,' pb',4)],['Desequilíbrio',signed(book.desequilibrio_pct)],['Demanda',unit(book.demanda_usd,' USD')],['Oferta',unit(book.oferta_usd,' USD')],['Níveis de compra',fmt(book.niveis_bid)],['Níveis de venda',fmt(book.niveis_ask)]])):'';
 const dados=der?`<p class="soft">${esc(der.praca)} · ${esc(der.contrato)} · ${stamp(der.instante)} · ${link(der.url,'Fonte')}</p>`+
  stats([['Marca',preco(der.marca)],['Índice',preco(der.indice)],['Contratos abertos',fmt(der.contratos_abertos)],['Financiamento',signed(der.funding_relativo_pct,'%',6)],['Financ. previsto',signed(der.funding_previsto_pct,'%',6)]]):'';
 const medidas=pos.map(x=>`<div class="ref">${esc(x.medida)} · <b>${fmt(x.valor,6)}</b><small>${stamp(x.fim)} · ${link(x.url,'Fonte')}</small></div>`).join('');
 const extras=lista(sent.medidas).map(x=>`<div class="ref"><b>${esc(x.tipo)} · ${fmt(x.valor,6)} ${esc(x.unidade)}</b><p>${esc(x.fato)}</p><small>${dataPublica(x)} · ${link(x.url,x.origem)||esc(x.origem)}</small></div>`).join('');
 const diferenca=num(sent.diferenca_spot_pct)?`<p class="soft">Diferença entre preços à vista · ${signed(sent.diferenca_spot_pct,'%',4)}</p>`:'';
 const sinais=(sent.cobertura?`<p class="soft">${esc(sent.cobertura)}</p>`:'')+dados+medidas+extras+diferenca;
 const faixas=q.perfil_volume;
 const perfil=lista(faixas?.faixas_pct).map((n,i)=>`<div class="volumeBin"><span>${preco(faixas.inicio+faixas.largura*(i+.5))}</span>
   <progress value="${Number(n)||0}" max="100" aria-label="Participação do preço no volume"></progress><span>${unit(n,'%')}</span></div>`).reverse().join('');
 return (perfil?bloco('Perfil de volume',`<p class="soft">${esc(faixas.metodo)}</p>`+perfil):'')+
   liquidez+(sinais?bloco('Posicionamento e sentimento',sinais):'')+
   (avisos.length?bloco('Limitações dos dados · '+avisos.length,bullets(avisos)):'');
}
