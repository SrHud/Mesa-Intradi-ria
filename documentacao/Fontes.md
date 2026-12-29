# Fontes da V8

A configuração inicial usa consultas públicas sem chave. As fontes com credenciais e as execuções da Apify são opcionais. Para testar os canais públicos separadamente, execute [Verificar-Fontes.cmd](../ferramentas/Verificar-Fontes.cmd). Para analisar os dados da rodada, abra **Social → Qualidade** e **Histórico** no [painel local](../Iniciar.cmd).

Verifique a hora informada pela fonte, o ativo, a sessão e o motivo de cada exclusão. Uma resposta rápida pode trazer um preço antigo. Uma fonte sem publicações no intervalo e uma consulta que falhou são situações distintas. Uma falha de cobertura nunca conta como confirmação.

## MetaTrader para Windows

A [ponte oficial em Python](https://www.mql5.com/pt/docs/python_metatrader5/mt5initialize_py) usa o executável do terminal no Windows. Consulte a [lista de plataformas da XP](https://www.xpi.com.br/plataformas/?lang=pt) para conferir os acessos disponíveis na sua conta. A habilitação e a licença de uso de cotações são independentes da V8.

- **Demo MT5** usa exclusivamente uma [conta de demonstração](https://www.mql5.com/pt/docs/constants/environment_state/accountinformation) conectada. Lê ofertas visíveis e séries [a partir da posição 1](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyratesfrompos_py) e exibe o desvio bruto do relógio. A amostra avulsa não produz propostas. A carteira experimental, separada do banco principal, pode criar posições locais após validação. **Iniciar-Demo.cmd** bloqueia no servidor as rotas de rodada, de diagnóstico real e de Apify.
- **XP local** requer um único terminal de 64 bits aberto com conta real da XP em BRL. Em caso de vários terminais, use `MESA_MT5_EXECUTAVEL` com o caminho completo do executável correspondente. Exiba os papéis e o BOVA11 em Observação do Mercado. Rode [Diagnosticar-XP.cmd](../ferramentas/Diagnosticar-XP.cmd) e use [Iniciar-XP-local.cmd](../Iniciar-XP-local.cmd) para uma coleta sem IA. A V8 lê a identificação da sessão para validar a corretora e detectar troca de conta, sem gravar nome, número, saldo ou senha no painel.
- Em modo XP, a B3 usa exclusivamente a ponte. Se ela falhar, os papéis brasileiros ficam indisponíveis. O motor exige [ticks](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py) de negócio e oferta com relógios separados de até 15 segundos, horário coerente, preços compatíveis e séries M1 e M5 consistentes. A janela interna conservadora cobre 10h a 16h55 de Brasília, com início às 10h05 para BOVA11. O terminal não prova a ausência de leilões extraordinários.
- Quantidades do livro são opcionais com `MESA_MT5_BOOK=1` e acesso adequado. A análise externa da XP fica desligada nos inicializadores entregues. Qualquer integração futura exige verificar as permissões do provedor. O modo demo usa dez mandatos próprios e só consulta o Codex com confirmação.
- A cotação pode mudar durante a análise. A V8 consulta o fluxo no fim e conserva a leitura posterior separada da usada pelos autores. Se uma nova vela fechou durante a coleta, há uma tentativa dirigida aos símbolos afetados.

## Contexto da carteira demo

A mesa verifica o [calendário do Forex Factory](https://www.forexfactory.com/calendar), a [agenda mensal do Fed](https://www.federalreserve.gov/newsevents/calendar.htm) para dólar e o [RSS do FXStreet](https://www.fxstreet.com/rss/news). Os endereços públicos são fixos. O terminal não fornece identificação para essas consultas. Cobertura ausente, feriados ou eventos de impacto médio e alto podem impedir uma posição. A notícia precisa de publicação recente, horário válido e ligação com o instrumento. Títulos não são prova de causalidade.

A [API de ticks](https://www.mql5.com/pt/docs/python_metatrader5/mt5copyticksrange_py) documenta horários UTC. A V8 testa a aderência do servidor na própria consulta e verifica se o primeiro e o último tick de cada trecho correspondem às marcas observadas. A correção não altera o Windows, o programa da corretora ou o conector da conta real.

O leitor compara os [campos de cada tick](https://www.mql5.com/pt/docs/constants/structures/mqltick) e as mudanças de ofertas nos canais ALL e INFO. O histórico tem de coincidir com a última marca de cada posição. O servidor dispõe de até cinco segundos para observar avanços nos símbolos. Sem confirmação suficiente a mesa preserva a carteira.

A V8 consulta também as agendas públicas do BCE e do Banco da Inglaterra. Quando há ativos brasileiros disponíveis na demo, tenta incluir CVM, IBGE, Copom, InfoMoney e Agência Brasil. Distingue cobertura válida sem evento de indisponibilidade. Uma notícia repetida não se torna confirmação independente. O contexto social da demo aproveita agregados locais quando disponíveis. A ausência desses dados não é sentimento neutro. A demo não dispara buscas pagas.

O histórico de até 1.800 velas M5 por instrumento fica no processo local. O recorte da IA tem no máximo 24 velas por período, preços, indicadores, contexto público, níveis e resumos de casos comparáveis. A integração descarta identificador da conta, saldo, chave local e sequências completas de ticks no recorte.

## Preços e ofertas públicas

- **Cripto** usa a Coinbase para preços à vista. Os fluxos públicos de Coinbase e Kraken funcionam durante a rodada. A comparação exige observações contemporâneas. Divergências e marcas de tempo futuras impedem o uso do dado.
- **Ações, câmbio e commodities** usam o Yahoo Finance no radar. Uma cotação isolada permite estudo indicativo. Para validar a execução simulada, a mesa exige as duas pontas, a compra disponível no mercado (`bid`) e a venda (`ask`). Uma entrada comprada usa o `ask` e verifica o stop no `bid`. Na venda, os lados se invertem.
- **Referências** ajudam a interpretar o mercado. Séries contínuas de ouro e WTI permanecem referências sem contrato definido. Um ETF representa o próprio instrumento e pode se comportar de maneira diferente do ativo acompanhado.

A V8 preserva as ofertas nativas. Se ambas faltarem, tenta primeiro a IEX quando habilitada e depois o arquivo local. Uma oferta auxiliar nunca renova a hora do negócio original, completa uma ponta isolada ou libera um preço inválido, divergente ou de referência.

### Alpaca IEX

Para habilitar, defina `MESA_ALPACA=1`, `APCA_API_KEY_ID` e `APCA_API_SECRET_KEY` no ambiente antes de abrir o servidor. A consulta de ações americanas em USD usa o feed IEX com cobertura parcial. O último negócio comparável e a oferta dupla são verificados separadamente. A oferta exige quantidades positivas dos dois lados e rejeita códigos de bolsa incompatíveis com IEX.

**Regra das ofertas auxiliares.** O negócio principal e a oferta precisam ter entre 0 e 15 segundos de idade na verificação. O preço deve estar entre as duas pontas, com `bid < ask` e spread de até 50 pontos-base sobre o preço. Símbolo, moeda e classe devem corresponder ao instrumento. Uma oferta vencida na decisão perde a validade mesmo que tenha passado na triagem.

### Arquivo local opcional

Use uma fonte de dados autorizada para ações brasileiras, americanas ou câmbio. Configure seu exportador para gravar `dados/ofertas6.json` em UTF-8, até 512 KiB. Grave primeiro um arquivo temporário na mesma pasta e substitua o destino de uma só vez. A V8 lê esse arquivo durante a rodada. Ela não instala nem executa um exportador.

Exemplo fictício do arquivo inteiro, apenas para ilustrar o formato

```json
[
  {
    "simbolo": "PETR4.SA",
    "moeda": "BRL",
    "fonte": "Corretora B3",
    "instante": "2026-12-28T14:30:00Z",
    "bid": 35.01,
    "ask": 35.02
  }
]
```

Use exatamente esses seis campos, uma linha de dados por símbolo, preços numéricos positivos e a hora real da oferta em UTC. O código precisa coincidir com o radar. Símbolos repetidos são descartados. A origem é declarada por você. O nome `Alpaca IEX` é reservado ao conector. Não inclua credenciais nem substitua a hora da oferta pelo relógio do computador.

## Custos da simulação

Em [parametros.json](../aplicacao/parametros.json), edite apenas o conteúdo de `custos6` se tiver valores conferidos. Cada ponto-base equivale a 0,01%. A regra do símbolo tem prioridade sobre a praça. A praça corresponde à fonte principal do preço, mesmo quando a oferta veio de outro canal. Sem regra específica, aplicam-se o piso da classe e o spread observado.

Exemplo fictício do valor de `custos6`, sem relação com tarifas atuais dos provedores

```json
{
  "simbolos": {
    "BTC-USD": {"entrada_bps": 20, "saida_bps": 20, "deslizamento_bps": 3}
  },
  "pracas": {
    "Coinbase Exchange": {"entrada_bps": 25, "saida_bps": 25, "deslizamento_bps": 4}
  }
}
```

Informe taxas de entrada e saída e o deslizamento previsto para a operação inteira. O cálculo adiciona um spread completo uma única vez e usa o maior valor entre essa soma e o piso. Os pisos iniciais em pontos-base são 12 para ações brasileiras, 8 para americanas, 40 para cripto, 5 para câmbio e 15 para commodities. Sem as duas pontas, o custo permanece indicativo. Esses valores modelam uma simulação e não são cobranças das APIs.

## Agenda e notícias

| Fonte | Cobertura e contingência |
|---|---|
| [Meta Selic do BCB](https://dadosabertos.bcb.gov.br/dataset/432-taxa-de-juros---meta-selic-definida-pelo-copom) | Se a série diária 432 devolver HTTP 304 sem observação, repete uma vez com intervalo menor e a mesma data final. Aceita referência de hoje ou ontem em Brasília. Valor inválido, conflito na mesma data ou ausência de referência válida deixam a leitura indisponível. |
| [BLS](https://www.bls.gov/schedule/2027/) | A alternativa é o [Fed de Nova York](https://www.newyorkfed.org/research/calendars/nationalecon_cal.html) com grade mensal validada para emprego, vagas, CPI e PPI. Uma grade vazia ou de um só mês para um período que cruza a virada em Nova York é insuficiente. Sem cobertura de ambos, há bloqueio até em cripto. |
| [BCE](https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html), BoE e [EIA](https://www.eia.gov/petroleum/supply/weekly/schedule.php) | EUR/USD e GBP/USD exigem a agenda do respectivo banco. USO e CL=F exigem cobertura atual da EIA. Se o Python não localizar o emissor do certificado do BCE, há alternativa pelo Windows com validação HTTPS. |
| [CoinDesk](https://www.coindesk.com/coindesk-news/2021/09/17/coindesk-rss) | O RSS pode ser reutilizado por até três minutos sem mudar a hora original. A pausa após HTTP 429 sobrevive ao reinício. [Cointelegraph](https://cointelegraph.com/rss) e [Decrypt](https://decrypt.co/feed) aparecem como canais separados. |
| Fed, BCB e empresas | O [RSS de discursos do Fed](https://www.federalreserve.gov/feeds/feeds.htm) cobre 48 horas. Os canais de vídeo têm diagnóstico próprio. Confira documentos originais, incluindo o [IPE da CVM](https://dados.cvm.gov.br/dataset/cia_aberta-doc-ipe), de atualização semanal. |

A mesa também confere Fed, Copom e IBGE conforme o instrumento. A reserva de calendários do BLS e da EIA foi conferida em 28/12/2026 e expira em 31/12/2027. Permite alertas e vetos, sem substituir cobertura atual. O erro da fonte original continua visível.

## Radar social

Em **Social → Menções**, o [ApeWisdom](https://apewisdom.io/api/) compara agregados de 24 horas. O [Bluesky](https://bsky.network/docs/jetstream/) observa apenas a janela pública de dez segundos. O X, se habilitado, fornece contagens por minuto. Os canais têm janelas diferentes e não devem ser somados como uma medida única.

No Reddit, o saldo direcional exige ao menos 20 mensagens, 75% distintas e dez declarações explícitas em textos diferentes. A heurística pode errar com ironia e repetição. Use **Notícias** para verificar origem e horário e **Resultados** para acompanhar movimentos posteriores em 5, 15 e 30 minutos. Uma pista social pode motivar pesquisa. A mesa ainda exige evidência primária do fato.

## Conectores opcionais

Defina variáveis de ambiente no Windows antes de iniciar o painel. Se já estiver aberto, feche o servidor e execute [Iniciar.cmd](../Iniciar.cmd) na sessão com as opções. Guarde as chaves fora dos arquivos da mesa. Confira cotas, direitos de uso e preços antes de habilitar cada integração.

| Opção | Efeito |
|---|---|
| `MESA_FLUXO=0` | Desativa a transmissão de cripto. |
| `MESA_1M_PEDIDOS`, `MESA_1M_SEGUNDOS`, `MESA_SERIES5=0` | Ajustam os limites de consultas extras de lacunas de um minuto ou desligam a extensão. O padrão é de até 12 pedidos e orçamento de 6 segundos. |
| `MESA_X_ATIVAR=1`, `X_BEARER_TOKEN`, `MESA_X_SIMBOLOS` | Configure até sete códigos separados por vírgulas. Cada coleta pode consumir créditos da [API X](https://docs.x.com/x-api/getting-started/pricing) para os símbolos presentes. |
| `MESA_TWELVE=1`, `TWELVE_DATA_API_KEY` | Compara câmbio com fechamento de um minuto nos pares disponíveis conforme a conta. |
| `MESA_YOUTUBE=1`, `MESA_YOUTUBE_KEY` | Usa cota da [YouTube Data API](https://developers.google.com/youtube/v3/docs/playlistItems/list) se falhar o feed de vídeos do Fed ou do BCB. |

## Apify sob confirmação

Use o Codex CLI autenticado e os servidores MCP da tabela. [Verificar-Apify.cmd](../ferramentas/Verificar-Apify.cmd) confere o acesso sem iniciar Actors. Os tokens OAuth ficam fora da pasta. Para renovar uma sessão, use `codex mcp login apify-news` substituindo o nome pelo serviço desejado. Consulte [a integração MCP](https://docs.apify.com/platform/integrations/mcp) e [as condições do Reddit](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy).

| Actor e nome do servidor | Consulta |
|---|---|
| [Google News](https://apify.com/one_dollar_store/google-news-articles-scraper) · `apify-news` | Até 15 títulos sobre o ativo. |
| [Investing.com](https://apify.com/superslowsloth/investingcom-calendar) · `apify-calendar` | Até 20 eventos de alto impacto em BRL, USD, EUR e GBP para hoje e amanhã. O limite pode deixar eventos de fora. |
| [Reddit](https://apify.com/harshmaur/reddit-scraper) · `apify` | Até 20 publicações recentes, sem coleta de respostas. |
| [Reddit Lite](https://apify.com/trudax/reddit-scraper-lite) · `apify-reddit-lite` | Busca alternativa de até 20 postagens, sujeita a atraso de indexação. |

1. Acesse **Social → Apify**, escolha o serviço e o ativo e clique em **Revisar consulta**. A prévia local vale dois minutos.
2. Confira os [créditos](https://console.apify.com/billing) antes de confirmar. A ponte solicita até 20 itens, 100 segundos e US$ 0,10 nos modelos compatíveis de cobrança por evento. A infraestrutura pode custar mais. Até uma execução sem resultados pode gerar cobrança. Se a conexão cair, consulte [Runs](https://console.apify.com/actors/runs) antes de repetir.
3. Faça nova coleta para integrar o resultado filtrado. Notícias valem até 15 minutos desde a consulta, respeitando a janela de publicação. Agenda e agregados do Reddit expiram em 30 minutos. A consulta mais recente do Reddit substitui a anterior do mesmo ativo.

O painel não dispara Actors em coletas ou simulações. A execução sob confirmação pode manter dados na conta do provedor conforme suas regras. Veja o [guia de uso](Guia.md) para conferir como os dados chegam à decisão.

## Bolsa brasileira

A aba combina os papéis brasileiros da rodada e o BOVA11 como referência. Quando a simulação revalida uma coleta anterior, a tabela usa a coleta vinculada. O preço e a elegibilidade valem para o corte exibido. Com a B3 fechada ou uma cotação defasada, o último negócio pode continuar visível para acompanhamento. O horário da sessão e a idade do dado seguem a informação da fonte. [Horários de negociação da B3](https://www.b3.com.br/pt_br/solucoes/plataformas/puma-trading-system/para-participantes-e-traders/horario-de-negociacao/acoes/)

A variação do pregão usa o último negócio e o fechamento anterior, quando disponíveis. A contagem de altas, baixas e estáveis considera somente papéis com preços do mesmo pregão. Força relativa compara retornos de 15 minutos de velas sincronizadas com o BOVA11. Volume relativo compara a última vela com a base de volumes do ativo. O spread aparece apenas com compra e venda verificáveis. Um campo vazio indica falta de base para aquela medida.

O acervo IPE da CVM fornece fatos relevantes, comunicados, avisos aos acionistas e calendários corporativos. O cadastro FCA e os códigos confirmados de emissores vinculam os documentos aos tickers observados. A cobertura por rodada aparece no próprio painel. Os arquivos IPE têm atualização semanal. A data de entrega e o link oficial acompanham cada documento; a data sem horário é insuficiente para atribuir uma reação intradiária ao anúncio. [IPE da CVM](https://dados.cvm.gov.br/dataset/cia_aberta-doc-ipe) · [FCA da CVM](https://dados.cvm.gov.br/dataset/cia_aberta-doc-fca)

A lista salva reúne preferências da instalação local. As rodadas já gravadas preservam seus símbolos. RAIZ4 foi retirado das novas coletas. O comunicado referente a RAIZ55 informa fator de cotação de 100 ações; a inclusão do sucessor depende de confirmar a unidade informada pelo provedor. [Comunicado na B3](https://sistemasweb.b3.com.br/PlantaoNoticias/Noticias/Detail?agencia=18&dataNoticia=2026-10-27T00%3A00%3A00&idNoticia=3531864)
