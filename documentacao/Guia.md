# Mesa intradiária V8.1

## Escolha o ambiente

| Inicializador | Para que serve |
|---|---|
| [Iniciar-Demo.cmd](../Iniciar-Demo.cmd) | Carteira de pesquisa com preços da conta demo. A revisão com IA exige confirmação. O histórico fica separado e a V8 não envia ordens. |
| [Iniciar.cmd](../Iniciar.cmd) | Estudo com fontes públicas. Permite abrir o histórico, rodar os seis analistas, conferir as quatro especialidades e explorar o painel Demo MT5 em separado. |
| [Iniciar-XP-local.cmd](../Iniciar-XP-local.cmd) | Leitura opcional para quem já possui acesso real à XP. As ações brasileiras dependem do terminal. Use **Coletar sem IA**. A verificação de conta real fica restrita a esse fluxo e ao diagnóstico da XP. |

## Acompanhe a Mesa pelo iniciador

O atalho abre a janela no ambiente escolhido e conecta ao serviço local. Use o botão de abertura para acessar o painel no navegador. Na janela de logs, escolha o ambiente que deseja acompanhar e filtre os eventos por origem. Use **Incluir sessões anteriores do servidor** para consultar os últimos 2.000 eventos desse ambiente. O registro começa na primeira abertura com o novo iniciador. As mensagens de conexão do próprio iniciador acompanham a janela atual. Cada linha inclui o horário para você localizar o início de uma coleta, a passagem pelos agentes e o término da rodada.

Fechar o iniciador mantém o serviço e a rodada em andamento. Abra o mesmo atalho para voltar a acompanhá-los. Os registros detalhados de propostas, votos e justificativas continuam disponíveis em **Votação** no painel.

## Teste primeiro com a conta demo

