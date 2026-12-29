// Distribuição dos resultados e calibração dos estudos de treino.
function distribuicao(alvo,stop,prazo){
 const dados=[['Alvo',alvo],['Stop',stop],['Prazo',prazo]];
 if(!dados.every(([,v])=>num(v)))return '<p class="soft">Sem distribuição suficiente.</p>';
 const fatias=dados.map(([,v])=>`<span style="width:${Math.min(100,Math.max(v,0))}%"></span>`).join('');
 return `<div class="distrib"><div class="fatias" aria-hidden="true">${fatias}</div><div class="bar">${dados.map(([n,v])=>`<small><i></i>${n} <b>${unit(v,'%',1)}</b></small>`).join('')}</div></div>`;
}
function calibracao(faixas){
 const completas=lista(faixas).filter(d=>d.n>0);
 if(!completas.length)return '<p class="soft annotation">Amostra insuficiente para medir a calibração.</p>';
 const largura=n=>num(n)?Math.min(100,Math.max(0,n)):0;
 return `<div class="calibracao">
  <div class="row legenda"><span>${ico('sinal')} Previsão</span><span>Observação</span></div>
  ${completas.map(f=>`<div class="linhaCalib">
    <div><b>${esc(f.faixa)}</b><small>${fmt(f.n)} casos</small></div>
    <div class="trilhos" aria-hidden="true"><span style="width:${largura(f.prevista_pct)}%"></span><span style="width:${largura(f.observada_pct)}%"></span></div>
    <div class="right nums"><div>${unit(f.prevista_pct,'%',1)}</div><div>${unit(f.observada_pct,'%',1)}</div></div>
   </div>`).join('')}
  </div>`;
}
function modeloEstrategia(m,i){
 return `<article class="panel pad"><div class="row"><div class="bar"><span class="avatar">${String.fromCharCode(65+i)}</span><h2>${esc(m.nome)}</h2></div>
  ${pill(fmt(m.n)+' desfechos')}</div>
  ${stats([['Acerto',unit(m.acerto_pct,'%')],['Média líquida',signed(m.expectativa_r,' R'),cor(m.expectativa_r)],['Sob estresse',signed(m.estresse_r,' R'),cor(m.estresse_r)],['Previsões',fmt(m.previsoes)]])}
  ${distribuicao(m.alvo_pct,m.stop_pct,m.prazo_pct)}
  <div class="aux"><div class="row"><h3>Calibração</h3><span class="soft">Brier · ${fmt(m.brier,4)}</span></div>
  <p class="annotation soft">Referência · ${fmt(m.referencia_brier,4)}. Um Brier menor indica menor erro quadrático médio para o evento avaliado.</p>
  ${calibracao(m.calibracao)}</div>
 </article>`;
}
function treinamento(){
 const t=professor.treinamento,sim=!!t;
 const pronto=rodadas.some(r=>!isDemo(r)&&(r.sha256_series||ativos(r).some(d=>d.selecionado)));
 const botao=!online?`<small>Use Iniciar.cmd para treinar com o histórico da mesa.</small>`:
 pronto?`<button type="button" data-configurar="treinamento" class="btn primary">${ico('treino')}${sim?'Treinar novamente':'Iniciar treinamento'}</button>`:
 `<button type="button" data-configurar="coleta" class="btn primary">${ico('dados')}Coletar sem IA</button>`;
 const topo=`<section class="panel pad introTreino">
  <div class="row"><div><div class="eyebrow">Pesquisa local · Sem IA</div>
  <h2>Treinamento histórico</h2></div>${botao}</div>
  <p class="soft">Compare estratégias em períodos sucessivos. Cada previsão usa apenas dados disponíveis até o instante de decisão. Os resultados ficam separados da carteira e da memória dos agentes.</p>
  ${sim?stats([['Ativos',fmt(t.ativos)],['Janelas',fmt(t.janelas)],['Cobertura',unit(t.cobertura_pct,'%')],['Coleta de origem · BRT',stamp(t.corte)]])+`<details><summary>Como a simulação foi calculada</summary><p class="soft">${esc(t.metodo)}</p>
   ${t.calculado_em?`<small>Calculado em ${stamp(t.calculado_em)} · Versão ${esc(t.versao)}</small>`:''}</details>`:''}
  ${lista(t?.avisos).length?`<details class="notice"><summary>Avisos da amostra (${t.avisos.length})</summary>${bullets(t.avisos)}</details>`:''}
  </section>`;
 if(!sim){
  principal.innerHTML=topo+`<section class="panel pad"><h2>Como funciona</h2>
   <div class="roteiro">${[
    ['dados','1. Abrir as séries',pronto?'A mesa lê o último arquivo local disponível com velas de cinco minutos.':'Primeiro faça uma coleta com candidatos elegíveis para obter as séries históricas.'],
    ['historico','2. Simular em ordem','A mesa reconstitui trechos do histórico, registra uma previsão e só depois examina o resultado.'],
    ['sinal','3. Comparar os erros','Analise o retorno após custos, os desfechos e a diferença entre frequência prevista e observada.']
   ].map(([i,n,d])=>`<div>${ico(i)}<h3>${n}</h3><p class="soft">${d}</p></div>`).join('')}</div></section>`;
  return;
 }
 principal.innerHTML=`<div class="stack">${topo}
   <div class="layout modelos">${lista(t.estrategias).map(modeloEstrategia).join('')}</div>
   <section class="panel pad"><h2>Resultados por instrumento</h2><p class="soft">R representa a unidade de risco da hipótese. Amostras históricas não garantem resultados futuros.</p>
   <div class="list"><div class="linAtivo"><b>Ativo</b><b>Comparáveis</b><b>Continuação</b><b>Reversão</b></div>
   ${lista(t.detalhes).map(d=>`<div class="linAtivo"><b>${esc(d.simbolo)}</b><span>${fmt(d.n)} de ${fmt(d.janelas)}</span><span class="nums ${cor(d.continuacao_r)}">${signed(d.continuacao_r,' R')}</span><span class="nums ${cor(d.reversao_r)}">${signed(d.reversao_r,' R')}</span></div>`).join('')||'<p class="soft">Não há observações comparáveis.</p>'}</div>
   ${lista(t.rastros).length?`<details><summary>Últimas janelas processadas</summary>
    ${lista(t.rastros).slice().reverse().map(x=>`<article class="ref"><b>${esc(x.simbolo)} · ${stamp(x.decisao)} até ${stamp(x.fim,onlyTime)} BRT</b>
      ${lista(x.par).map((z,i)=>`<p>${esc(t.estrategias[i]?.nome)} · ${esc(z.lado)} · ${esc(z.estado)} · ${signed(z.r,' R')}<small>Antes da decisão · ${fmt(z.anteriores)} casos · Frequência estimada de alvo ${unit(num(z.prevista)?z.prevista*100:null,'%',2)} · Referência ${unit(num(z.base)?z.base*100:null,'%',2)}</small></p>`).join('')}
     </article>`).join('')}</details>`:''}
  </section></div>`;
}
