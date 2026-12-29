// Comparação de critérios e estudos de triagem a partir das rodadas salvas.
function estudoTriagem(){
 const grupos=lista(professor.triagem).filter(g=>g.versao===rodada?.versao);
 if(!grupos.length)return '';
 const titulos={forex:'Câmbio',cripto:'Cripto',acao_br:'Ações BR',acao_us:'Ações EUA',commodity:'Commodities'};
 return sec('O que a triagem deixou passar',grupos.map(g=>`<article class="ref"><b>${esc(titulos[g.classe]||g.classe)} · ${g.selecionado?'Finalistas':'Fora da seleção'}</b><p>${g.observados?`${fmt(g.superaram)} de ${fmt(g.observados)} superaram o piso de movimento.`:'Aguardando observações completas.'}</p><small>${fmt(g.total)} no grupo · ${fmt(g.pendentes)} no prazo · Cobertura ${unit(g.cobertura_pct,'%')}</small></article>`).join(''),
 'Versão selecionada. Usamos apenas velas completas de 5 min após a triagem, a partir da primeira abertura. O piso considera o custo em qualquer direção. Isso não estima lucro nem acerto. Faça uma coleta após a janela para observar o resultado.');
}
function laboratorio(){
 const lab=rodada?.lab;
 const local=lab&&Array.isArray(lab.aprovadas)&&teses(rodada).length;
 const segunda=lab?.segunda_votacao===true;
 const descricao=lab?.descricao||(segunda?'A e B usam os mesmos dados e votam em sessões separadas.':'A mesa principal e a experimental avaliam os mesmos dados e votos.');
 const alertas=lista(lab?.avisos).length?`<div class="notice"><b>Avisos do laboratório</b>${bullets(lab.avisos)}</div>`:'';
 const coluna=(passou,n)=>{
   const total=Number.isInteger(n)&&n>=0&&n<=5?n+'/5':'—';
   return `<div class="scoreLab">${passou?pill('Passou','good','ok'):pill('Veto','neutral','nao')}${segunda?`<small aria-label="Votos favoráveis">${total}</small>`:''}</div>`;
 };
 const bloco=local?`<section class="panel pad"><h2>Decisões desta rodada</h2><p class="soft">${esc(descricao)}</p>
  ${alertas}
  ${segunda?'<p class="soft annotation">Os placares indicam votos favoráveis. Cada política também aplica seus filtros de evidência e risco.</p>':''}
  ${lab.regra?`<details><summary>Filtros da política experimental</summary>
    <p>Retorno por risco mínimo de ${fmt(lab.regra.rr_min)} e expectativa histórica acima de ${unit(lab.regra.expectativa_min_r,' R')}, com amostra suficiente.</p>
    <p>Regimes excluídos · ${esc(lista(lab.regra.regimes_excluidos).join(', '))}</p></details>`:''}
  <div class="compare"><div class="row policy"><strong>Hipótese</strong><strong>A · Principal<small>${esc(rodada.versao)}</small></strong><strong>B · Experimental<small>${esc(lab.versao)}</small></strong></div>
  ${teses(rodada).map(p=>`<div class="row policy"><button data-compara="${propostas(rodada).indexOf(p)}" class="textbtn">${esc(p.simbolo)} ${ico('frente')}</button>
     ${coluna(p.aprovada,placar(p))}${coluna(lab.aprovadas.includes(p.id),lab.placares?.[p.id])}</div>
     ${lista(lab.motivos?.[p.id]).length?`<div class="reason">Experimental · ${esc(lab.motivos[p.id].join(' · '))}</div>`:''}`).join('')}</div></section>`:
 box('Sem comparação nesta rodada','Selecione uma rodada com hipóteses para confrontar as duas políticas.','lab')+alertas;
 const pares=lista(professor.laboratorio);
 const performance=pares.length?pares.map(d=>sec(`${d.principal} × ${d.experimental}`,stats([
  ['Rodadas',fmt(d.rodadas)],['Pares',fmt(d.pares)],['Divergências',fmt(d.divergencias)],['Só A',fmt(d.so_a)],['Só B',fmt(d.so_b)],['Sem cobertura',fmt(d.sem_cobertura)],
  ['A · Principal',signed(d.principal_r,' R')],['B · Experimental',signed(d.experimental_r,' R')],['Diferença',signed(d.delta_r,' R'),cor(d.delta_r)]])+
  `<p class="soft annotation">${esc(d.conclusao)}</p>`,'Soma em R por tese na amostra pareada. As duas políticas usam o mesmo peso por hipótese.')).join(''):'';
 principal.innerHTML=`<div class="layout general"><div class="stack">${bloco}${performance}</div><div class="stack">
 ${sec('Professor',bullets(professor.recomendacoes)||'<p class="annotation">Sem recomendações disponíveis.</p>','As sugestões dependem de revisão humana. Nenhuma política é promovida automaticamente.')}
 ${estudoTriagem()}
 ${paresAgentes()}
 ${lista(professor.calibracao).length?sec('Calibração da mesa',calibracao(professor.calibracao),'Frequência estimada e observada por faixa de previsão.'):''}
 ${sec('Como interpretar',bullets(professor.vieses)||'<p class="annotation">O estudo exige observações posteriores e uma amostra suficiente.</p>')}
 </div></div>`;
 for(const b of document.querySelectorAll('[data-compara]'))b.onclick=()=>irTese(rodadas.indexOf(rodada),+b.dataset.compara);
}
