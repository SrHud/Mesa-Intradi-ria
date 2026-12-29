// Radar de preços e gráficos. A seleção usa somente os dados da rodada aberta.
function barras(q){
 return (lista(q.serie_5m).length?q.serie_5m:lista(q.ohlcv_5m)).filter(x=>Array.isArray(x)&&x.length>=4&&x.slice(0,4).every(num)).slice(-21);
}
function curva(q){
 const p=barras(q).map(x=>x[3]);
 if(p.length<2)return '<span class="soft">—</span>';
 const min=Math.min(...p), max=Math.max(...p);
 const pontos=p.map((n,j)=>`${j*82/(p.length-1)},${max===min?14:25-(n-min)/(max-min)*22}`).join(' ');
 const tema=(!q.valido&&!q.somente_referencia)?'soft':cor(p.at(-1)-p[0]);
 return `<svg class="spark ${tema}" viewBox="0 0 82 28" role="img" aria-label="Fechamentos de ${p.length} velas de cinco minutos"><polyline pathLength="100" points="${pontos}" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
// As escalas de cada gráfico são calculadas exclusivamente a partir das barras fechadas.
function grafico(q){
 const serie=barras(q);
 if(serie.length<2)return '<div class="semGrafico">Dados insuficientes para desenhar o gráfico.</div>';
 const compact=matchMedia('(max-width:600px)').matches;
 const W=compact?355:680,H=compact?245:264;
 const largura=W-(compact?65:85),fim=Date.parse(q.fim_5m);
 const volumes=serie.map(b=>b[4]).filter(num),vol=Math.max(0,...volumes);
 const p1=Math.min(...serie.map(b=>b[2])),p2=Math.max(...serie.map(b=>b[1]));
 const margem=(p2-p1||p2/100||1)*.13;
 const min=p1-margem, max=p2+margem,base=vol?H-78:H-35;
 const dx=(largura-10)/serie.length;
 const x=i=>5+dx*(i+.5),y=n=>12+(max-n)/(max-min)*(base-12);
 const yy=n=>fmt(n,Math.max(2,Math.min(8,Math.ceil(-Math.log10((max-min)/4))+1)));
 const corPos='var(--compra)',corNeg='var(--venda)';
 const grid=Array.from({length:5},(_,i)=>{
  const n=min+i*(max-min)/4;
  return `<line x1="3" x2="${largura}" y1="${y(n)}" y2="${y(n)}" stroke="var(--line)"/><text x="${W-2}" y="${y(n)+4}" text-anchor="end">${yy(n)}</text>`;
 }).join('');
 const fimDe=i=>isNaN(fim)?'':stamp(new Date(fim-(serie.length-1-i)*300000).toISOString(),onlyTime);
 const marcas=Array.from(new Set(Array.from({length:compact?4:6},(_,j)=>Math.round((serie.length-1)*j/(compact?3:5)))));
 const tempos=marcas.map(i=>`<text x="${Math.max(17,x(i))}" y="${H-6}" text-anchor="middle">${fimDe(i)}</text>`).join('');
 const desenho=serie.map(([o,h,l,c,v],i)=>{
  const tinta=c>=o?corPos:corNeg;
  const volume=vol&&num(v)?`<rect x="${x(i)-dx*.33}" y="${H-30-v/vol*36}" width="${dx*.66}" height="${v/vol*36}" fill="${tinta}" opacity=".26"/>`:'';
  return volume+(modoGrafico==='velas'?`<g stroke="${tinta}" fill="${tinta}"><path d="M${x(i)} ${y(h)}V${y(l)}" stroke-width="1.45"/><rect x="${x(i)-dx*.28}" y="${Math.min(y(o),y(c))}" width="${dx*.56}" height="${Math.max(1,Math.abs(y(o)-y(c)))}" rx=".9"/></g>`:'');
 }).join('');
 const d=serie.map((b,i)=>`${i===0?'M':'L'}${x(i)} ${y(b[3])}`).join(' ');
 const linha=modoGrafico==='linha'?`<defs><linearGradient id="fundo" x2="0" y2="1"><stop stop-color="${corPos}" stop-opacity=".16"/><stop offset="1" stop-color="${corPos}" stop-opacity="0"/></linearGradient></defs>
   <path d="${d}V${base}H${x(0)}Z" fill="url(#fundo)"/><path class="traco" pathLength="100" d="${d}" fill="none" stroke="${corPos}" stroke-width="2.1" stroke-linejoin="round"/>`:'';
 const linhaRef=n=>`<line x1="0" y1="${y(n)}" y2="${y(n)}" x2="${largura}" stroke="var(--soft)" stroke-dasharray="3 4" stroke-opacity=".55"/>`;
 return `<div class="chart" id="chart" data-width="${W}" data-step="${dx}">
   <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Série de ${serie.length} velas de cinco minutos. Mínima ${preco(p1)} e máxima ${preco(p2)}.">
    ${grid}${linhaRef(serie.at(-1)[3])}${desenho}${linha}${tempos}
    <line id="cursor" x1="${x(serie.length-1)}" x2="${x(serie.length-1)}" y1="3" y2="${H-24}" stroke="var(--soft)" stroke-dasharray="2 4" opacity=".5"/>
   </svg>
   <input aria-label="Escolher vela de cinco minutos" id="vela" type="range" min="0" max="${serie.length-1}" step="1" value="${serie.length-1}">
  </div><div id="leitura" class="bar quoteData"></div>`;
}
function ligarGrafico(q){
 const area=$('chart'),controle=$('vela');
 if(!area)return;
 const serie=barras(q),passo=Number(area.dataset.step),w=Number(area.dataset.width);
 const fim=Date.parse(q.fim_5m);
 let atual=-1;
 function ler(i){
  if(i===atual||i<0||i>=serie.length)return;
  atual=i;
  const [o,h,l,c,v]=serie[i], xx=5+passo*(i+.5);
  $('cursor').setAttribute('x1',xx);$('cursor').setAttribute('x2',xx);
  const hora=isNaN(fim)?'Vela '+(i+1):stamp(new Date(fim-(serie.length-1-i)*300000).toISOString(),onlyTime);
  $('leitura').innerHTML=`<b>${hora}</b>${[['Abre',o],['Máx.',h],['Mín.',l],['Fecha',c],['Vol.',v]].filter(p=>num(p[1])).map(([l,n])=>`<span>${l} <b>${preco(n)}</b></span>`).join('')}`;
  controle.setAttribute('aria-valuetext',$('leitura').innerText);
  controle.value=i;
 }
 ler(serie.length-1);
 controle.oninput=()=>ler(Number(controle.value));
 const selecionar=e=>{
  const r=area.getBoundingClientRect(),xx=(e.clientX-r.left)*w/r.width;
  ler(Math.min(serie.length-1,Math.max(0,Math.floor((xx-5)/passo))));
 };
 area.onpointermove=e=>{if(e.pointerType==='mouse')selecionar(e)};
 area.onpointerdown=e=>{selecionar(e);controle.focus({preventScroll:true});e.preventDefault()};
}
// Agenda e posicionamento estão em fontes.js.
let ord='triagem', limiteLista=40, todos=[];
const ordens=[['triagem','Triagem'],['score','Anomalia'],['valor','Variação em 15 min'],['az','Símbolo']];
function radar(){
 if(!ativos(rodada).length){
  principal.innerHTML=primeiroUso();
  return;
 }
 const grupos=[['todos','Todos'],['validos','Elegíveis'],['selecionados','Selecionados'],['bloqueados','Bloqueados'],['referencias','Referências'],...Object.entries(classes)];
 const n=ativos(rodada).filter(q=>q.selecionado).length;
 principal.innerHTML=`${faixaV4(rodada)}<div class="row stampBar"><span>${propostas(rodada).length?'Triagem de '+stamp(rodada.inicio)+' BRT. Consulte o preço da decisão em Votação.':'Triagem inicial · '+n+' '+(n===1?'ativo selecionado':'ativos selecionados')+' para análise detalhada.'}</span>
   ${lista(rodada.eventos).length||Object.keys(rodada.status_fontes||{}).length?`<button id="irAgenda" class="textbtn">${ico('lista')}Agenda e fontes (${lista(rodada.eventos).length}) ${ico('frente')}</button>`:''}</div>
  <div class="layout radar">
   <section class="panel watch">
    <div class="row head"><h2>Radar de ativos <span class="count" id="totalAtivos"></span></h2>
     <label class="search">${ico('busca')}<input type="search" aria-label="Buscar ativo" id="busca" placeholder="Buscar ativo" value="${esc(filtro)}" maxlength="60"></label></div>
    <div class="row filters">
     <select id="classe" aria-label="Filtrar ativos">${grupos.map(([v,s])=>`<option value="${v}" ${seletor===v?'selected':''}>${s}</option>`).join('')}</select>
     <label>Ordenar por <select id="ordem" aria-label="Ordenar ativos">${ordens.map(([v,s])=>`<option value="${v}" ${ord===v?'selected':''}>${s}</option>`).join('')}</select></label>
    </div>
    <div class="watchCols instrument"><span>Ativo</span><span>Trajetória</span><span>Preço</span><span>15 min</span></div>
    <div id="ativos" class="watchList"></div>
    <div class="key bar"><span><i class="dot"></i>Elegível</span><span><i class="dot exception"></i>Bloqueado</span><span><i class="dot reference"></i>Referência</span></div>
   </section>
   <section id="ativo" class="panel pad"></section>
  </div>${eventos()}`;
 $('busca').oninput=e=>{filtro=e.target.value;resetLista()};
 $('classe').onchange=e=>{seletor=e.target.value;resetLista()};
 $('ordem').onchange=e=>{ord=e.target.value;resetLista()};
 preencherLista();
 ligarEventos();
}
function resetLista(){limiteLista=40;$('ativos').scrollTop=0;preencherLista()}
function preencherLista(){
 const f=filtro.toLowerCase().trim();
 const grupo=q=>q.somente_referencia?'referencias':q.valido?'validos':'bloqueados';
 const peso=q=>q.somente_referencia?1:q.valido?0:2;
 todos=ativos(rodada).filter(q=>
  (seletor==='todos'||seletor===q.classe||seletor===grupo(q)||(seletor==='selecionados'&&q.selecionado))&&
  (q.simbolo+' '+q.instrumento+' '+q.fase).toLowerCase().includes(f)
 ).sort((a,b)=>ord==='az'?a.simbolo.localeCompare(b.simbolo):peso(a)-peso(b)||
    (ord==='triagem'?Number(!!b.selecionado)-Number(!!a.selecionado)||(a.leitura?.posicao_final??1e6)-(b.leitura?.posicao_final??1e6)||(b.leitura?.pontos??b.score??-1)-(a.leitura?.pontos??a.score??-1):ord==='valor'?(b.variacao_15m_pct??-1e9)-(a.variacao_15m_pct??-1e9):(b.score??-1)-(a.score??-1)));
 $('totalAtivos').textContent=todos.length;
 $('ativos').innerHTML=todos.slice(0,limiteLista).map((q,i)=>`<button class="instrument asset" data-ativo="${i}" aria-label="${esc(q.simbolo+' · '+(q.somente_referencia?'Referência':q.valido?'Elegível':'Bloqueado'))}">
    <span class="assetName"><i class="dot ${q.somente_referencia?'reference':q.valido?'':'exception'}"></i><strong>${esc(q.simbolo)}</strong><small>${esc(classes[q.classe]||q.classe)}</small></span>
    <span>${curva(q)}</span><span class="nums">${preco(q.preco)}<small>${esc(q.moeda)}</small></span>
    <span class="nums ${cor(q.variacao_15m_pct)}">${signed(q.variacao_15m_pct)}</span></button>`).join('')+
    (todos.length>limiteLista?'<button class="load" id="mais">Mostrar mais ativos</button>':'')+
    (todos.length?'':'<div class="pad"><p>Nenhum ativo corresponde ao filtro.</p><button class="textbtn" id="limpar">Limpar filtros</button></div>');
 if($('mais'))$('mais').onclick=()=>{const n=limiteLista;limiteLista+=40;preencherLista();document.querySelector('[data-ativo="'+n+'"]')?.focus()};
 if($('limpar'))$('limpar').onclick=()=>{filtro='';seletor='todos';radar();$('busca').focus()};
 const pos=todos.slice(0,limiteLista).findIndex(d=>d.simbolo===ativo);
 detalharAtivo(pos>=0?pos:0);
 for(const botao of document.querySelectorAll('[data-ativo]'))botao.onclick=()=>{detalharAtivo(+botao.dataset.ativo);atualizarSeNecessario('ativo')};
}
function detalharAtivo(i){
 const q=todos[i];
 for(const b of document.querySelectorAll('[data-ativo]'))b.setAttribute('aria-pressed',String(+b.dataset.ativo===i));
 if(!q){$('ativo').innerHTML='<div class="empty"><h2>Selecione um ativo</h2><p>Altere os filtros para consultar os gráficos.</p></div>';return}
 ativo=q.simbolo;
 const frames=['1m','5m','15m','1h','4h','1d'];
 const periodos=q.tempos&&Object.keys(q.tempos).length?`<div class="periodos">${frames.map(k=>{
  const d=q.tempos[k]||{};
  return `<div><small>${k}</small><strong class="${cor(d.variacao_pct)}">${signed(d.variacao_pct)}</strong><small>${esc(d.tendencia||'—')}</small></div>`;
 }).join('')}</div>`:'';
 const titulo=q.somente_referencia?'Referência':q.valido?q.selecionado?'Selecionado':'Elegível':'Bloqueado';
 const dados=stats([['Anomalia',barras(q).length?unit(q.score,'/100',1):'—'],['Volume relativo',unit(q.volume_relativo,'×')],['Mesmo horário',unit(q.volume_horario,'×')],['ATR · 14',preco(q.atr_14)],['VWAP',preco(q.vwap)],['Maior volume¹',preco(q.perfil_volume?.poc)],['Força relativa',signed(q.forca_relativa,' p.p.')],['Referência',q.benchmark||'—']]);
 const periodo=q.tempos&&Object.keys(q.tempos).length?`<details><summary>Períodos e cobertura</summary>
  ${frames.map(k=>{const d=q.tempos[k];return d?`<div class="ref"><b>${k} · ${fmt(d.n)} barras</b><p>Fechamento ${preco(d.fechamento)} · Mín. ${preco(d.minimo)} · Máx. ${preco(d.maximo)} · ATR ${preco(d.atr_14)}</p><small>${stamp(d.fim)}</small></div>`:''}).join('')}</details>`:'';
 $('ativo').innerHTML=`<div class="row start"><div><div class="bar"><h2 class="instrumento">${esc(q.simbolo)}</h2>${pill(titulo,q.somente_referencia?'info':q.valido?'good':'warn')}</div>
 <small>${esc(q.instrumento||classes[q.classe])} · ${esc(q.fonte||'Fonte indisponível')}</small></div>
 <div class="right"><strong class="bigprice">${preco(q.preco)} <small>${esc(q.moeda)}</small></strong>
 <small class="${cor(q.variacao_15m_pct)}">${signed(q.variacao_15m_pct)} em 15 min</small></div></div>
 ${q.motivo||q.erro?`<p class="notice">${esc(q.motivo||q.erro)}</p>`:''}
 <div class="row tools"><span class="bar"><b>5 min</b> <span class="soft">· ${barras(q).length} velas fechadas</span></span>
 ${barras(q).length>1?`<div class="segment">${['velas','linha'].map((g,index)=>`<button title="${index?'Linha':'Velas'}" aria-label="${index?'Linha':'Velas'}" data-estilo="${g}" ${visto(g,modoGrafico)}>${ico(g)}</button>`).join('')}</div>`:''}</div>
 ${grafico(q)}
 ${periodos}
 <div class="row tags"><div class="bar">${q.fase?pill(q.fase,'info'):''}${q.regime?pill(q.regime):''}</div><small>Idade na coleta · ${idade(q.idade_s)}</small></div>
 ${dados}<div class="soft annotation">¹ Preço aproximado da maior concentração de volume. ${q.amostra_horario?'Comparação por horário com '+fmt(q.amostra_horario)+' sessões disponíveis.':'Sem base suficiente para comparar o volume por horário.'}</div>
 ${q.aviso?`<p class="soft annotation">${esc(q.aviso)}</p>`:''}
 ${detalheV4(q,rodada)}${alcance(q)}${periodo}${dadosExtras(q)}
 <div class="row origin"><span>Preço de ${stamp(q.instante)}</span>${link(q.url,'Consultar fonte')}</div>`;
 ligarGrafico(q);
 for(const b of document.querySelectorAll('[data-estilo]'))b.onclick=()=>{
  modoGrafico=b.dataset.estilo;detalharAtivo(i);document.querySelector('[data-estilo][aria-pressed="true"]').focus({preventScroll:true});
 };
}
