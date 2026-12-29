// Seleção e leitura de coletas e simulações anteriores.
function historico(){
 if(!rodadas.length){principal.innerHTML=box('Nenhuma rodada salva','As coletas e simulações ficarão disponíveis aqui.','historico');return}
 const linhas=rodadas.slice().reverse().map(r=>`<button data-abrir="${rodadas.indexOf(r)}" class="lineHist" ${visto(r,rodada)}>
    <span><b>${modo(r)}</b><small>${stamp(r.fim)}</small>${r.modo==='simulacao'?`<small>${atividade5(r).leituras} leituras · ${atividade5(r).v} votos</small>`:''}</span>
    <span><small>Elegíveis</small>${disponiveis(r).length}</span>
    <span><small>Teses</small>${r.modo==='coleta'?'—':teses(r).length}</span>
    <span><small>Aprovadas</small>${r.modo==='coleta'?'—':aprovadas(r).length}</span>${ico('frente')}</button>`).join('');
 const cast=simulacoes.flatMap(teses).flatMap(votos).filter(v=>['aprovar','vetar'].includes(v.decisao));
 const vetos=votantes.map(id=>{
  const de=cast.filter(v=>v.agente===id);
  const n=de.filter(v=>v.decisao==='vetar').length;
  return `<div class="vetos"><div class="row"><b>${nome(id,1)}</b><span>${de.length?`${n} de ${de.length} · ${unit(n/de.length*100,'%',1)}`:'Sem votos'}</span></div>
   <progress aria-label="Vetos de ${nome(id)}" value="${n}" max="${de.length||1}"></progress></div>`;
 }).join('');
 const p=rodada?.politica;
 const tempos=Object.values(rodada?.segundos_acumulados||{}).filter(num);
 const selecionados=ativos(rodada).filter(q=>q.selecionado).length;
 const retrato=rodada?sec('Registro selecionado',stats([['Universo',rodada.amplo?'Amplo':'Rápido'],['Ativos no radar',ativos(rodada).length],['Séries ampliadas',selecionados],['Eventos',lista(rodada.eventos).length],['Tempo medido',tempos.length?unit(Math.max(...tempos),' s',1):'—'],['Versão',rodada.versao||'—']])):'';
 principal.innerHTML=resumoEquipe5(rodada)+explicacao4(rodada)+`<div class="layout general"><div class="panel pad"><div class="row"><h2>Histórico de rodadas</h2>${pill(rodadas.length+' registros')}</div>
  <p class="soft">O painel lista até 40 rodadas recentes. O Professor usa o histórico completo.</p><div class="list">${linhas}</div></div>
  <aside class="stack">${retrato}${sec('Vetos por agente',vetos,'Apenas votos de simulações. Abstenções e falhas ficam fora da proporção.')}
   ${p?sec('Limites da rodada selecionada',stats([['Idade máxima',unit(p.idade_max_s,' s')],['Janela',unit(p.janela_min,' min')],['Relação mínima',unit(p.rr_min,'×')],['Exposição',unit(p.exposicao_max_pct,'%')],['Risco por tese',unit(p.risco_max_pct,'%')],['Risco diário',unit(p.risco_dia_pct,'%')],['Estresse',unit(p.estresse_max_pct,'%')],['Desvio',unit(p.desvio_max_bps,' pb')]])):''}
  </aside></div>`;
 for(const b of document.querySelectorAll('[data-abrir]'))b.onclick=()=>abrir(+b.dataset.abrir);
}
