
  // Pesquisa paralela. Toda a seleção acontece no retrato, sem nova consulta ao MT5.
  const precoDemo8 = valor => fmt(valor,8);
  let par8="",autor8="",etapa8="todos",grupo8="";
  const fases8={observacao:"Observação",investigacao:"Investigação",proposta:"Proposta",votacao:"Votação"};
  const metrica8=(t,v,obs="")=>`<div class="m8"><span>${esc(t)}</span><strong>${v}</strong><small>${esc(obs)}</small></div>`;
  const ativo8=c=>Boolean(c?.abertas || c?.pesquisa?.abertas);
  function auto8(c) {
    return ativo8(c) ? `<label class="autoW7"><input type="checkbox" id="autoW7" ${acompanharW7?"checked":""}>
    Atualizar as duas carteiras a cada 30 s enquanto esta aba estiver visível. Sem novas entradas ou IA.</label>`:"";
  }
  const botao8=(aba,n)=>`<button type="button" class="textbtn" data-carteira7="${aba}">${esc(n)} ${ico("frente")}</button>`;
  function fluxo8(c,a){
    const p=c.pesquisa||{}, hs=lista(a.hipoteses);
    const itens=[
      ["Observação",a.avaliados,"ativos avaliados","radar"],
      ["Investigação",a.funil?.investigacao,`${hs.length} hipóteses avaliadas`,"lupa"],
      ["Propostas",a.propostas?.length,"planos apresentados","linha"],
      ["Votação",a.votos,"avaliações emitidas","mesa"],
      ["Aprovação",a.aprovadas,"planos aprovados","marcar"]
    ];
    return `<section class="panel pad funil8">${h7("Caminho da rodada",botao8("hipoteses","Explorar hipóteses"))}
    <div class="etapas8">${itens.map(([t,n,sub,ic])=>`<div class="${n>0?"passou8":""}">${ico(ic)}<div><span>${t}</span><strong>${n7(n)}</strong><small>${sub}</small></div></div>`).join("")}</div>
    ${a.ia_dispensada?`<p class="exp7">${ico("shield")}${esc(a.ia_dispensada)}</p>`:""}
    ${a.corte_s&&!a.versao_demo?`<p class="soft">Registro da versão anterior. Inicie uma rodada local para gerar hipóteses e acompanhar a pesquisa da V8.</p>`:""}
    <div class="atalho8">${ico("lab")}<div><strong>Carteira de pesquisa</strong><p>${p.abertas||0} em acompanhamento · ${p.fechadas||0} com desfecho · ${p.observacoes||0} observações sem entrada</p></div>${botao8("pesquisa","Ver pesquisa")}</div></section>`;
  }
  function listaFiltro8(t,id,val,opcoes){
    return `<label>${esc(t)}<select id="${id}">${opcoes.map(([v,n])=>`<option value="${esc(v)}"${v===val?" selected":""}>${esc(n)}</option>`).join("")}</select></label>`;
  }
  function detalheH8(h){
    const v=h.viabilidade||{}, precoOK=num(h.entrada)&&num(h.alvo)&&num(h.stop);
    return `<details class="ideia8"><summary><span class="ident8">${ico7(h.autor)}<b>${esc(nome(h.autor,1))}</b></span>
      <span>${esc(h.estrategia||"Em observação")}</span><span>${esc(h.lado||"Sem direção")}</span>
      ${selo7(fases8[h.etapa]||"Observação",h.etapa==="votacao"?"green":h.etapa==="investigacao"?"b5":"soft")}
      <b>${txW7(h.rr)}</b>${ico("frente")}</summary>
      <div class="miolo8"><p>${esc(h.motivo)}</p>
      ${precoOK?stats([["Entrada",precoDemo8(h.entrada)],["Stop",precoDemo8(h.stop)],["Alvo",precoDemo8(h.alvo)],["Validade · BRT",dataW7(h.validade_s)]]):""}
      <div class="tres8">${[["O que confirmar",h.gatilho],["Invalidação",h.invalida],["Hipótese contrária",h.rival]].map(([t,m])=>`<div><b>${t}</b><p>${esc(m||"Sem condição definida neste recorte.")}</p></div>`).join("")}</div>
      ${num(v.custo_total_bps)?`<div class="custo8"><h3>Viabilidade após custos</h3>
       ${stats([["Custo total",unit(v.custo_total_bps," pb")],["Teto para 2R",unit(v.teto_custo_bps," pb")],["Folga",signed(v.folga_bps," pb")],["Alvo necessário",precoDemo8(v.alvo_minimo)]])}
       ${lista(v.cenarios).length?`<p class="soft">Retorno em cenários hipotéticos de custo · 1 pb = 0,01%</p><div class="faixa8">${v.cenarios.map(z=>`<span>${unit(z.custo_bps," pb")} <b>${txW7(z.rr)}</b></span>`).join("")}</div>`:""}</div>`:""}
       ${precoOK && h.analogos ? `<div class="custo8"><h3>Casos históricos comparáveis</h3>
       ${stats([["Amostras",n7(h.analogos.amostras)],["Dias",n7(h.analogos.dias)],["Alvo antes do stop",unit(h.analogos.alvo_pct,"%")],["Média estimada",txW7(h.analogos.r_medio)]])}
       <p class="soft">${esc(h.analogos.motivo)}</p></div>`:""}
       ${lista(h.evidencias).map(e=>`<p class="soft"><b>${esc(e.fonte)}</b> · ${dataW7(e.instante_s)} · ${esc(e.motivo)}</p>`).join("")}</div></details>`;
  }
  function hipoteses8(a) {
    const ls=lista(a.ativos), hs=lista(a.hipoteses);
    const atual=ls.find(x=>x.simbolo===par8)||ls.find(x=>num(x.atr))||ls[0]||{};
    par8=atual.simbolo||"";
    const porPar=hs.filter(h=>h.simbolo===par8);
    const filtradas=porPar.filter(h=>(!autor8||h.autor===autor8)&&(etapa8==="todos"||h.etapa===etapa8));
    const m=a.fontes_demo?.macro?.[par8], n=a.fontes_demo?.noticias?.[par8], soc=a.fontes_demo?.social?.[par8];
    const br=atual.contexto_temporal||{};
    if(!ls.length)return `<section class="panel pad">${h7("Hipóteses por ativo")}<p class="soft">Inicie uma rodada local para comparar as leituras de cada autor.</p></section>`;
    return `<section class="panel pad">${h7("Hipóteses por ativo",selo7(hs.length+" leituras dos autores","b5"))}
     <div class="faixa8 pares8">${ls.map(x=>`<button type="button" data-par8="${esc(x.simbolo)}" ${visto(x.simbolo,par8)}>${esc(x.simbolo)}</button>`).join("")}</div>
     <div class="ativo8"><div>${cap7(atual.classe==="forex"?"Câmbio":"Ativo")}<h2>${esc(par8)}</h2><p>${esc(atual.motivo)}</p></div>
      ${metrica8("Spread",unit(atual.spread_bps," pb"),"Na leitura")}${metrica8("Pressão",num(atual.pressao)?signed(atual.pressao*100,"%"):"—","Fechamentos M1")}${metrica8("15 minutos",esc(br.m15||"—"),"Direção")}${metrica8("1 hora",esc(br.h1||"—"),"Direção")}</div>
     ${atual.potencial?`<div class="limites8">${stats([["Alcance máximo",unit(atual.potencial.alcance_bps," pb")],["Mínimo para 2R",unit(atual.potencial.necessario_bps," pb")],["Custo",unit(atual.potencial.custo_total_bps," pb")],["Folga",signed(atual.potencial.folga_bps," pb")]])}
     <p class="soft">Estimativa otimista antes das barreiras e do pivô. ${atual.potencial.viavel?"Ainda é preciso confirmar a estratégia.":"O alcance calculado já é insuficiente para 2R."}</p></div>`:""}
     <div class="filtros8">${listaFiltro8("Autor","autor8",autor8,[["","Todos os autores"],...votantes.map(id=>[id,nome(id,1)])])}${listaFiltro8("Etapa","etapa8",etapa8,[["todos","Todas as etapas"],...Object.entries(fases8)])}
     <span class="soft" aria-live="polite">${filtradas.length} de ${porPar.length} hipóteses · abra uma linha para ver os critérios</span></div>
     ${filtradas.length?filtradas.map(detalheH8).join(""):`<p class="exp7">${ico("lupa")}${!a.versao_demo?"O histórico anterior não inclui hipóteses. Inicie uma rodada local da V8.":"Nenhuma hipótese atende aos filtros neste ativo."}</p>`}</section>
     <section class="panel pad">${h7("Evidências da rodada",botao8("mercado","Cotações e relógio"))}
     <div class="tres8">${[[m?.fonte||"Agenda",m,m?.bloqueio?"Bloqueio":m?.ok?"Consultada":"Sem cobertura"],[n?.fonte||"Notícias",n,({direta:"Ligação direta",contexto:"Contexto",sem_evento:"Sem fato novo",indisponivel:"Sem cobertura"})[n?.categoria]||"Registro anterior"],["Atenção social",soc,soc?.ok?"Amostra recente":"Sem confirmação"]].map(([t,x,status])=>`<div>${selo7(status,x?.ok&&!x.bloqueio?"green":"amber")}<h3>${esc(t)}</h3><p>${esc(x?.motivo||"Sem evidência nesta leitura.")}</p><small>${x?.instante_s?dataW7(x.instante_s)+" BRT":""}</small>
       ${lista(x?.avisos).map(m=>`<p>${esc(m)}</p>`).join("")}
       ${lista(x?.eventos).map(e=>`<p class="fonte8"><b>${esc(e.fonte)} · ${dataW7(e.agendado_s||e.evento_s)}</b><br>${esc(e.titulo)}</p>`).join("")}</div>`).join("")}</div></section>`;
  }

  function ensaioPublico8() {
    const estudadas = rodadas.filter(r => r.pesquisa_publica8);
    const origem = rodada?.pesquisa_publica8 ? rodada : estudadas.at(-1);
    if (!origem) return "";
    const estudo = origem.pesquisa_publica8;
    const tab = (titulos, linhas) => tabela7(titulos, linhas.map(linha => linha.map(esc)));
    return `<section class="panel pad" id="ensaioPublico8">
      ${h7("Teste de custos da rodada pública", stamp(origem.fim) + " BRT")}
      <p>${esc(estudo.resumo)}</p>
      ${tab(["Teste no retrato", "Resultado"], lista(estudo.cenarios).map(x => [x.nome, x.resultado]))}
      <h3>Repetição em janelas históricas</h3>
      <p class="soft">${esc(estudo.metodo)}</p>
      ${tab(["Custo ida e volta","Meta","Prazo","Entradas medidas","Dias com entrada","Média líquida","Sob estresse"],
        lista(estudo.historico).map(x => [fmt(x.custo, 1) + " pb", fmt(x.meta, 1) + "R",
          x.prazo + " min", n7(x.entradas), n7(x.dias), num(x.media_r) ? fmt(x.media_r,3) + "R" : "—",
          num(x.estresse_r) ? fmt(x.estresse_r,3) + "R" : "—"]))}
      <p>${esc(estudo.conclusao)}</p>
      <details><summary>Método e limites da amostra</summary>${lista(estudo.limites).map(s=>`<p class="soft">${esc(s)}</p>`).join("")}</details></section>`;
  }
  function pesquisa8(c) {
    const p=c.pesquisa||{}, pos=lista(p.posicoes), hist=lista(p.historico), obs=lista(p.hipoteses);
    const des=[["Alvo",hist.filter(x=>x.estado==="alvo").length,"green"],["Stop",hist.filter(x=>x.estado==="stop").length,"red"],["Prazo",hist.filter(x=>x.estado==="tempo").length,"b5"],["Inconclusiva",hist.filter(x=>x.estado==="inconclusiva").length,"amber"]];
    const grupos=[...lista(p.grupos),...lista(p.grupos_experimentais).map(x=>({...x,experimental:true}))].filter(g=>!grupo8||g.autor===grupo8);
    const r=(n)=>num(n)?txW7(n):"—";
    const vazio=msg=>`<p class="soft vazio8">${esc(msg)}</p>`;
    return `<div class="painelW7"><section class="panel pad lab8">
    ${h7("Carteira de pesquisa",selo7("Sem impacto no saldo","green"))}
    <p>Planos rejeitados com níveis válidos são acompanhados em paralelo. As ideias sem entrada definida ficam em observação.</p>
    <div class="tres8 metricas8">${metrica8("Em análise",n7(p.abertas||0),"Planos em aberto")}${metrica8("Medidos",n7(p.fechadas||0),`${p.inconclusivas||0} inconclusivos`)}${metrica8("Média líquida",r(p.r_medio),"Por plano medido")}</div>
    <div class="res7"><span>${n7(p.observacoes||0)} observações sem entrada</span>${botao8("hipoteses","Ver hipóteses")}</div></section>
    <section class="panel pad">${h7("Desfechos recentes",selo7(`${hist.length} registros`))}
    <div class="barra8">${des.map(([k,n,t])=>n?`<i title="${k} · ${n}" style="flex:${n};background:var(--${t})"></i>`:"").join("")}</div>
    <div class="dist8">${des.map(([k,n,t])=>`<div><i style="background:var(--${t})"></i>${k}<b>${n}</b></div>`).join("")}</div>
    <p class="soft">${hist.length?"Até 60 encerramentos. Os resultados inconclusivos ficam fora da média.":"Ainda sem encerramentos. Atualize as posições até o vencimento para registrar o desfecho."}</p></section></div>
    <section class="panel pad">${h7("Planos em acompanhamento",selo7(`${pos.length} em aberto`,"b5"))}
    ${pos.length?pos.map(x=>`<article class="plano8"><div class="h7"><b>${esc(x.simbolo)} · ${esc(x.lado)}</b>${selo7(nome(x.autor,1))}<span>${esc(x.estrategia)} · ${x.origem==="experimental"?"Experimental":"Rejeitado em votação"}</span>${selo7(x.lacuna?"Falta de cobertura":"Em observação",x.lacuna?"amber":"b5")}</div>
     ${stats([["Entrada",precoDemo8(x.entrada)],["Stop",precoDemo8(x.stop)],["Última marca",precoDemo8(x.preco)],["Alvo",precoDemo8(x.alvo)],["R projetado",unit(x.rr," R")],["Até · BRT",dataW7(x.validade_s)]])}
     <p class="soft">${esc(x.motivo_rejeicao||x.motivo_original)}</p>${x.lacuna?`<p class="exp7">${esc(x.motivo)}</p>`:""}</article>`).join(""):vazio("Não há plano de pesquisa aberto. Inicie uma rodada local para investigar o mercado.")}
    ${auto8(c)}</section>
    ${ensaioPublico8()}
    <section class="panel pad">${h7("Resultado por estratégia",listaFiltro8("Autor","grupo8",grupo8,[["","Todos"],...votantes.map(id=>[id,nome(id,1)])]))}
    ${grupos.length?tabela7(["Autor","Estratégia","Origem","Modo","Dias","Abertos","Medidos","Positivos","Alvo","R médio","Só spread¹"],grupos.map(g=>[esc(nome(g.autor,1)),esc(g.estrategia),g.experimental?"Experimental":"Votação",g.modo==="ia"?"IA":"Local",n7(g.dias),n7(g.abertas),n7(g.fechadas),unit(g.acerto_pct,"%",1),unit(g.alvo_pct,"%",1),r(g.r_medio),r(g.r_medio_so_spread)])):vazio("Nenhuma estratégia registrada com este filtro.")}
    <p class="rodape6">¹ Cenário hipotético que desconsidera custos adicionais. O resultado líquido usa o piso vigente e o spread observado. Planos do mesmo ativo podem se sobrepor entre autores. Não some os resultados como uma carteira investida.</p></section>
    <section class="panel pad">${h7("O que aconteceu após os vetos")}
    ${lista(p.revisores).length?tabela7(["Agente","Avaliações","Abstenções","Vetos","Vetos medidos","Terminou em perda","Terminou em ganho"],p.revisores.map(g=>[esc(nome(g.agente,1)),...[g.avaliacoes,g.abstencoes,g.vetos,g.vetos_medidos,g.vetos_com_perda,g.vetos_com_ganho].map(n7)])):vazio("Os votos serão associados aos desfechos dos planos de pesquisa. Sem votação, nenhum veto será atribuído.")}</section>
    <section class="panel pad">${h7("Histórico da pesquisa",selo7("Últimos 60"))}
    ${hist.length?tabela7(["Fim · BRT","Autor","Ativo","Estratégia","Entrada","Stop","Alvo","Saída","Desfecho","Líquido","Só spread"],hist.map(x=>[dataW7(x.fechamento_s),esc(nome(x.autor,1)),esc(x.simbolo),esc(x.estrategia),precoDemo8(x.entrada),precoDemo8(x.stop),precoDemo8(x.alvo),precoDemo8(x.saida),esc(x.estado),r(x.r),r(x.r_so_spread)])):vazio("Sem desfechos registrados até agora.")}
    </section><section class="panel pad">${h7("Observações sem entrada",selo7("Últimas 60"))}
    ${obs.length?obs.map(x=>`<details class="teseW7"><summary>${esc(x.simbolo)} · ${esc(nome(x.autor,1))} · ${dataW7(x.instante_s)}</summary><p>${esc(x.motivo)}</p><p class="soft">${esc(x.gatilho)} ${esc(x.invalida)}</p></details>`).join(""):vazio("Aqui ficam as leituras sem preço de entrada, stop ou alvo válidos. Não recebem lucro ou perda.")}</section>`;
  }
  principal.addEventListener("change",(ev)=>{
    const el=ev.target;
    if(pagina!=="demo7")return;
    if(el.id==="grupo8")grupo8=el.value;
    else if(el.id==="autor8")autor8=el.value;
    else if(el.id==="etapa8")etapa8=el.value;
    else return;
    atualizarWallet7();
    $(el.id)?.focus({preventScroll:true});
  });
  principal.addEventListener("click",(ev)=>{
    const b=ev.target.closest("[data-par8]");
    if(!b||pagina!=="demo7")return;
    par8=b.dataset.par8;
    atualizarWallet7();
    principal.querySelector('[data-par8][aria-pressed="true"]')?.focus({preventScroll:true});
  });

  // Diferencia uma indicação de preço de uma oferta com as duas pontas.
  function cobertura8(r){
    const ls=disponiveis(r).filter(x=>!x.somente_referencia);
    if(!ls.length)return "";
    const temDupla=d=>num(d.bid)&&num(d.ask)&&d.ask>d.bid&&d.bid>0;
    const count=ls.filter(temDupla).length;
    const fontes=[...new Set(ls.map(d=>d.fonte||"Origem sem nome"))];
    return `<details class="teseW7 cob8"><summary>Compra e venda registradas · ${count} de ${ls.length}</summary>
      ${fontes.map(f=>{
        const op=ls.filter(d=>(d.fonte||"Origem sem nome")===f);
        return `<p class="soft">${esc(f)} · ${op.filter(temDupla).length} de ${op.length} com as duas ofertas</p>`;
      }).join("")}
      <p class="soft">Preço indicativo ajuda na pesquisa. Para simular uma entrada, a mesa ainda verifica horários, custos e espaço até o alvo. Ofertas auxiliares exigem fonte autorizada, como Alpaca IEX ou arquivo local.</p></details>`;
  }
