// Indicadores descritivos da B3 no instante de um retrato salvo.
// A aba pode consultá-los sem reabrir a coleta, o MT5 ou os agentes.
const diaPregaoB3 = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit'
});

function calcularB3(rodada, historico = []) {
  const hora = valor => typeof valor === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/i.test(valor) ? Date.parse(valor) : NaN;
  const positivo = valor => Number.isFinite(valor) && valor > 0;
  const origemId = rodada?.origem_coleta;
  // Procura apenas o vínculo explícito. Outra coleta, ainda que mais recente,
  // pode conter informações que os autores não tinham ao decidir.
  const origem = origemId && historico.find(r => r.id === origemId && r.modo === 'coleta' &&
    hora(r.inicio) <= hora(rodada.inicio));
  const retrato = origem || rodada || null;
  const mercado = retrato?.mercado || {};
  const corte = hora(retrato?.inicio);
  const listaFinal = retrato?.fila6?.finalistas;
  const finalistas = Array.isArray(listaFinal) ? new Set(listaFinal) : null;
  const reavaliados = new Set(rodada?.continuacao8?.revalidados || []);
  const limite = retrato?.politica?.idade_max_s;
  const maxIdade = Number.isFinite(limite) && limite >= 0 ? limite : null;
  const ref = mercado['BOVA11.SA'];

  function linha(simbolo, q, referencia = false) {
    const instante = hora(q.instante);
    const datado = Number.isFinite(instante) && instante <= corte;
    const preco = datado && positivo(q.preco) && q.moeda === 'BRL' ? q.preco : null;
    const diaPreco = preco !== null ? diaPregaoB3.format(instante) : null;
    const idadeS = datado ? Math.ceil((corte - instante) / 1000) : null;
    const noPrazo = idadeS !== null && (maxIdade === null || idadeS <= maxIdade);
    const sessao = q.sessao || (String(q.motivo || q.erro).includes('Fora da sessão') ? 'fora' : 'indisponivel');
    const elegivel = !referencia && q.valido === true && preco !== null && noPrazo && sessao !== 'fora';
    const fim = hora(q.fim_5m);
    const velaFechada = preco !== null && Number.isFinite(fim) && fim <= instante &&
      diaPregaoB3.format(fim) === diaPreco;
    const variacao15mPct = velaFechada && Number.isFinite(q.variacao_15m_pct) ? q.variacao_15m_pct : null;
    const variacaoDiaPct = preco !== null && positivo(q.fechamento_anterior) ?
      100 * (preco - q.fechamento_anterior) / q.fechamento_anterior : null;
    // O coletor exige 21 volumes completos e mediana positiva. Zero é uma medida válida.
    const volumeRelativo = velaFechada && Number.isFinite(q.volume_relativo) &&
      q.volume_relativo >= 0 ? q.volume_relativo : null;
    // O motor registra a força relativa somente após comparar velas fechadas
    // sincronizadas. Uma variação isolada do ETF não substitui essa comparação.
    const tRef = hora(ref?.instante);
    const comparar = !referencia && variacao15mPct !== null && q.benchmark === 'BOVA11.SA' &&
      ref?.moeda === 'BRL' && positivo(ref.preco) && Number.isFinite(ref.variacao_15m_pct) &&
      noPrazo && tRef <= corte && (maxIdade === null || corte - tRef <= maxIdade * 1000) &&
      hora(ref.fim_5m) === fim && fim <= tRef && Number.isFinite(q.forca_relativa);
    // O preço de um negócio antigo pode seguir visível para pesquisa. As
    // pontas só qualificam o spread se tiverem fonte, horário e par válido.
    const oferta = q.oferta7 || q.oferta6;
    const tOferta = hora(oferta?.instante);
    const recente = t => Number.isFinite(t) && t <= corte && corte - t <= 15000;
    // No MT5 o horário agregado corresponde ao lado mais recente do book.
    const ladosRecentes = !q.oferta7 ||
      (recente(hora(oferta.bid_em)) && recente(hora(oferta.ask_em)));
    const comOferta = preco !== null && noPrazo && idadeS <= 15 && sessao !== 'fora' && oferta?.fonte &&
      oferta.simbolo === simbolo && oferta.moeda === 'BRL' && recente(tOferta) &&
      ladosRecentes && positivo(q.bid) && positivo(q.ask) &&
      oferta.bid === q.bid && oferta.ask === q.ask && q.ask > q.bid && q.bid <= preco && preco <= q.ask &&
      q.ask - q.bid <= preco * 0.005;
    return {
      simbolo, ticker: simbolo.replace(/\.SA$/, ''), instrumento: q.instrumento || null,
      preco, diaPreco, instante: Number.isFinite(instante) ? q.instante : null,
      fonte: q.fonte || null, sessao, idadeS, elegivel,
      finalista: !referencia && (finalistas ? finalistas.has(simbolo) : q.selecionado === true),
      reavaliado: !referencia && reavaliados.has(simbolo),
      motivo: elegivel ? '' : q.motivo || q.erro || (preco === null ? 'Preço ou horário indisponível.' :
        !noPrazo ? 'Preço desatualizado no corte.' : 'Elegibilidade não confirmada.'),
      variacaoDiaPct, variacao15mPct, forca15mPp: comparar ? q.forca_relativa : null,
      volumeRelativo, fim5m: velaFechada ? q.fim_5m : null,
      spreadPb: comOferta ? 20000 * (q.ask - q.bid) / (q.ask + q.bid) : null,
      bid: comOferta ? q.bid : null, ask: comOferta ? q.ask : null,
      ofertaEm: comOferta ? oferta.instante : null, fonteOferta: comOferta ? oferta.fonte : null
    };
  }

  const linhas = Object.entries(mercado)
    .filter(([s, q]) => q?.classe === 'acao_br' && !q.somente_referencia && s !== 'BOVA11.SA')
    .map(([s, q]) => linha(s, q)).sort((a, b) => a.simbolo.localeCompare(b.simbolo));
  const dia = linhas.reduce((maisRecente, l) => l.diaPreco && (!maisRecente || l.diaPreco > maisRecente) ?
    l.diaPreco : maisRecente, null);
  // Amplitude do universo observado, sem misturar pregões nem contar dado ausente como estabilidade.
  const resumo = { total: linhas.length, comPreco: 0, elegiveis: 0, finalistas: 0, comOferta: 0,
    altas: 0, baixas: 0, estaveis: 0, comparaveis: 0, dia };
  for (const l of linhas) {
    if (l.preco !== null) resumo.comPreco++;
    if (l.elegivel) resumo.elegiveis++;
    if (l.finalista) resumo.finalistas++;
    if (l.spreadPb !== null) resumo.comOferta++;
    if (l.variacaoDiaPct === null || l.diaPreco !== dia) continue;
    resumo.comparaveis++;
    if (l.variacaoDiaPct > 0) resumo.altas++;
    else if (l.variacaoDiaPct < 0) resumo.baixas++;
    else resumo.estaveis++;
  }
  return {retrato, origemVinculada: Boolean(origem), origemAusente: Boolean(origemId && !origem),
    linhas, referencia: ref?.classe === 'acao_br' ? linha('BOVA11.SA', ref, true) : null, resumo};
}

