// Entrada da visão geral. As abas de pesquisa também usam os módulos mesa6 e mesa7.

let tab5='planos',foco5='',lado5='compra',ordem5='fila';
const botoes5=[['planos','Triagem','lista'],['mapa','Entre mercados','mundo'],['sinais','Catalisadores','sinal'],['evolucao','Aprendizado','treino']];
const soma5=(itens,chave)=>itens.reduce((a,d)=>a+(d.cobertura_1m?.[chave]||0),0);
const titulo5=(ti,ajuda='')=>`<div class="h5"><h2>${esc(ti)}</h2>${ajuda?`<p>${esc(ajuda)}</p>`:''}</div>`;
const seg5=(acoes,atual,attr)=>`<div class="seg5">${acoes.map(([ch,n,ic])=>`<button ${attr}="${esc(ch)}" ${visto(ch,atual)}>${ic?ico(ic):''}${esc(n)}</button>`).join('')}</div>`;
const maxmin5=x=>Math.max(0,Math.min(100,x));
function indicador5(nome,valor,detalhe,percent,icone,cl,attr){
 const ratio=num(percent)?maxmin5(percent):null;
 return `<button class="indic5 ${cl}" ${attr}><span class="iLabel">${ico(icone)}${esc(nome)}${ico('frente')}</span>
 <strong>${esc(valor)}</strong><small>${esc(detalhe)}</small>${ratio==null?'':`<span class="rail5"><i style="--v:${ratio}%"></i></span>`}</button>`
}
function faixa5(r,qs){
 const eventos=lista(r.eventos),ok=qs.filter(q=>q.plano5?.estado==='Investigar').length,n=qs.filter(q=>q.plano5).length;
 const a=soma5(qs,'analogos'), b=soma5(qs,'completos'),social=r.social?.cobertura;
 const falhas=Object.values(r.status_fontes||{}).filter(s=>v4cor(s)==='err').length;
 const docs=eventos.filter(e=>!e.agenda&&!e.pista&&qs.some(q=>q.simbolo===e.simbolo)).length;
 const rel=lista(r.contexto?.relacoes5),fortes=rel.filter(i=>num(i.r)&&Math.abs(i.r)>=.8);
 return `<div class="faixa5">
 ${indicador5('Espaço para investigar',n?ok+' / '+n:'—',n?(n-ok)+' apenas em observação':'Sem cálculo nesta versão',n?100*ok/n:null,'radar','mint','data-tab5="planos"')}
 ${indicador5('Cobertura de 1 min',a?unit(100*b/a,'%',2):'—',a?`${fmt(b,0)} de ${fmt(a,0)} casos completos`:'Sem análogos medidos',a?100*b/a:null,'velas','blue','data-tab5="evolucao"')}
 ${indicador5('Relações fortes',rel.length?String(fortes.length):'—',rel.length?`${rel.length} pares avaliados · |r| ≥ 0,80`:'Sem janela em comum',rel.length?100*fortes.length/rel.length:null,'mundo','violet','data-tab5="mapa"')}
 ${indicador5('Agenda e notícias',fmt(eventos.length,0),`${docs} documentos diretos · ${falhas} falhas`,null,'noticia','amber','data-tab5="sinais"')}
 </div>`
}
function central5(){
 const r=rodada;
 if(!r){principal.innerHTML=primeiroUso();return}
 const qs=ativos(r).filter(q=>q.selecionado).sort((a,b)=>(a.leitura?.posicao_final||99)-(b.leitura?.posicao_final||99));
 principal.innerHTML=novo6(r)?topo6(r,qs)+'<div id="v5content" class="enter5"></div>':faixa5(r,qs)+`<div class="sub5">${seg5(botoes5,tab5,'data-tab5')}
 <span class="stamp5">${ico('tempo')} Foto de ${stamp(r.inicio,onlyTime)} · ${String(r.versao||'').startsWith('4.')?'Importada da V4':'Janela '+fmt(r.politica?.janela_min??30)+' min'}</span></div><div id="v5content" class="enter5"></div>`;
 const alvo=$('v5content');
 if(tab5==='central7'&&novo6(r))central7(alvo,r);
 else if(tab5==='banco7'&&novo6(r))banco7(alvo,r);
 else if(tab5==='metodos7'&&novo6(r))metodos7(alvo,r);
 else if(tab5==='fila6'&&novo6(r))fila6(alvo,r);
 else if(tab5==='criterios6'&&novo6(r))criterios6(alvo,r);
 else if(tab5==='prof6'&&novo6(r))prof6(alvo,r);
 else if(tab5==='mapa')mapa5(alvo,r);
 else if(tab5==='sinais')sinais5(alvo,r);
 else if(tab5==='evolucao')evolucao5(alvo,r,qs);
 else triagem5(alvo,r,qs);
}
function linha5(x){
 const p=x.plano5,c=x.cobertura_1m;
 const estado=p?.estado||'Sem plano';
 return `<button class="tRow5" data-foco5="${esc(x.simbolo)}" ${visto(x.simbolo,foco5)}>
 <span class="symbol5"><b>${esc(x.simbolo)}</b><small>${esc(classes[x.classe]||x.classe)}</small></span>
 <span class="line5">${curva(x)}</span>
 <span class="price5"><b>${preco(x.preco)}</b><small class="${cor(x.variacao_15m_pct)}">${signed(x.variacao_15m_pct)}</small></span>
 <span class="atr5 ${p?.piso_atr>p?.limite_atr?'caution5':''}">${unit(p?.piso_atr,'×')}</span>
 <span class="data5">${num(c?.completos)?`${c.completos}<small> / ${fmt(c.analogos,0)}</small>`:'—'}</span>
 <span class="status5 ${estado==='Investigar'?'up5':''}">${esc(estado)}</span></button>`
}
function triagem5(el,r,qs){
 if(!qs.length){el.innerHTML=box('Sem finalistas para comparar','Consulte o Radar para verificar os preços, o horário e as razões de bloqueio de cada ativo.')+`<button class="textbtn" data-abrir-aba="radar">Abrir radar ${ico('frente')}</button>`;return}
 if(ordem5==='espaco')qs.sort((a,b)=>(a.plano5?.piso_atr??1e6)-(b.plano5?.piso_atr??1e6));
 if(ordem5==='base')qs.sort((a,b)=>(b.cobertura_1m?.completos||0)-(a.cobertura_1m?.completos||0));
 const d=qs.find(x=>x.simbolo===foco5)||qs[0];foco5=d.simbolo;
 el.innerHTML=`<div class="split5"><section class="panel grid5"><div class="head5"><div><h2>Finalistas <span class="count">${qs.length}</span></h2><small>Preço e variação em 15 min</small></div>
 <select aria-label="Ordenar finalistas" id="order5">${[['fila','Ordem da triagem'],['espaco','Menor piso em ATR'],['base','Mais casos completos']].map(([v,s])=>`<option ${v===ordem5?'selected':''} value="${v}">${s}</option>`).join('')}</select></div>
 <div class="tRow5 tLegend5"><span>Ativo</span><span class="line5">Tendência</span><span>Preço</span><span class="atr5">Piso / ATR</span><span class="data5">Casos 1 min</span><span>Triagem</span></div>
 ${qs.map(linha5).join('')}
 <div class="below5"><span>O piso em ATR considera apenas o custo e o retorno mínimo.</span><button class="textbtn" data-abrir-aba="radar">Radar ${ico('frente')}</button></div></section><section class="panel" id="plano5"></section></div>
 <div class="tail5">${resumoEquipe5(r)}${proximos5(r)}</div>`;
 $('order5').onchange=e=>{ordem5=e.target.value;triagem5(el,r,qs);$('order5').focus({preventScroll:true})};
 plano5(d,r);
}
function plano5(d,r){
 const pl=d.plano5,p=pl?.[lado5],c=d.cobertura_1m;
 const alvo=$('plano5'),t=pl?.prazo_min;
 const esp=p?.espaco_pct,nec=p?.necessario_pct;
 const frac=num(esp)&&nec>0?100*esp/nec:null;
 const preco5=x=>num(x)?preco(x):'—';
 const valor=num(frac)?unit(Math.min(frac,999),'%',1):'—';
 const leituras=Object.entries(r.diagnosticos||{}).filter(([k,v])=>v[d.simbolo]);
 const hist=leituras.length?`<details class="deb5" open><summary>${leituras.length} leituras individuais</summary>${leituras.map(([k,v])=>`<p><b>${esc(nome(k,1))} · ${esc(v[d.simbolo].leitura)}</b><br>${esc(v[d.simbolo].fundamento)}</p>`).join('')}</details>`:'';
 alvo.innerHTML=`<div class="head5"><div><span class="kicker5">Estrutura · ${esc(d.moeda||'')} </span><h2>${esc(d.simbolo)}</h2></div>
 ${seg5([['compra','Compra'],['venda','Venda']],lado5,'data-lado5')}</div>
 ${!p?'<p class="msg5">Registro anterior ao cálculo de viabilidade da V5. Os valores originais foram preservados.</p>':`
 <div class="gauge5">
 <svg viewBox="0 0 112 112" role="img" aria-label="Espaço disponível em relação ao mínimo"><circle cx="56" cy="56" r="47" fill="none" stroke="var(--layer)" stroke-width="9"/>
 <circle cx="56" cy="56" r="47" pathLength="100" transform="rotate(-90 56 56)" fill="none" stroke="var(--green)" stroke-width="9" stroke-linecap="${frac>0?'round':'butt'}" stroke-dasharray="${maxmin5(frac||0)} 100" class="sweep5"/>
 <text x="56" y="56" text-anchor="middle" fill="var(--ink)" font-size="19" font-weight="650">${valor}</text><text x="56" y="73" text-anchor="middle" fill="var(--soft)" font-size="10">do mínimo</text></svg>
 <div><h3>Espaço até a barreira</h3><div class="read5"><span>Disponível</span><b>${unit(esp,'%',3)}</b></div><div class="read5"><span>Exigido para ${fmt(r.politica?.rr_min??2)}R</span><b>${unit(nec,'%',3)}</b></div></div></div>
 <div class="reason5 ${p.viavel?'good5':''}">${ico(p.viavel?'marcar':'alerta')}<span>${esc(p.motivo||pl.motivo)}</span></div>
 <div class="facts5">${stats([['Entrada estimada',preco5(p.entrada)],['Stop estrutural',preco5(p.stop)],['Primeira barreira',preco5(p.barreira)],['Alvo mínimo',preco5(p.alvo_min)],['Custo estimado',unit(pl.custo_bps,' pb')],['Custo máximo',p.custo_max_bps<0?'Sem margem':unit(p.custo_max_bps,' pb')]])}</div>
 <details class="deb5"><summary>Execução sob estresse</summary>${stats([['Pior entrada',preco5(p.pior_entrada)],['Retorno no limite',unit(p.rr_pior,'R')],['Estresse',unit(p.rr_estresse,'R')],['Alvo em ATR',unit(p.necessario_atr,'×')],['Spread',unit(pl.spread_bps,' pb')],['Janela',unit(t,' min')]])}
 <p>O anel compara distância até a barreira e movimento necessário. Não representa probabilidade de lucro. Os preços são referências da triagem.</p></details>`}
 ${hist}
 <div class="below5"><span>${c?fmt(c.barras,0)+' velas de 1 min':'Foto histórica'}</span><button class="textbtn" data-grafico4="${esc(d.simbolo)}">Abrir gráfico ${ico('frente')}</button></div>`;
}
function proximos5(r){
 const ev=lista(r.eventos).filter(e=>e.agendado_em&&Date.parse(e.agendado_em)>=Date.parse(r.inicio)).sort((a,b)=>Date.parse(a.agendado_em)-Date.parse(b.agendado_em)), vistos=new Set();
 const unicos=ev.filter(e=>{let k=e.agendado_em+e.fonte+e.titulo;if(vistos.has(k))return false;vistos.add(k);return true}).slice(0,3);
 return `<section class="panel box5">${titulo5('Próximos eventos','Horário de Brasília na data da coleta')}${unicos.map(e=>`<div class="cal5"><strong>${stamp(e.agendado_em).slice(0,5)} · ${stamp(e.agendado_em,onlyTime)}</strong><span>${esc(e.titulo.split(' · ')[0])} <small>${esc(e.fonte)}${e.reserva?' · reserva':''}</small></span></div>`).join('')||'<p class="soft">Sem horário confirmado nesta janela.</p>'}<button class="textbtn" data-social="qualidade">Conferir fontes ${ico('frente')}</button></section>`;
}


