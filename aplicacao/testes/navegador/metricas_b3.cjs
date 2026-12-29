// Cenários sintéticos para as métricas do painel público. Nenhuma fonte externa é consultada.
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');

const caminho = resolve(__dirname, '../../assets/paginas/mercado/metricas_b3.js');
const contexto = vm.createContext({});
vm.runInContext(readFileSync(caminho, 'utf8'), contexto);
const calcular = contexto.calcularB3;
const instante = '2026-04-10T17:30:08Z';
const fim5m = '2026-04-10T17:30:00Z';
const corte = '2026-04-10T17:30:10Z';

function acao(simbolo, outros = {}) {
  return {simbolo, classe: 'acao_br', moeda: 'BRL', fonte: 'Fonte sintética', valido: true,
    preco: 100, fechamento_anterior: 100, instante, fim_5m: fim5m, sessao: 'regular',
    ...outros};
}
function registro(ativos, outros = {}) {
  return {id: 'c', modo: 'coleta', inicio: corte, politica: {idade_max_s: 90},
    mercado: Object.fromEntries(ativos.map(q => [q.simbolo, q])), ...outros};
}
function oferta(outros = {}) {
  return {simbolo: 'TEST3.SA', moeda: 'BRL', bid: 99.98, ask: 100.02,
    fonte: 'Ofertas sintéticas', instante, ...outros};
}

test('o universo observado é o da origem e a continuação apenas marca revalidação', () => {
  const obs = acao('TEST3.SA', {valido: false, sessao: 'fora', motivo: 'Fora da sessão.'});
  const origem = registro([obs, acao('OUTR4.SA')], {fila6: {finalistas: ['OUTR4.SA']}});
  const sim = registro([acao('BTC-USD', {classe:'cripto'})], {id:'s', modo:'simulacao',
    origem_coleta:'c', continuacao8:{revalidados:['OUTR4.SA']}});
  const conta = calcular(sim, [origem, sim]);
  assert.equal(conta.retrato, origem);
  assert.ok(conta.origemVinculada);
  assert.equal(conta.resumo.total, 2);
  assert.equal(conta.resumo.elegiveis, 1);
  assert.equal(conta.resumo.finalistas, 1);
  assert.equal(conta.linhas[0].reavaliado, true);
  assert.equal(conta.linhas[1].reavaliado, false);
  assert.equal(conta.linhas[1].preco, 100);
  assert.equal(conta.linhas[1].motivo, 'Fora da sessão.');
});

test('não usa outras coletas nem incorpora cotação futura ao histórico', () => {
  const semOrigem = registro([acao('ATUA3.SA')], {origem_coleta:'ausente', id:'atual', modo:'simulacao'});
  const posterior = registro([acao('FUTU3.SA')], {id:'ausente', inicio:'2026-04-11T17:30:00Z'});
  const conta = calcular(semOrigem,[posterior, registro([acao('ERRO3.SA')])]);
  assert.ok(conta.origemAusente);
  assert.equal(conta.linhas[0].simbolo, 'ATUA3.SA');
  assert.equal(conta.resumo.total, 1);
  const futuro = calcular(registro([acao('TEST3.SA',{instante:'2026-04-10T17:31:00Z'})])).linhas[0];
  assert.equal(futuro.preco,null);
  assert.equal(futuro.elegivel,false);
});