// Estudos da carteira fantasma nas até 40 rodadas disponíveis no painel.
// Acessa metadados e estudos. As fotografias pesadas de mercado ficam fechadas.
// Cada R já incorpora o custo do plano no cálculo de desfecho do motor.
function resultadoPesquisaB3(rodada, historico = []) {
  const hora = valor => typeof valor === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/i.test(valor) ? Date.parse(valor) : NaN;
  const corte = rodada?.fim || rodada?.inicio || null;
  const ate = hora(corte);
  const grupo = () => ({liquidadas: 0, positivas: 0, mediaR: null, taxaPositivasPct: null});
  const resumo = {aprovadas: grupo(), rejeitadas: grupo(), rodadasAnalisadas: 0, corte};
  if (!Number.isFinite(ate) || !['coleta', 'simulacao'].includes(rodada?.modo)) return resumo;

  const janela = new Map();
  for (const r of [...historico, rodada]) {
    if (r?.id && ['coleta', 'simulacao'].includes(r.modo) && hora(r.fim) <= ate)
      janela.set(r.id, r);
  }
  const recentes = Array.from(janela.values()).sort((a,b) => hora(a.fim) - hora(b.fim)).slice(-40);
  const liquidados = new Set(['alvo', 'stop', 'prazo']);
  const somaR = {aprovadas: 0, rejeitadas: 0};

  for (const r of recentes) {
    if (r.modo !== 'simulacao' || String(r.versao || '').includes('exemplo')) continue;
    resumo.rodadasAnalisadas++;
    const fimRodada = hora(r.fim);
    const porTese = new Map();
    for (const e of Array.isArray(r.estudos) ? r.estudos : []) {
      if (!e?.id || !/^[A-Z0-9]{4}\d{1,2}\.SA$/.test(e.simbolo) ||
          e.classe !== 'acao_br' || e.simbolo === 'BOVA11.SA' || e.somente_referencia) continue;
      const apurado = hora(e.apurado_em);
      if (!Number.isFinite(apurado) || apurado > ate) continue;
      // A pergunta sobre um corte histórico só admite evidência que já estava
      // apurada naquele corte. Uma revisão posterior não reescreve a leitura.
      const anterior = porTese.get(e.id);
      if (anterior === undefined) porTese.set(e.id, e);
      else if (anterior !== null && ['simbolo','principal','categoria','estado','r','inicio_observado',
          'fim_observado','apurado_em'].some(chave => anterior[chave] !== e[chave])) {
        // Resultados incompatíveis para o mesmo ID na mesma rodada são inconclusivos.
        porTese.set(e.id, null);
      }
    }
    for (const e of porTese.values()) {
      if (!e || typeof e.principal !== 'boolean' || e.categoria === 'Operacional' ||
          !liquidados.has(e.estado) || !Number.isFinite(e.r)) continue;
      const inicio = hora(e.inicio_observado), fim = hora(e.fim_observado);
      if (!(fimRodada <= inicio && inicio < fim && fim <= hora(e.apurado_em))) continue;
      const nome = e.principal ? 'aprovadas' : 'rejeitadas';
      resumo[nome].liquidadas++;
      if (e.r > 0) resumo[nome].positivas++;
      somaR[nome] += e.r;
    }
  }
  for (const nome of ['aprovadas','rejeitadas']) {
    const g = resumo[nome];
    if (!g.liquidadas) continue;
    g.mediaR = somaR[nome] / g.liquidadas;
    g.taxaPositivasPct = 100 * g.positivas / g.liquidadas;
  }
  return resumo;
}