function mapa5(el,r){
 const ctx=r.contexto||{},pares=lista(ctx.relacoes5),choques=lista(ctx.choques5);
 const grupos=lista(ctx.macro5).map(g=>`<div class="m5item"><div class="read5"><strong>${fmt(g.minutos)} min · ${esc(g.regime)}</strong><b class="${cor(g.mediana_pct)}">${signed(g.mediana_pct)}</b></div>
 <p class="soft">${esc(g.leitura)}</p><div class="pills5">${Object.entries(g.classes||{}).map(([k,v])=>pill((classes[k]||k)+' '+signed(v))).join('')}</div></div>`).join('');
 el.innerHTML=`<div class="split5"><section class="panel box5">${titulo5('Relações entre mercados','Retornos de cinco minutos. Compare os últimos seis intervalos com até 48 períodos alinhados.')}
 <div class="read5 label5"><span>Par de instrumentos</span><span>Curta / Amostra maior</span></div>
 ${pares.map(x=>`<div class="m5item"><div class="read5"><span><b>${esc(x.a)} × ${esc(x.b)}</b></span><b>${fmt(x.r_curta,2)} &nbsp; / &nbsp; ${fmt(x.r,2)}</b></div>
 <div class="rline5"><i style="left:${num(x.r)?50+50*Math.min(0,x.r):50}%;width:${num(x.r)?Math.min(50,50*Math.abs(x.r)):0}%;background:${x.r<0?'var(--amber)':'var(--green)'}"></i></div>
 <div class="read5"><small>${esc(x.leitura)}</small><small>${fmt(x.n,0)} retornos · ${stamp(x.fim,onlyTime)}</small></div></div>`).join('')||'<p class="soft">Nenhum par com série alinhada suficiente nesta foto.</p>'}
 <p class="foot5">A barra vai de −1 a +1. As duas janelas podem divergir. Correlação não demonstra causa nem garante proteção.</p></section>
 <section class="panel box5">${titulo5('Regime por horizonte')}${grupos||'<p class="soft">Sem série comparável nesta versão.</p>'}
 ${titulo5('Choques de preço','Deslocamentos de pelo menos dois ATR em 15 min.')}
 ${choques.map(c=>`<button data-grafico4="${esc(c.simbolo)}" class="ticker5"><b>${esc(c.simbolo)}</b><span>${unit(c.atr,' ATR')}</span><span class="${cor(c.variacao_pct)}">${signed(c.variacao_pct)}</span></button>`).join('')||'<p class="soft">Nenhum choque medido nesta janela.</p>'}
 ${proximos5(r)}</section></div>`
}
function sinais5(el,r){
 const a=Object.values(r.social?.convergencia5||{}).sort((x,y)=>Number(y.alerta)-Number(x.alerta)||y.redes-x.redes);
 const noticias=lista(r.eventos).filter(e=>!e.agenda&&e.instante).sort((a,b)=>Date.parse(b.instante)-Date.parse(a.instante));
 const abertura=lista(professor.abertura5?.linhas);
 el.innerHTML=`<div class="split5"><section class="panel box5">${titulo5('Atenção e preço','Ativos com alerta, convergência ou seleção. Contagens de janelas diferentes permanecem separadas.')}
 ${a.slice(0,24).map(x=>`<details class="deb5" ${x.alerta?'open':''}><summary>${esc(x.simbolo)} · ${esc(x.canais.join(' + ')||'Amostra ausente')} &nbsp; ${x.alerta?' ◆ Investigar':signed(x.preco_pct)}</summary>
 ${stats([['Mudança no ranking de 24 h',signed(x.variacao_contagem,' menções',0)],['Entre consultas',unit(x.intervalo_min,' min')],['Ritmo do X',signed(x.aceleracao_x,' por min')],['Autores na amostra',fmt(x.autores,0)],['Preço em 15 min',signed(x.preco_pct)],['Registros do ativo',fmt(x.noticias,0)]])}
 <p>${esc(x.avisos.join(' · ')||(x.observacao?'Sem cotação elegível nesta foto.':'Atenção não confirma direção.'))}</p><button class="textbtn" data-social="radar" data-nome="${esc(x.simbolo)}">Abrir no Social ${ico('frente')}</button></details>`).join('')||'<p class="soft">Sem cruzamentos nesta rodada.</p>'}
 <p class="foot5">O ritmo do X compara a média dos três minutos finais com os sete anteriores. A variação do ranking é uma diferença de contagens móveis. Autores são contados somente em amostras completas e sem salvar nomes.</p>
 ${titulo5('Após a abertura','Estudo acumulado dos alertas fora da sessão. Uma observação por ativo e abertura.')}
 ${abertura.slice(0,12).map(o=>`<div class="m5item"><div class="read5"><b>${esc(o.simbolo)} · ${esc(o.estado)}</b>${pill(o.controle?'Par '+o.controle:'Sem par')}</div>
 <p class="soft">${stamp(o.abre)} · ${fmt(o.mencoes)} menções${o.canal?` · ${esc(o.canal)} em ${fmt(o.janela_min)} min`:" na consulta"}</p>${stats([['5 min',signed(o.resultado?.['5'])],['15 min',signed(o.resultado?.['15'])],['30 min',signed(o.resultado?.['30'])],['Excesso em 30 min',signed(o.excesso_pp,' p.p.')]])}</div>`).join('')||'<p class="soft">Nenhuma abertura acompanhada.</p>'}
 <p class="foot5">${esc(professor.abertura5?.metodo)}</p></section>
 <section class="panel box5">${titulo5('Cronologia das fontes','Fato publicado, primeira observação pela mesa e resposta de preço.')}
 ${noticias.slice(0,14).map(e=>`<details class="deb5"><summary>${esc(e.fonte)} · ${stamp(e.instante,onlyTime)} · ${esc(e.simbolo)}${e.pista?' · Pista':''}<br><span class="soft">${esc(e.titulo)}</span></summary>
 <p>${link(e.url,'Consultar origem')} · ${stamp(e.instante)}</p><p>Primeira observação ${stamp(e.primeira_observacao)} · atraso ${idade(e.latencia_s)}</p>
 ${e.rastro5?`<p>${fmt(e.rastro5.relatos)} relatos semelhantes · ${fmt(e.rastro5.origens)} domínios. ${esc(e.rastro5.criterio)}</p>${lista(e.rastro5.candidatos_primarios).map(k=>{let x=noticias.find(z=>z.id===k);return x?link(x.url,'Conferir documento de '+x.fonte):''}).join(' ')}`:''}
 <p>${esc(e.reacao?.resumo||'Sem série contínua que permita medir a reação.')}</p></details>`).join('')||'<p class="soft">Sem horário verificável.</p>'}
 <div class="below5"><button class="textbtn" data-social="noticias">Todas as notícias</button><button class="textbtn" data-social="qualidade">Qualidade ${ico('frente')}</button></div></section></div>`
}
function evolucao5(el,r,qs){
 const e=professor.evolucao5||{},quatro=e.quatro||{},treino=professor.treinamento?.temporal5||{};
 el.innerHTML=`<div class="split5"><section class="panel box5">${titulo5('Memória dos dez agentes','Todo o histórico local · '+fmt(e.simulacoes,0)+' simulações · '+fmt(e.leituras,0)+' leituras · '+fmt(e.abstencoes,0)+' abstenções')}
 ${lista(e.agentes).map(a=>`<details class="deb5"><summary>${esc(a.nome)} · <span class="soft">${esc(a.indicador)}</span></summary>
 <p>${esc(a.diagnostico)}</p><p>${esc(a.proxima)}</p>
 ${votantes.includes(a.id)?stats([['Propostas',fmt(a.propostas,0)],['Vetos',fmt(a.vetos,0)],['Abstenções',fmt(a.abstencoes,0)],['Após abstenção',fmt(a.apos_abstencao?.observadas,0)+' observadas']]):''}<button class="textbtn" data-perfil5="${esc(a.id)}">Perfil ${ico('frente')}</button></details>`).join('')}
 <p class="foot5">${esc(e.proximo)}</p>
 ${titulo5('Quatro de cinco','Apenas simulação. O veto original permanece.')}
 ${stats([['Rejeitadas por 4/5',fmt(quatro.total,0)],['Só mérito',fmt(quatro.so_merito,0)],['Com desfecho',fmt(quatro.conclusivos,0)],['Média observada',unit(quatro.media_r,'R')]])}
 ${lista(quatro.ultimos).map(x=>`<div class="read5"><span>${esc(x.simbolo)} · ${esc(x.estado)}</span><b>${unit(x.r,'R')}</b></div>`).join('')}
 <button class="textbtn" data-abrir-aba="fantasma">Conferir carteira fantasma ${ico('frente')}</button></section>
 <section class="panel box5">${titulo5('Arquivo de um minuto','Casos completos em 30 min entre os análogos de cada finalista.')}
 ${qs.filter(x=>x.cobertura_1m).map(x=>{const c=x.cobertura_1m;return `<details class="deb5"><summary>${esc(x.simbolo)} · ${fmt(c.completos)}/${fmt(c.analogos)} · ${unit(c.cobertura_pct,'%')}</summary>
 ${stats([['Velas válidas',fmt(c.barras,0)],['Reaproveitadas',fmt(c.reutilizadas,0)],['Com início',fmt(c.inicio,0)],['Conflitos',fmt(c.conflitos,0)]])}<p>${esc(c.aviso||'Sem aviso registrado')}</p></details>`}).join('')||'<p class="soft">Sem contagem nesta versão.</p>'}
 <p class="foot5">${fmt(soma5(qs,'paginas_cache'))} páginas recuperadas localmente e ${fmt(soma5(qs,'pedidos'))} consultas adicionais nos finalistas. Um caso completo não equivale a uma entrada.</p>
 ${titulo5('Validação em datas posteriores','Estudo mecânico. Sem votos de IA ou promoção automática.')}
 ${lista(treino.controles).map(c=>`<div class="m5item"><b>${esc(c.nome)}</b>${stats([['Dias',fmt(c.dias,0)],['Casos',fmt(c.n,0)],['Média',unit(c.media_r,'R',3)],['Estresse',unit(c.estresse_r,'R',3)]])}</div>`).join('')||'<p class="soft">Rode o treinamento para avaliar os controles.</p>'}
 <div class="below5"><button class="textbtn" data-abrir-aba="treino">Treinamento</button><button class="textbtn" data-abrir-aba="lab">Laboratório ${ico('frente')}</button></div>
 ${titulo5('Versões monitoradas')}
 ${lista(e.versoes).map(v=>`<div class="read5"><b>${esc(v.versao)}</b><span>${fmt(v.simulacoes,0)} sim. · ${fmt(v.n,0)} desfechos · ${unit(v.media_r,'R')}</span></div>`).join('')}
 ${lista(e.validacao).map(v=>`<div class="m5item"><b>${esc(v.principal)} × ${esc(v.experimental)}</b><p>${esc(v.conclusao)}</p>${stats([['Dias de teste',fmt(v.validacao,0)],['Diferenças',fmt(v.divergencias,0)],['Delta',unit(v.delta_r,'R')],['Estresse',unit(v.delta_estresse_r,'R')]])}</div>`).join('')||'<p class="foot5">Sem votação experimental comparável. A versão original permanece em uso.</p>'}</section></div>`
}
principal.addEventListener('click',ev=>{
 const b=ev.target.closest('button');if(!b)return;
 const a=b.dataset;
 if(a.tab5){tab5=a.tab5;if(pagina==='central'){central5();document.querySelector('.sub5 [aria-pressed="true"]')?.focus({preventScroll:true})}else mudar('central')}
 if(a.perfil5){agente=a.perfil5;mudar('equipe')}
 if(a.foco5||a.lado5){
  foco5=a.foco5||foco5;lado5=a.lado5||lado5;
  const d=rodada?.mercado?.[foco5];if(!d)return;
  document.querySelectorAll('[data-foco5]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.foco5===foco5)));
  plano5(d,rodada);
  if(a.lado5)document.querySelector('#plano5 [aria-pressed="true"]')?.focus({preventScroll:true});
  else atualizarSeNecessario('plano5')
 }
});

function medicoes5(co){
 const c=co.criterio;
 if(!c)return '';
 const nomes={preco:'Preço',variacao_15m_pct:'Variação em 15 min (%)',volume_relativo:'Volume relativo',forca_relativa:'Força relativa',spread_bps:'Spread (pb)'};
 return `<div class="aux"><h3>Condição de invalidação</h3><p>${esc(nomes[c.variavel]||c.variavel)} ${c.sentido==='acima_ou_igual'?'≥':'≤'} ${fmt(c.limite,8)} em ${fmt(c.prazo_min,0)} min</p>${lista(co.medicoes).map(m=>`<p><strong>${esc(m.etapa)} · ${fmt(m.valor,8)}</strong> · ${stamp(m.instante)}<br>${esc(m.motivo||(m.mesma_leitura?'Mesma leitura da etapa anterior':'Condição ausente na medição'))}</p>`).join('')||'<p>Sem medição registrada.</p>'}</div>`;
}
function fechamento5(p){
 const provas=lista(p.validacao5),r=p.risco_final?.cenarios||p.risco?.cenarios||{};
 if(!provas.length&&!num(r.pior_entrada))return '';
 return `<div class="aux"><h3>Conferência de risco e validade</h3>
 ${num(r.pior_entrada)?stats([['Pior entrada',preco(r.pior_entrada)],['Retorno / risco',unit(r.rr_pior,'×')],['Custo limite',unit(r.custo_max_bps,' pb')],['Perda na pior entrada',unit(r.perda_pior_pct,'%',4)]]):''}
 ${provas.map(v=>`<p><b>${esc(({S:'Posicionamento e fluxo',P:'Derivativos',W:'Documento'})[v.chave]||v.chave)}</b> · ${fmt(v.idade_s,1)} de ${fmt(v.limite_s)} s<br>${esc(v.motivo||'Prova válida no encerramento')}</p>`).join('')}</div>`;
}
function licao5(id){
 const a=lista(professor.evolucao5?.agentes).find(a=>a.id===id);
 if(!a)return '';
 return `<section class="aux"><h3>Desempenho acumulado · ${esc(a.indicador)}</h3><p>${esc(a.diagnostico)}</p><p class="soft">${esc(a.proxima)}</p>
 <button class="textbtn" data-tab5="evolucao">Comparar os dez agentes ${ico('frente')}</button></section>`;
}



function atividade5(r){
 const sim=r?.modo==='simulacao',selecionados=ativos(r).filter(x=>x.selecionado);
 const autores=votantes.map(id=>{
  const p=propostas(r).find(p=>p.autor===id);
  const dados=Object.entries(r?.diagnosticos?.[id]||{});
  const respondeu=Array.isArray(r?.respostas_ia)?r.respostas_ia.includes(id):
   !!(dados.length||p?.simbolo||(selecionados.length&&p?.tese&&p.tese!=='Autor indisponível.'&&!p.tese.includes('IA dispensada')));
  const status=!sim?'Sem IA':!respondeu?(selecionados.length?'Sem resposta':'Dispensado'):p?.simbolo?'Propôs '+p.simbolo:p?.estudo6?(lista(r.esperas6).find(x=>x.id===p.estudo6)?.estado==='Invalidada'?'Estudo inválido':'Em espera'):'Abstenção';
  const emitidos=teses(r).flatMap(votos).filter(v=>v.agente===id&&['aprovar','vetar'].includes(v.decisao)).length;
  return {id,p,dados,respondeu,status,emitidos};
 });
 const n=autores.filter(a=>a.respondeu).length, leituras=autores.reduce((s,a)=>s+a.dados.length,0);
 const t=teses(r).length,v=autores.reduce((s,a)=>s+a.emitidos,0);
 return {autores,n,leituras,t,v,selecionados};
}
function atalho5(){
 const i=rodadas.findLastIndex(x=>x.modo==='simulacao');
 if(i<0||rodadas[i]===rodada)return '';
 const r=rodadas[i],a=atividade5(r);
 return `<button class="textbtn" data-sim5="${i}">${ico('historico')}Última simulação · ${stamp(r.fim)} · ${a.leituras} leituras · ${a.v} votos ${ico('frente')}</button>`;
}
function convocar5(){
 if (!online || !coletaRegistrada8(rodada)) return '<p class="soft">Selecione uma coleta no painel local para chamar os agentes.</p>';
 const anterior = rodadas.findLastIndex(r => r.modo === 'simulacao' && r.origem_coleta === rodada.id);
 const resultado = anterior < 0 ? '' : `<button type="button" class="textbtn" data-sim5="${anterior}">Ver última análise desta coleta ${ico('frente')}</button>`;
 return `<div class="bar"><button type="button" class="btn primary" data-configurar="analisar_coleta">${ico('play')}Analisar esta coleta</button>${resultado}</div>`;
}
function trilha5(r){
 if(!r||isDemo(r))return '';
 const {n,leituras,t,v,selecionados}=atividade5(r),coleta=r.modo==='coleta',q=selecionados.length;
 const titulo=coleta?'Só os dados foram coletados':!q&&!n?'Nenhum ativo chegou aos analistas':n<6?'Análise incompleta':!t?(propostas(r).some(p=>p.estudo6)?'Estudos condicionais · sem tese imediata':'Os seis analistas se abstiveram'):v<5*t?'Votação incompleta':'Votação encerrada';
 const explicacao=coleta?'A coleta faz a triagem sem chamar os seis analistas. A simulação busca preços novos e usa sua cota do Codex.':
 !q&&!n?'A triagem terminou sem finalistas. Nenhuma sessão de IA foi necessária.':
 !t?(n===6?'Os seis avaliaram os finalistas. Nenhum apresentou uma operação para os outros cinco votarem.':'Confira os avisos e os pareceres recebidos. Sem proposta, a votação não começou.'):
 `Cada tese precisa dos cinco votos externos e de todas as verificações. ${v<5*t?'Há pareceres ausentes.':'Uma objeção em aberto bloqueia a aprovação.'}`;
 const etapas=[['Finalistas',q,q>0],['Respostas',coleta?'—':n+' / 6',n===6],['Leituras',coleta?'—':leituras,leituras>0],['Teses',coleta?'—':t,t>0],['Votos',t?v+' / '+5*t:'—',t>0&&v===5*t]];
 return `<section class="panel pad rota5 enter5"><div class="introVoto5"><div><div class="eyebrow">${coleta?'Coleta de dados':'Simulação'} · ${stamp(r.fim)} BRT</div>
 <h2>${titulo}</h2><p class="soft">${explicacao}</p></div>${coleta?convocar5():''}</div>
 <ol class="passos5">${etapas.map(([k,x,ok])=>`<li class="${ok?'feito5':''}"><small>${k}</small><b>${x}</b></li>`).join('')}</ol>
 ${coleta?atalho5():''}</section>`;
}
function resumoEquipe5(r){
 if(!r||isDemo(r))return '';
 if(r.modo==='coleta')return `<div class="panel chamada5"><div><b>Coleta sem pareceres de IA</b><p class="soft">Os dados de desempenho abaixo são acumulados.</p>${atalho5()}</div>${convocar5()}</div>`;
 const a=atividade5(r);
 return `<div class="panel chamada5"><b>${a.n}/6 respostas · ${a.leituras} leituras · ${a.t} propostas · ${a.v} votos</b>
 <button class="textbtn" data-abrir-aba="mesa">Conferir pareceres ${ico('frente')}</button></div>`;
}
function pareceres5(r){
 const {autores,leituras}=atividade5(r);
 return `<section class="panel pad baseParecer5"><div class="row"><h2>Pareceres dos seis analistas</h2>${pill(leituras+' leituras')}</div>
 <p class="soft">Abra um parecer para conferir a justificativa e a condição de invalidação por ativo.</p>
 ${autores.map(({id,p,dados,status,respondeu,emitidos})=>`<details class="parecer5" data-autor5="${esc(id)}">
 <summary><span class="avatar">${iconeAgente(id)}</span><b>${esc(nome(id))}</b><span class="soft">${dados.length} leituras · ${emitidos} votos</span>${pill(status,respondeu?(p?.simbolo?'good':'neutral'):'warn')}<span class="s5">${ico('frente')}</span></summary>
 <div class="just5"><p>${esc(p?.tese||'Nenhuma justificativa recebida.')}</p>${pendencia(p)}
 ${dados.length?`<div class="dupla5">${dados.map(([s,d])=>`<article><b>${esc(s)}</b>${diagnostico({diagnostico:d})}</article>`).join('')}</div>`:''}
 <button class="textbtn" data-perfil5="${id}">Ver perfil ${ico('frente')}</button></div></details>`).join('')}</section>`;
}
principal.addEventListener('click',ev=>{
 const bt=ev.target.closest('[data-sim5]');
 if(!bt||emEspera||reproduzindo)return;
 abrir(Number(bt.dataset.sim5));
});



function quadroLeituras5(r){
 const {autores,leituras,selecionados}=atividade5(r);
 if(!leituras||isDemo(r))return '';
 const ativos=[...new Set([...selecionados.map(s=>s.simbolo),...autores.flatMap(a=>a.dados.map(([s])=>s))])].filter(s=>s&&autores.some(a=>r.diagnosticos?.[a.id]?.[s]));
 const colunas=autores.map(a=>`<th scope="col">${esc(nome(a.id,1))}</th>`).join('');
 const corpo=ativos.map(s=>`<tr><th scope="row">${esc(s)}</th>${autores.map(({id})=>{
   const d=r.diagnosticos?.[id]?.[s];
   if(!d)return '<td>—</td>';
   const t=d.leitura;
   const [ch,rotulo]=({alta:['alta','↗ Alta'],baixa:['baixa','↘ Baixa'],lateral:['lateral','→ Lateral'],incerto:['incerto','? Incerto']})[t]||['incerto','Sem direção'];
   return `<td><button type="button" class="direcao5 ${ch}" data-leitura5="${id}" data-ativo5="${esc(s)}" aria-pressed="false" aria-controls="fundamento5" aria-label="${esc(s)} · ${esc(nome(id))} · ${esc(t)}">${rotulo}</button></td>`;
 }).join('')}</tr>`).join('');
 return `<section class="panel pad leituras5 enter5"><div class="row"><h2>Leituras por ativo</h2>${pill(leituras+' análises','good')}</div>
 <p class="soft">A direção observada é uma leitura inicial. Só uma tese pode receber votos. Selecione uma célula para ver o fundamento.</p>
 <div class="rolar5"><table aria-label="Leituras independentes por ativo e autor"><thead><tr><th scope="col">Ativo</th>${colunas}</tr></thead>
 <tbody>${corpo}</tbody></table></div><div id="fundamento5" aria-live="polite" hidden></div></section>`;
}
principal.addEventListener('click',ev=>{
 const btn=ev.target.closest('button[data-leitura5]');
 if(!btn)return;
 const id=btn.dataset.leitura5,s=btn.dataset.ativo5,d=rodada.diagnosticos?.[id]?.[s],alvo=$('fundamento5');
 if(!d||!alvo)return;
 const fechar=btn.getAttribute('aria-pressed')==='true';
 for(const b of principal.querySelectorAll('[data-leitura5]'))b.setAttribute('aria-pressed',String(!fechar&&b===btn));
 alvo.hidden=fechar;
 alvo.innerHTML=fechar?'':`<div class="row"><h3>${esc(s)} · ${esc(nome(id))}</h3><button class="textbtn" data-perfil5="${id}">Perfil ${ico('frente')}</button></div>${diagnostico({diagnostico:d})}`;
 if(!fechar&&alvo.getBoundingClientRect().bottom>innerHeight)alvo.scrollIntoView({block:'nearest'});
});

