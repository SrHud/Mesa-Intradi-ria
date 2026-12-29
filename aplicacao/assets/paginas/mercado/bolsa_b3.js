// A seleção e os filtros pertencem à tela. As preferências são salvas apenas por ação do usuário.
let filtroBolsa = '', grupoBolsa = 'todos', ordemBolsa = 'nome', papelBolsa = '';
let universoAtualBolsa = null, seguidosBolsa = new Set(), cargaBolsa = null, estadoListaBolsa = 'inicial', avisoListaBolsa = '';
const valorBolsa = n => num(n) ? `R$ ${fmt(n, 2)}` : '—';
function dataBolsa(dia) {
  return /^\d{4}-\d\d-\d\d$/.test(dia || '') ? dia.split('-').reverse().join('/') : '—';
}
async function preferenciaBolsa(pedido) {
  if (!online || estadoListaBolsa === 'ocupado') return;
  estadoListaBolsa = 'ocupado';
  avisoListaBolsa = '';
  if (pagina === 'b3') {
    const b = $('b3-seguir'); if (b) b.disabled = true;
  }
  try {
    const op = {headers:{'X-Mesa':token},cache:'no-store'};
    if (pedido) {
      op.method = 'POST';
      op.headers['Content-Type'] = 'application/json';
      op.body = JSON.stringify(pedido);
    }
    const resposta = await fetch('/b3/acompanhadas', op);
    if (!resposta.ok) throw Error();
    const dados = await resposta.json();
    if (!Array.isArray(dados.simbolos)) throw Error();
    seguidosBolsa = new Set(dados.simbolos);
    universoAtualBolsa = Array.isArray(dados.disponiveis) ? new Set(dados.disponiveis) : null;
    estadoListaBolsa = 'pronto';
  } catch {
    estadoListaBolsa = 'erro';
    avisoListaBolsa = 'Não foi possível acessar sua lista de acompanhamento.';
  }
  if (pagina === 'b3' && cargaBolsa && $('b3-tabela')) atualizarBolsa();
}
function eventosBolsa(r, origem) {
  const vistos = new Set(), listaBr = [];
  for (const foto of [r, origem]) {
    for (const e of lista(foto?.eventos)) {
      const s = String(e.simbolo || '');
      if (e.pais !== 'BR' && !s.endsWith('.SA') && !['BCB','CVM','IBGE','Focus','Agência Brasil','Money Times'].includes(e.fonte)) continue;
      const chave = `${e.fonte}|${e.id || e.url || ''}|${e.titulo}|${e.agendado_em || e.referencia || ''}`;
      if (vistos.has(chave)) continue;
      vistos.add(chave);
      listaBr.push(e);
    }
  }
  return listaBr;
}
function mostrarEventoBolsa(e) {
  const momento = e.agenda && e.agendado_em ? stamp(e.agendado_em)+' BRT' :
    e.instante ? stamp(e.instante)+' BRT' : e.referencia || 'Data de publicação indisponível';
  return `<li><small>${esc(e.categoria_documento || e.fonte || 'Fonte')} · ${esc(momento)}</small><strong>${esc(e.titulo)}</strong>${link(e.url, e.fonte || 'Abrir fonte')}</li>`;
}
function quadroEventosBolsa(eventos, foto, pareado) {
  const corte = Date.parse(foto?.inicio), agenda = eventos.filter(e=> e.agenda && Date.parse(e.agendado_em) >= corte)
    .sort((a,b)=>Date.parse(a.agendado_em)-Date.parse(b.agendado_em));
  const relacionados = eventos.filter(e=>e.fonte === 'CVM');
  const noticias = eventos.filter(e=>!e.agenda && e.fonte !== 'CVM').sort((a,b)=>(Date.parse(b.instante)||0)-(Date.parse(a.instante)||0));
  const porDoc = new Map();
  for (const e of relacionados) {
    const chave = e.fato_id || e.url || e.id;
    if (!porDoc.has(chave)) porDoc.set(chave, e);
  }
  const docs = [...porDoc.values()].sort((a,b)=>String(b.instante||b.referencia||'').localeCompare(String(a.instante||a.referencia||'')));
  const status = foto?.status_fontes?.['CVM · acompanhamento B3'] || pareado?.status_fontes?.['CVM · acompanhamento B3'];
  const coluna=(titulo,dados,vazio,sub='')=>`<section class="panel pad"><h2>${esc(titulo)}</h2>${sub?`<p class="soft">${esc(sub)}</p>`:''}${dados.length?`<ul class="b3-noticias">${dados.slice(0,4).map(mostrarEventoBolsa).join('')}</ul>`:`<p class="soft">${esc(vazio)}</p>`}</section>`;
  return `<div class="b3-fontes">${coluna('Documentos de companhias',docs,'Nenhum documento vinculado neste registro.',status || '')}${coluna('Agenda brasileira',agenda,'Nenhuma divulgação futura com horário confirmado neste registro.')}${coluna('Notícias e contexto',noticias,'Nenhuma notícia brasileira registrada nesta rodada.')}</div>`;
}
function linhaBolsa(x, dia) {
  const variacaoPregao = x.diaPreco === dia ? x.variacaoDiaPct : null;
  return `<tr class="${x.simbolo===papelBolsa?'b3-ativa':''}"><th scope="row"><button type="button" data-b3-papel="${esc(x.simbolo)}" aria-pressed="${x.simbolo===papelBolsa}">${seguidosBolsa.has(x.simbolo)?'<span aria-label="Acompanhado">★</span> ':''}${esc(x.ticker)}</button></th><td>${valorBolsa(x.preco)}</td><td class="${cor(variacaoPregao)}">${signed(variacaoPregao)}</td><td class="${cor(x.variacao15mPct)}">${signed(x.variacao15mPct)}</td><td>${x.elegivel?pill('Elegível','pos'):x.sessao==='fora'?'Fora da sessão':'Bloqueado'}</td></tr>`;
}
function detalheBolsa(x, foto, eventos, r) {
  if (!x) return '<h2>Detalhe do papel</h2><p class="soft">Selecione um ticker na tabela para conferir a leitura.</p>';
  const dicas = [];
  if (num(x.variacaoDiaPct)) dicas.push(`Em ${dataBolsa(x.diaPreco)}, a variação ante o fechamento anterior registrado foi de ${signed(x.variacaoDiaPct)}.`);
  if (x.elegivel && num(x.forca15mPp)) dicas.push(`Retorno em 15 minutos ${x.forca15mPp>=0?'acima':'abaixo'} de BOVA11 em ${fmt(Math.abs(x.forca15mPp))} p.p.`);
  const relacionados=eventos.filter(e=>e.simbolo===x.simbolo || lista(e.tickers_relacionados).includes(x.simbolo));
  const sinais=[...new Map(relacionados.map(e=>[e.fato_id || e.id || e.url,e])).values()];
  const tesesPapel=teses(r).filter(p=>p.simbolo===x.simbolo), leituras=votantes.filter(a=>r?.diagnosticos?.[a]?.[x.simbolo]).length;
  const acompanhado=seguidosBolsa.has(x.simbolo);
  const cadastroVencido=universoAtualBolsa && !universoAtualBolsa.has(x.simbolo) && !acompanhado;
  const acompanhar=cadastroVencido?'<small>Fora do cadastro atual</small>':online?`<button id="b3-seguir" class="btn borda" aria-pressed="${acompanhado}" ${estadoListaBolsa!=='pronto'?'disabled':''}>${acompanhado?'★ Acompanhando':'☆ Acompanhar'}</button>`:'';
  return `<div class="b3-titulo"><div><small>${esc(x.fonte || 'Fonte indisponível')}</small><h2>${esc(x.ticker)}</h2></div>${acompanhar}</div>
    <div class="b3-preco">${valorBolsa(x.preco)}</div><p class="soft">Último preço registrado · ${stamp(x.instante)} BRT</p>
    <p class="b3-motivo">${esc(x.motivo || (x.elegivel?'Papel elegível na triagem.':'Dados insuficientes na triagem.'))}</p>
    ${stats([['Volume relativo',unit(x.volumeRelativo,'×')],['Força × BOVA11 · 15 min',signed(x.forca15mPp,' p.p.')],['Spread observado',unit(x.spreadPb,' pb')],['Idade do preço no corte',idade(x.idadeS)]])}
    ${dicas.length?`<p class="soft">${esc(dicas.join(' '))}</p>`:''}
    <details><summary>Oferta e evidências</summary>${stats([['Compra (bid)',valorBolsa(x.bid)],['Venda (ask)',valorBolsa(x.ask)],['Fonte da oferta',x.fonteOferta||'—'],['Hora da oferta',stamp(x.ofertaEm)],['Última vela de 5 min',stamp(x.fim5m)],['Origem do preço',x.fonte||'—']])}${link(foto?.mercado?.[x.simbolo]?.url,'Fonte da cotação')}</details>
    <h3>Análise dos agentes</h3><p class="soft">${r?.modo==='simulacao'?`${leituras} de 6 analistas registraram leitura deste papel. ${tesesPapel.length===1?'1 proposta':tesesPapel.length+' propostas'} nesta rodada.`:'Coleta de mercado. Os pareceres aparecem na simulação.'}</p>
    ${tesesPapel.map(p=>`<p><b>${esc(nome(p.autor,1))}</b> · ${esc(p.lado)} · ${placar(p)}/5 votos favoráveis</p>`).join('')}
    ${tesesPapel.length?'<button id="b3-votos" class="textbtn">Conferir votos e motivos</button>':''}
    ${sinais.length?`<h3>Divulgações sobre ${esc(x.ticker)}</h3><ul class="b3-noticias">${sinais.slice(0,4).map(mostrarEventoBolsa).join('')}</ul>`:''}`;
}
function atualizarBolsa() {
  const {dados,eventos,rodada:r} = cargaBolsa;
  const {linhas,retrato} = dados;
  const busca = filtroBolsa.toUpperCase().trim();
  const admitida = x=>grupoBolsa==='todos' || (grupoBolsa==='lista'?seguidosBolsa.has(x.simbolo):x.elegivel);
  const visiveis=linhas.filter(x=>admitida(x) && x.simbolo.includes(busca));
  const campo={dia:'variacaoDiaPct',queda:'variacaoDiaPct',volume:'volumeRelativo',relativa:'forca15mPp'}[ordemBolsa];
  visiveis.sort((a,b)=>{
    if(campo){
      const medida=x=>campo==='variacaoDiaPct' && x.diaPreco!==dados.resumo.dia ? null : x[campo];
      const av=medida(a),bv=medida(b);
      if(num(av)!==num(bv))return num(av)?-1:1;
      if(num(av)&&av!==bv)return ordemBolsa==='queda'?av-bv:bv-av;
    }
    return a.ticker.localeCompare(b.ticker);
  });
  const atual=visiveis.find(x=>x.simbolo===papelBolsa) || visiveis[0];
  papelBolsa=atual?.simbolo || '';
  $('b3-tabela').innerHTML=visiveis.map(x=>linhaBolsa(x,dados.resumo.dia)).join('');
  $('b3-quantidade').textContent=`${visiveis.length} de ${linhas.length} papéis`;
  $('b3-vazio').hidden=visiveis.length>0;
  $('b3-vazio').textContent=grupoBolsa==='lista'?'Nenhum papel acompanhado corresponde a este recorte.':'Nenhum ticker corresponde aos filtros.';
  const ausentes=grupoBolsa==='lista'?[...seguidosBolsa].filter(s=>!linhas.some(x=>x.simbolo===s)):[];
  $('b3-lista-info').innerHTML=avisoListaBolsa?esc(avisoListaBolsa):ausentes.length?
    'Acompanhados fora deste recorte · '+ausentes.map(s=>`<button type="button" class="textbtn" data-b3-remover="${esc(s)}">Remover ${esc(s.replace(/\.SA$/,''))}</button>`).join(' '):'';
  $('b3-lista-info').onclick=e=>{const b=e.target.closest('[data-b3-remover]');if(b)preferenciaBolsa({simbolo:b.dataset.b3Remover,acompanhar:false});};
  $('b3-reler').hidden=estadoListaBolsa!=='erro';
  $('b3-detalhe').innerHTML=detalheBolsa(atual,retrato,eventos,r);
  if($('b3-seguir')) $('b3-seguir').onclick=()=>preferenciaBolsa({simbolo:atual.simbolo,acompanhar:!seguidosBolsa.has(atual.simbolo)});
  if($('b3-votos')) $('b3-votos').onclick=()=>mudar('mesa');
}
function painelB3() {
  if(!rodada){principal.innerHTML=box('Bolsa brasileira','Use Coletar sem IA para registrar os papéis brasileiros. A coleta ampla cobre o universo configurado.','b3');return;}
  const dados=calcularB3(rodada,rodadas), f=dados.retrato, s=dados.resumo;
  const eventos=eventosBolsa(rodada,f);
  cargaBolsa={dados,eventos,rodada};
  const origem=isDemo(rodada)?'Demonstração · preços fictícios':dados.origemVinculada?'Coleta de origem': 'Rodada selecionada';
  const preco = dados.referencia;
  const tile=(a,b,c)=>`<div><dt>${esc(a)}</dt><dd>${esc(b)}</dd><small>${esc(c)}</small></div>`;
  principal.innerHTML=`<div class="b3-pagina"><header class="b3-cab"><div><h2>Radar da B3</h2><p class="soft">${origem} · ${stamp(f?.inicio)} BRT</p></div><div class="b3-ref"><small>BOVA11 · Referência</small><b>${valorBolsa(preco?.preco)}</b><small>${preco?.instante?stamp(preco.instante)+' BRT':'Sem preço no registro'}</small></div></header>
    ${dados.origemAusente?'<p class="b3-motivo">A coleta de origem não está no histórico carregado. Esta tela mostra apenas os papéis disponíveis na simulação.</p>':''}
    <dl class="b3-faixa">${tile('Papéis no radar',s.total,`${s.comPreco} com preço registrado`)}${tile('Elegíveis no corte',s.elegiveis,`${s.finalistas} finalistas no retrato`)}${tile('Em alta / em queda',`${s.altas} / ${s.baixas}`,`${s.estaveis} estáveis · ${s.comparaveis} comparáveis${s.dia?' · '+dataBolsa(s.dia):''}`)}${tile('Com oferta bilateral',s.comOferta,'Compra e venda verificáveis')}</dl>
    ${destaquesBolsa(dados)}<div class="b3-corpo"><section class="panel pad b3-papeis"><div class="b3-titulo"><h2>Ações e outros papéis</h2><small id="b3-quantidade"></small></div>
    <div class="b3-filtros"><label>Buscar ticker<input id="b3-busca" type="search" placeholder="PETR4, VALE3…" value="${esc(filtroBolsa)}"></label><label>Exibir<select id="b3-grupo"><option value="todos">Todos os papéis</option>${online?'<option value="lista">Minha lista</option>':''}<option value="elegiveis">Elegíveis</option></select></label><label>Ordenar<select id="b3-ordem"><option value="nome">Ticker A–Z</option><option value="dia">Maiores altas no pregão</option><option value="queda">Maiores quedas no pregão</option><option value="volume">Volume relativo</option><option value="relativa">Força × BOVA11 em 15 min</option></select></label></div>
    <div class="b3-rol"><table><thead><tr><th scope="col">Ticker</th><th scope="col">Último preço</th><th scope="col">Pregão¹</th><th scope="col">15 min</th><th scope="col">Triagem</th></tr></thead><tbody id="b3-tabela"></tbody></table></div><p id="b3-vazio" class="soft"></p>
    <p class="annotation">¹ Variação do último preço ante o fechamento anterior informado pela fonte. Consulte a data do negócio no detalhe do ticker.</p><span id="b3-lista-info" aria-live="polite"></span><button type="button" id="b3-reler" class="textbtn" hidden>Recarregar minha lista</button></section>
    <section class="panel pad" id="b3-detalhe" aria-label="Detalhe do ticker"></section></div><section><h2 class="b3-eventos-titulo">Agenda e divulgações</h2>${dados.origemVinculada?'<p class="soft">Eventos registrados na coleta de origem e na simulação selecionada.</p>':''}</section>${quadroEventosBolsa(eventos,rodada,f)}${quadroPesquisaBolsa(rodada,rodadas)}</div>`;
  $('b3-grupo').value=grupoBolsa; $('b3-ordem').value=ordemBolsa;
  $('b3-busca').oninput=e=>{filtroBolsa=e.target.value;atualizarBolsa();};
  $('b3-grupo').onchange=e=>{grupoBolsa=e.target.value;atualizarBolsa();};
  $('b3-ordem').onchange=e=>{ordemBolsa=e.target.value;atualizarBolsa();};
  $('b3-tabela').onclick=e=>{const b=e.target.closest('[data-b3-papel]');if(b){papelBolsa=b.dataset.b3Papel;atualizarBolsa();$('b3-tabela').querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});}};
  for (const botao of principal.querySelectorAll('[data-b3-destaque]')) botao.onclick=()=>{
    filtroBolsa=''; grupoBolsa='todos'; papelBolsa=botao.dataset.b3Destaque;
    $('b3-busca').value=''; $('b3-grupo').value='todos'; atualizarBolsa();
    $('b3-detalhe').scrollIntoView({block:'nearest'});
  };
  $('b3-reler').onclick=()=>preferenciaBolsa();
  atualizarBolsa();
  if(online && estadoListaBolsa!=='ocupado') preferenciaBolsa();
}
function destaquesBolsa(dados) {
  const atuais=dados.linhas.filter(x=>x.diaPreco && x.diaPreco===dados.resumo.dia);
  const lider=(campo,aceita,inverter=false)=> {
    const lista=atuais.filter(x=>num(x[campo]) && aceita(x[campo],x));
    if(!lista.length)return null;
    return lista.reduce((a,b)=>(inverter?b[campo]<a[campo]:b[campo]>a[campo])?b:a);
  };
  const criterios=[
    ['Maior alta no pregão','variacaoDiaPct',lider('variacaoDiaPct',v=>v>0),n=>signed(n)],
    ['Maior queda no pregão','variacaoDiaPct',lider('variacaoDiaPct',v=>v<0,true),n=>signed(n)],
    ['Maior volume relativo','volumeRelativo',lider('volumeRelativo',(v,x)=>v>1 && x.elegivel),n=>unit(n,'×')],
  ];
  const comDado=criterios.filter(x=>x[2]);
  if(!comDado.length)return '';
  return `<section class="b3-destaques" aria-label="Movimentos para investigar">${comDado.map(([label,campo,x,formato])=>
    `<button type="button" class="panel" data-b3-destaque="${esc(x.simbolo)}"><small>${esc(label)}</small><b>${esc(x.ticker)} <span class="${campo==='volumeRelativo'?'':cor(x[campo])}">${formato(x[campo])}</span></b></button>`).join('')}</section>`;
}
function quadroPesquisaBolsa(rodada, historico) {
  const v=resultadoPesquisaB3(rodada,historico);
  const grupos=[['Aprovadas pela mesa',v.aprovadas],['Rejeitadas · hipótese de pesquisa',v.rejeitadas]];
  return `<section class="panel pad b3-pesquisa"><h2>Resultado simulado na B3</h2>
    <p class="soft">Estudos liquidados até o corte da rodada, com custos simulados. Cada R representa o risco planejado da operação.</p>
    <table><thead><tr><th>Grupo</th><th>Liquidadas</th><th>Positivas</th><th>Retorno médio</th></tr></thead><tbody>${grupos.map(([titulo,d])=>
      `<tr><th scope="row">${esc(titulo)}</th><td>${fmt(d.liquidadas,0)}</td><td>${unit(d.taxaPositivasPct,'%')}</td><td>${signed(d.mediaR,' R')}</td></tr>`).join('')}</tbody></table>
    <p class="annotation">${v.aprovadas.liquidadas+v.rejeitadas.liquidadas===0?'Ainda não há desfechos para estimar retorno neste recorte. ':''}O cálculo usa as simulações entre os últimos 40 registros disponíveis.</p></section>`;
}