1. Instale o [MetaTrader 5 para Windows](https://www.metatrader5.com/pt/download) e entre na conta de demonstração no próprio programa. O recurso de instalação de aplicativo web do navegador mantém o terminal web. A conexão da V8 é com o executável de 64 bits aberto.
2. Em **Observação do Mercado**, deixe visíveis os símbolos de teste disponíveis. A amostra inclui EURUSD, GBPUSD, USDJPY, USDCAD, USDCHF, AUDUSD, NZDUSD, EURJPY e AUDCAD. PETR4, BOVA11 e VALE3 dependem da oferta da corretora. A V8 preserva a lista do usuário.
3. Abra **Iniciar-Demo.cmd**. Para conferir uma amostra sem salvá-la no histórico de rodadas, abra **Cotações e relógio** e clique em **Ler conta demo**. Confirme as ofertas e as velas de um e cinco minutos. A barra em formação fica de fora. **Limpar dados** descarta a amostra da tela e preserva a carteira.
4. Clique em **Rodada local** para testar as regras no PC com dados do terminal, calendário e notícias públicas. A V8 não envia os dados da demo à IA nesse modo. As seis especialidades avaliam propostas, o Quantitativo mede a estrutura, o Auditor verifica dados, o Advogado do Diabo procura contraprovas e o Professor compara o histórico. O sentimento aqui é uma estimativa baseada nos ticks e na pressão dos preços.
5. A opção **Analisar com IA** só inicia as seis sessões do Codex se existir plano aprovado localmente e a rodada for confirmada. Sem plano, registra a análise local e dispensa o envio. Somente indicadores, planos, preços e contexto de mercado são compartilhados. Os analistas podem retirar uma proposta ou vetá-la. A carteira revalida horários, planos e preços após os pareceres. Mudança de conta interrompe o processo.
6. **Atualizar posições** verifica stops, alvos e vencimento, sem criar entradas. Com posição aberta em qualquer das duas carteiras há uma opção de consulta a cada 30 segundos enquanto a aba estiver visível. Ela vem desligada, pausa com a aba oculta e termina ao sair da seção da demo, perder a conexão ou encerrar as posições. O navegador pode atrasar consultas. Confira novamente perto do vencimento.

## Como ler a decisão

**Coletar sem IA**, no topo do painel geral, salva o retrato do radar público. Não dispara uma rodada da conta demo e não muda sua carteira. Em **Demo MT5 → Rodada local**, os dez perfis trabalham por regras no PC. O modo com IA acrescenta a revisão externa dos seis autores se houver plano elegível. Os quatro especialistas de apoio usam os dados locais.

**Hipóteses** mostra a evolução de cada leitura. Observação registra uma condição. Investigação compara estrutura, custo e possível invalidação. Proposta identifica os níveis a submeter à mesa. Votação registra cinco pareceres por plano apresentado. Os números das fases são cumulativos. O mesmo ativo pode ter hipóteses distintas e seis autores podem produzir até 30 votos. Uma abstenção já impede a unanimidade.

Uma proposta pode chegar à votação com margem insuficiente. Isso permite ver o motivo do veto, mantendo o mínimo de 2R líquidos para a carteira. A análise confronta M1 e M5 com M15, H1 e a atividade no mesmo horário quando disponíveis. O alvo respeita as barreiras observadas. Aumentar artificialmente a distância até o alvo produziria uma relação enganosa.

**Pesquisa** separa propostas rejeitadas, planos experimentais e observações sem níveis. O estudo utiliza preço de entrada, stop, alvo, custos e prazo apenas quando verificáveis. As observações sem entrada não contam como resultado. Um veto seguido de lucro hipotético não prova erro do avaliador. Compare janelas e custos semelhantes. As posições de pesquisa não afetam saldo, exposição ou limite diário.

O Quantitativo procura janelas históricas comparáveis de 30 minutos sem sobreposição. Exige pelo menos 30 desfechos em cinco dias e até 20% de janelas ambíguas para apresentar a estimativa. O spread histórico é aproximado usando o spread proporcional atual. Essa medida não vota. O Professor pode reduzir pela metade o limite de uma combinação com média negativa, usando ao menos 30 encerramentos comparáveis em cinco dias e no máximo um inconclusivo por quatro encerramentos. Nunca eleva o limite base.

Após uma revisão externa, a mesa repete a leitura. Uma troca de conta interrompe a rodada. Uma lacuna, toque de stop ou alvo, mudança de horário ou perda dos níveis avaliados impede a entrada. A carteira e o histórico bruto de velas permanecem no PC.

## Se o painel ficar em Conectando

Abra o iniciador e confira o estado do serviço do ambiente selecionado. Acesse o endereço exibido pelo iniciador e use **Ctrl+F5** para atualizar a aba. Confira a data em **Histórico** e a última análise em **Demo MT5 → Diário**. Um registro da V7 não tem o detalhamento de hipóteses criado na V8. Se a hora do MT5 não for confirmada, use **Atualizar posições** para repetir somente a leitura. A carteira preserva a última marca válida.

## Regras da carteira experimental

- A V8 mantém 10.000 unidades fictícias por conta demo, calculadas por retorno percentual sobre o valor simulado. Isso dispensa a leitura do saldo e não representa o resultado financeiro de lotes reais. Cada R representa o risco inicial daquela operação.
- O prazo é de até 30 minutos. O plano exige cinco avaliações favoráveis sem voto próprio, risco máximo de 0,25% por tese, orçamento diário de 1%, exposição total de 10% e pelo menos 2R líquidos. A confirmação do relógio não dispensa os demais critérios.
- Na compra, a entrada usa o ask e a marcação de saída usa o bid. Na venda, a entrada usa o bid e a marcação usa o ask. A carteira acompanha os ticks a partir da última marca e limita o ganho ao alvo. Um salto contra a posição pode piorar a saída. Custos adicionais completam o piso sem duplicar o spread.
- Uma lacuna permite nova tentativa de recuperação. Se a cobertura continuar insuficiente no vencimento, a operação fica inconclusiva, com risco reservado no dia e fora da taxa de acerto. A consulta de ticks cobre até 35 minutos e tem limites de volume. Uma janela do navegador fechada não monitora a carteira.
- **10 agentes** mostra o parecer por perfil e os resultados de autoria. O resultado financeiro é atribuído somente ao proponente. Avaliações e vetos aparecem à parte. O **Diário** guarda na tela as 30 rodadas e propostas mais recentes e os últimos 50 encerramentos. A memória local preserva os registros completos.
- A carteira usa `dados/demo.sqlite` e o vínculo local `dados/demo.local`. Preserve os dois juntos. A identificação é pseudônima. Alterar a conta cria outro histórico. O painel ao abrir mostra a última carteira salva. Atualize posições para conferir a conta conectada. O banco principal e a carteira demo são independentes.
- Para ver a votação fictícia sem consumir cota, abra [Exemplo.html](../aplicacao/Exemplo.html) e escolha **Votação**.

## Ajuste da diferença de duas horas

A cada leitura a V8 confronta a evolução de ticks de símbolos distintos com o relógio local. Exige pelo menos duas confirmações do mesmo intervalo, em múltiplos de 30 minutos. Com UTC+02:00 confirmado, subtrai 7.200 segundos de ticks e velas antes das comparações. O tempo bruto fica visível. A correção é local e reavaliada a cada consulta. Um desvio observado não comprova o fuso oficial da corretora. Um símbolo sem avanço confirmado, atrasado ou futuro não libera uma entrada. A conta de demonstração de câmbio não comprova acesso aos ativos da B3.

## Entenda o painel

**Central** cruza os finalistas e as seis leituras independentes. Clique em uma célula para abrir o ativo, observar os testes técnicos e ler os motivos de reavaliação. Os dez indicadores mostram atividade e cobertura de cada função. A concordância compara pares de leituras direcionais, sem contabilizar leituras laterais ou incertas como aprovação.

**Estratégias** confere rompimento, reteste, pullback, falso rompimento, retorno à VWAP, reversão à média e gap. Uma leitura pode trazer uma condição com prazo para o próximo retrato manual. A observação de um gatilho, sozinha, não cria uma tese. A aba também preserva uma amostra do fluxo posterior às leituras, quando disponível.

**Banco e XP** separa o inventário completo do banco do estado da fonte na rodada selecionada. **Testar conexão XP** faz um diagnóstico efêmero do terminal real. Use **Demo MT5** para testar com a conta de demonstração. Consultas já encerradas ficam no horário do próprio registro.

## Dados locais e atualizações

- O arquivo `dados/mesa.sqlite` indexa rodadas, evidências, pareceres, leituras, propostas, votos, velas e fluxo. A origem distingue séries da XP e do Yahoo. Conflitos permanecem separados. A cada rodada há sincronização incremental.
- Cada perfil pode consultar até dois registros anteriores do mesmo agente, ativo e versão antes do corte da análise. Uma versão nova começa sem esses casos. A memória entra como contexto. Os critérios continuam fixos.
- **Backup-Banco.cmd** cria uma cópia SQLite verificada em `copias`. **Pesquisar-Banco.cmd** permite buscar no acervo. **Atualizar-Banco.cmd** sincroniza os arquivos. **Arquivar-Parquet.cmd** usa DuckDB para exportar e conferir as séries sem remover os originais.
- Para colocar os backups e o Parquet em outro disco, defina a variável de ambiente `MESA_ARQUIVO_FRIO` antes de abrir a Mesa. Para uma configuração permanente desta cópia, crie `configuracao/discos.local.cmd` com uma linha como `set "MESA_ARQUIVO_FRIO=D:\ArquivoMesa"`. Os bancos de trabalho continuam em `aplicacao/dados`.
- Para migrar ou recuperar a instalação, encerre os processos dos servidores locais e preserve a pasta completa, inclusive `historico`, `dados` e `copias`. A cópia do SQLite cobre apenas o banco principal. O histórico JSON e as séries comprimidas são necessários para reproduzir o painel. Ao trocar o código, use uma nova pasta e mantenha a versão antiga até validar a migração.
- Com menos de 256 MiB livres, o banco restringe a escrita. A próxima sincronização pode recuperar as rodadas gravadas em JSON. Eventos individuais de negociação e livro que existiam apenas na memória podem se perder. Verifique os avisos antes de repetir a coleta.
- A pasta local contém o histórico particular. O ZIP de distribuição parte vazio. Guarde a pasta e o painel fora de serviços de publicação.

## Rodada com fontes públicas

**Depois de coletar, selecione a coleta no Histórico e clique em Analisar esta coleta.** A confirmação mostra a data, a quantidade de finalistas e a cota estimada. A mesa consulta fontes públicas atuais para os símbolos públicos daquela seleção e salva a simulação vinculada à coleta. Os dados do terminal da XP ficam no PC. Na janela pública, a opção **Escolher um novo universo de análise** permite iniciar outra triagem. Todas as rodadas começam por iniciativa sua. A mesa é um simulador local, sem envio de ordens ou monitoramento entre rodadas.

## Comece no Windows

1. Extraia o ZIP inteiro em uma pasta própria. Preserve a instalação anterior e seu histórico. Use Python 3.14 x64 para Windows. Se estiver usando uma extração nova, execute [Instalar-dependencias.cmd](../ferramentas/Instalar-dependencias.cmd) para habilitar o MT5 e o Parquet. A pasta entregue neste PC já contém os módulos. Node.js 24 permite as transmissões públicas por WebSocket. Sem ele, a cobertura fica limitada às alternativas disponíveis.
2. Abra [Iniciar.cmd](../Iniciar.cmd) e use o botão de abertura do painel. O iniciador mostra o endereço local da sessão. Para consultar a última gravação sem iniciar o servidor, abra `aplicacao/Painel.html`.
3. Escolha **Rápido** para um conjunto menor ou **Amplo** para incluir o universo expandido. O progresso acompanha etapas reais e pode parar durante uma consulta longa.
4. Consulte **Histórico** para saber qual registro está selecionado. Reproduzir etapas ou abrir uma simulação salva apenas exibe o que aconteceu naquela rodada.

| Ação | Resultado e consumo |
|---|---|
| **Coletar sem IA** | Consulta fontes, monta a fila e revisita estudos. As integrações com chave ficam desligadas por padrão. Nenhuma sessão de IA ou execução da Apify. |
| **Simular com agentes** | Requer o Codex CLI autenticado. A simulação pode consumir até 21 sessões da sua cota ou até 28 com a segunda votação experimental. Sem finalistas, a mesa dispensa a análise. |
| **Treino → Iniciar treinamento** | Usa o arquivo de séries mais recente com integridade verificada. Processamento local, sem rede, IA ou alteração da carteira. |
| **Social → Apify** | Consulta opcional com prévia local e confirmação própria. O provedor pode cobrar pela execução. Veja [fontes e configuração](Fontes.md). |

## Por que não houve votação

Confira **Votação** na simulação desejada. Abra uma célula de **Leituras por ativo** para consultar o fundamento, o impedimento e o que faria o agente rever a leitura. Em **Pareceres**, abra o autor para conferir sua resposta.

- **Sem finalistas** indica que a triagem não entregou instrumentos para análise. Veja os motivos por símbolo em **Histórico**.
- **Abstenção** indica resposta válida sem tese imediata. **Sem resposta** indica ausência de resposta válida. Uma leitura de alta ou baixa, sozinha, não abre votação.
- **Estudo condicional** aguarda um gatilho. Para buscar novos pareceres após a confirmação, inicie outra simulação dentro do prazo.
- **Tese apresentada** recebe cinco avaliações externas. Cada autor pode propor uma tese e nunca vota na própria. Seis apresentações permitem até 30 votos externos. Quatro de cinco rejeitam a proposta.

Os seis votantes são Escoute, Macro, Notícias, Técnico, Sentimento e Risco. O Quantitativo verifica análogos, o Auditor confere evidências, o Advogado do Diabo formula a contraprova e o Professor acompanha resultados. Esses quatro não votam. Veja a participação em **Agentes**.

## Visão geral → Fila

Clique em um estado para filtrar a lista ou busque o código do ativo. Selecione uma linha para ver o motivo, a origem da oferta, os níveis e o vencimento. **Limpar filtros** recupera a lista completa daquela rodada.

A seleção parte de até 12 candidatos e pode chegar a 20. Prioriza ofertas de compra e venda disponíveis, agenda coberta, estágio do estudo e diversidade. Um ativo com preço indicativo pode receber análise, mas precisa de ofertas válidas para avançar.

| Estado | O que verificar |
|---|---|
| Em formação | Faltam ofertas, estrutura de preços ou espaço líquido até a próxima barreira. |
| Aguardando confirmação | Confira o motivo. Pode faltar um fechamento posterior ao registro, uma série ampliada ou cobertura de agenda. |
| Aguardando entrada | O preço ainda precisa cumprir a regra de toque ou retorno e respeitar o desvio permitido. |
| Pronta para votação | Existe estrutura para apresentar uma tese. Ainda são necessários autor, provas, revalidação e votos. |
| Invalidada | Consulte a causa registrada. Expiração, mudança de praça, toque no stop ou dados ambíguos podem encerrar o plano. |

A fila técnica usa pivôs de 5, 15 e 60 minutos quando há velas completas. Um rompimento condicional pede fechamento de 5 minutos após o registro e nova oferta no retorno ao nível. Os estudos propostos pelos autores seguem a regra gravada, verificada com minutos completos. A proximidade do preço dentro da tolerância não comprova o gatilho.

**Para reavaliar**, faça outra coleta ou simulação com o ativo no universo. A espera conserva os níveis e o vencimento. Um gatilho observado exige nova análise antes de qualquer voto. A mesa não atribui entradas retroativas a esses estudos.

## Visão geral → Critérios

O painel ajuda a localizar bloqueios antes da votação. Confira [os custos e a origem das ofertas](Fontes.md), a distância ao stop, as barreiras e a agenda. A tabela mostra os limites iniciais de [parametros.json](../aplicacao/parametros.json).

| Controle | Configuração inicial |
|---|---|
| Preço e prazo | Cotação de até 90 segundos e vela de 5 minutos sincronizada. [Ofertas auxiliares](Fontes.md) têm limite de 15 segundos. |
| Validade | Até 30 minutos, limitada pela virada do dia em Brasília e pelos 5 minutos finais da sessão informada. A decisão exige ao menos 2 minutos restantes. |
| Retorno e desvio | Mínimo líquido de 2R, em que R representa a perda planejada com custos. Desvio limitado ao menor entre 15 pontos-base e um quarto da distância ao stop. |
| Ruído | Folga do stop no lado de saída de pelo menos o maior entre o spread e 0,25 ATR. O ATR mede a amplitude média das velas de 5 minutos. |
| Risco simulado | Exposição máxima de 10%, perda por tese de até 0,25%, estresse de até 0,5% e orçamento diário de 1%. |

A mesa pode reduzir o risco em períodos de volatilidade, concentração ou perdas recentes. Três perdas simuladas consecutivas no dia bloqueiam novas aprovações.

**Contraprova temporal.** O critério adverso fica registrado antes dos votos. A medição precisa ser posterior à fixação do critério e estar dentro do prazo. Quando depende de um fechamento ainda futuro, pode ficar pendente na revisão. Na decisão, a falta de medição válida ou a confirmação da condição contrária gera veto.

A revisão e o encerramento conferem novamente preços, agenda, evidências e risco conjunto. Uma coleta nova preserva a hora original das provas. Pendência, prova insuficiente ou preço vencido bloqueiam até uma tese unânime. O relatório local `aplicacao/Relatorio.json` contém somente aprovações simuladas e fica em `[]` quando nenhuma passa.

## Visão geral → Professor

Após a simulação, faça outra rodada quando houver seis velas completas de 5 minutos posteriores ao encerramento. O Professor compara a direção indicada à variação entre a abertura e o fim desse período. Exige o mesmo ativo, praça e moeda. Exclui janelas sobrepostas por autor, versão e instrumento. Lacunas ficam pendentes.

A confiança declarada descreve o fundamento da leitura. A taxa de acerto direcional não mede rentabilidade. O Professor avalia separadamente os planos técnicos prontos sem aprovação, usando séries de um minuto e os custos e limites originais. Consulte **Carteira fantasma** para os desfechos simulados.

## Experimentos

**Treino** compara metas de 2R, 1,8R e 1,5R em 15, 30, 60 e 120 minutos, com pivôs de 5 ou 15 minutos. O estudo reserva cinco datas iniciais por ativo e exige 120 minutos posteriores completos para comparar os mesmos horários. Usa fechamento como aproximação da cotação, entrada na abertura seguinte e estresse com custos 50% maiores. Confira a cobertura antes de interpretar diferenças.

**Laboratório** separa a política experimental da decisão principal. A segunda votação é opcional. O Professor e os testes históricos não promovem regras, alteram os limites ou aprovam teses automaticamente. Consulte [a verificação da versão](Verificacao.md) para reproduzir os testes e conferir o iniciador.