test('amplitude compara com o fechamento anterior do mesmo pregão observado e exclui a referência', () => {
  const ativos = [
    acao('ALTA3.SA',{preco:110}), acao('BAIX3.SA',{preco:80}),
    acao('ESTA4.SA'), acao('SEMF3.SA',{fechamento_anterior:0}),
    acao('ANTI4.SA',{instante:'2026-04-08T20:00:00Z',preco:110}),
    acao('BOVA11.SA',{somente_referencia:true}),
    acao('IBOV.SA',{somente_referencia:true}),
    acao('AAPL',{classe:'acao_us'}), acao('NOVO3.SA',{instante:null})
  ];
  const {linhas,resumo,referencia} = calcular(registro(ativos));
  assert.equal(resumo.total,6);
  assert.equal(resumo.comPreco,5);
  assert.equal(resumo.dia,'2026-04-10');
  assert.equal(resumo.comparaveis,3);
  assert.equal(resumo.altas,1);
  assert.equal(resumo.baixas,1);
  assert.equal(resumo.estaveis,1);
  const antiga = linhas.find(l => l.ticker === 'ANTI4');
  assert.equal(antiga.variacaoDiaPct,10);
  assert.equal(antiga.diaPreco,'2026-04-08');
  assert.equal(antiga.elegivel,false);
  assert.equal(referencia.ticker,'BOVA11');
  const noturno = calcular(registro([acao('NOIT3.SA',{instante:'2026-04-11T01:10:00Z'})],
    {inicio:'2026-04-11T02:00:00Z'}));
  assert.equal(noturno.resumo.dia,'2026-04-10');
});

test('força relativa pede BOVA11, relógios comparáveis e valor calculado pelo motor', () => {
  const a = acao('TEST3.SA',{variacao_15m_pct:1.5,benchmark:'BOVA11.SA',forca_relativa:1,volume_relativo:0});
  const b = acao('BOVA11.SA',{somente_referencia:true,variacao_15m_pct:0.5});
  const ver = (acao1,ref) => calcular(registro([acao1,ref])).linhas[0];
  const l = ver(a,b);
  assert.equal(l.forca15mPp,1);
  assert.equal(l.variacao15mPct,1.5);
  assert.equal(l.volumeRelativo,0);
  assert.equal(ver(a,{...b, fim_5m:'2026-04-10T17:25:00Z'}).forca15mPp,null);
  assert.equal(ver({...a,forca_relativa:null},b).forca15mPp,null);
  assert.equal(ver({...a,benchmark:'SPY'},b).forca15mPp,null);
  assert.equal(ver({...a,fim_5m:null},b).volumeRelativo,null);
  assert.equal(ver({...a,fim_5m:null},b).variacao15mPct,null);
});

test('spread usa duas pontas da mesma fonte, recentes no corte e coerentes com o preço', () => {
  const a=acao('TEST3.SA',{bid:99.98,ask:100.02,oferta6:oferta()});
  const med = q => calcular(registro([q])).linhas[0];
  assert.ok(Math.abs(med(a).spreadPb - 4) < 1e-8);
  const mt5 = oferta({bid_em:instante,ask_em:instante});
  assert.ok(med({...a,oferta6:null,oferta7:mt5}).spreadPb > 0);
  assert.equal(med({...a,oferta6:null,oferta7:{...mt5,bid_em:'2026-04-10T17:29:45Z'}}).spreadPb,null);
  assert.equal(med(a).ofertaEm,instante);
  assert.equal(med(a).fonteOferta,'Ofertas sintéticas');
  for (const q of [
    {...a, ask:null}, {...a, ask:99.98, oferta6:oferta({ask:99.98})},
    {...a, sessao:'fora'}, {...a, oferta6:null},
    {...a, instante:'2026-04-10T17:29:30Z'},
    {...a, oferta6:oferta({instante:'2026-04-10T17:29:30Z'})},
    {...a, oferta6:oferta({instante:'2026-04-10T17:31:00Z'})},
    {...a, oferta6:oferta({simbolo:'OUTR3.SA'})}, {...a, oferta6:oferta({bid:99.97})}
  ]) assert.equal(med(q).spreadPb,null);
});

test('histórico antigo e rodada vazia retornam indisponibilidade em vez de zero artificial', () => {
  assert.equal(calcular(null).resumo.total,0);
  const {linhas,resumo} = calcular(registro([acao('TEST3.SA',{fechamento_anterior:undefined,
    sessao:undefined,valido:false,motivo:'Fora da sessão informada pela fonte.'})]));
  assert.equal(linhas[0].sessao,'fora');
  assert.equal(linhas[0].variacaoDiaPct,null);
  assert.equal(linhas[0].volumeRelativo,null);
  assert.equal(resumo.comparaveis,0);
});

const historicoB3 = contexto.resultadoPesquisaB3;
function simEstudo(id, estudos, mudancas = {}) {
  return {id, modo:'simulacao', fim:'2026-04-10T16:00:00Z', estudos, ...mudancas};
}
function estudo(id, r, principal, mudancas = {}) {
  return {id, r, principal, simbolo:'TEST3.SA', classe:'acao_br', estado:'prazo',
    categoria:principal ? 'Aprovada' : 'Risco', inicio_observado:'2026-04-10T16:01:00Z',
    fim_observado:'2026-04-10T16:30:00Z', apurado_em:'2026-04-10T16:35:00Z', ...mudancas};
}
const cortePesquisa = {id:'corte',modo:'coleta',fim:'2026-04-10T17:00:00Z'};

test('pesquisa agrega R líquidos positivos, perdas e zeros e separa planos rejeitados', () => {
  const positiva = estudo('t1',2,true);
  const a = simEstudo('a',[positiva,{...positiva},estudo('t2',-1,true),estudo('t3',0,true)]);
  const b = simEstudo('b',[estudo('t1',-0.5,false)]);
  for (const rodada of [a,b]) Object.defineProperty(rodada,'mercado',{
    get() { throw Error('não deve abrir fotos históricas'); }
  });
  const x = historicoB3(cortePesquisa,[a,b,a,cortePesquisa]);
  assert.equal(x.rodadasAnalisadas,2);
  assert.equal(x.aprovadas.liquidadas,3);
  assert.equal(x.aprovadas.positivas,1);
  assert.equal(x.aprovadas.mediaR,1/3);
  assert.equal(x.aprovadas.taxaPositivasPct,100/3);
  assert.equal(x.rejeitadas.liquidadas,1);
  assert.equal(x.rejeitadas.positivas,0);
  assert.equal(x.rejeitadas.mediaR,-0.5);
  assert.equal(x.rejeitadas.taxaPositivasPct,0);
});

test('corte histórico exclui apurações e desfechos futuros, ambiguidades e amostras fictícias', () => {
  const verificacoes = [
    {apurado_em:'2026-04-10T18:00:00Z'}, {fim_observado:'2026-04-10T16:50:00Z'},
    {inicio_observado:'2026-04-10T15:59:00Z'}, {fim_observado:null}, {apurado_em:'2026-04-10T16:55:00'},
    {estado:'ambiguo'}, {estado:'gap'}, {estado:'sem_entrada'}, {categoria:'Operacional'},
    {simbolo:'BOVA11.SA'}, {classe:'acao_us'}, {simbolo:'AAPL'}, {principal:null}, {r:null}
  ];
  const casos = verificacoes.map((v,i) => estudo('invalida'+i,3,true,v));
  const sim = simEstudo('s',[...casos,estudo('duplicada',1,true),estudo('duplicada',-1,true)]);
  const ficticia = simEstudo('d',[estudo('s',2,true)],{modo:'demonstracao'});
  const futura = simEstudo('f',[estudo('s',2,true)],{fim:'2026-04-12T13:00:00Z'});
  for (const selecao of [cortePesquisa, ficticia]) {
    const x = historicoB3(selecao,[sim,ficticia,futura]);
    assert.equal(x.aprovadas.liquidadas,0);
    assert.equal(x.aprovadas.mediaR,null);
    assert.equal(x.aprovadas.taxaPositivasPct,null);
    assert.equal(x.rejeitadas.mediaR,null);
  }
});

test('pesquisa respeita a janela de 40 registros disponíveis até o corte', () => {
  const velha = simEstudo('primeira',[estudo('t1',3,true)]);
  const demais = Array.from({length:39},(_,i)=> ({id:'c'+i,modo:'coleta',fim:'2026-04-10T16:54:00Z'}));
  assert.equal(historicoB3(cortePesquisa,[velha,...demais]).aprovadas.liquidadas,0);
});
