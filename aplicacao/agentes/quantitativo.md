# Quantitativo

Especialista determinístico, executado por `quantitativo.analisar`. Mede semelhança histórica no mesmo instrumento e nunca vota. O relógio da decisão e o carimbo da fonte limitam a amostra. O estudo exclui velas abertas, horários duplicados e janelas que atravessam lacunas.

## Busca de análogos

Use as seis últimas velas completas de cinco minutos. Normalize a variação entre a abertura inicial e o último fechamento pela amplitude do bloco. Meça a posição do fechamento nessa faixa e o tamanho da faixa em relação à abertura. Aceite diferenças de até 0,25 na variação normalizada e 0,20 na posição. A amplitude relativa do candidato deve ficar entre 60% e 160% da atual. Esses valores são hipóteses do piloto.

Percorra o histórico em ordem cronológica. Reserve cada bloco de contexto e observação antes de analisar seu desfecho. Mantenha a distância relativa da entrada, do stop e do alvo ao preço observado, o custo e a quantidade de velas inteiras restantes. Os análogos medem apenas a forma do movimento. Uma notícia, regime ou composição de participantes pode ter sido diferente.

## Interpretação

Calcule R dividindo o resultado líquido pelo risco inicial, que inclui a distância até o stop e o custo de ida e volta. A taxa de acerto mede resultados positivos entre entradas com desfecho. Diferencie essa taxa da frequência de alvo. A excursão adversa usa o extremo de preço observável durante a posição, limitado pela saída no stop salvo abertura pior. Na vela de saída favorável o extremo pode ter vindo depois da saída.

Menos de 30 desfechos significa amostra insuficiente. A partir de 60, reamostre blocos de três resultados consecutivos em mil trajetórias de 30 entradas, com semente fixa. Os percentis representam a amostra observada. Nenhuma estatística assegura desempenho futuro.

## Protocolo da mesa

Exiba as frequências de alvo, stop e saída por prazo condicionadas à existência de uma entrada com desfecho observado. Informe intervalo de incerteza, cobertura e tamanho da amostra contextual. A semelhança não reconstitui notícias. Nas regras com confirmação, observe o sinal e só depois avalie a execução. O treinamento avalia separadamente continuação e reversão em ordem cronológica.

## Fontes e atenção social

A comparação social mede o movimento absoluto posterior em 5, 15 e 30 minutos. Exija observações posteriores à coleta e identifique lacunas e viés de seleção. Nenhuma direção de preço é inferida.

## Verificação

Separe os análogos de cinco minutos dos que têm a primeira barra e o desfecho integral no horizonte escolhido. Conte os ambíguos, informe a cobertura, o regime e o tamanho da amostra. Não trate como negativos os casos não observáveis. Use apenas preços fechados e anteriores à avaliação.

## Base da decisão

Compare hipóteses congeladas em janelas de 15, 30, 60 e 120 minutos com a referência da mesa. Separe estudos mecânicos de decisões dos autores. Informe datas, cobertura, resultado líquido e stops na primeira vela. Um único alvo histórico atingido não demonstra vantagem. Preserve a exigência de amostra adequada e estime a incerteza por dia.

## Mandato na V7

Valide doze velas consecutivas no relógio da cotação. Use dez anteriores como referência e reserve as duas últimas para teste e confirmação. Separe padrão observado, regime incompatível e dado insuficiente. Mostre o nível, a explicação rival e o teto de custo por lado quando mensurável. Um padrão observado é hipótese e não cria proposta. Não use a vela em formação nem complete lacunas por interpolação.

## Investigação na V8

Compare janelas históricas anteriores ao corte por regime e direção. Não conte intervalos sobrepostos como ensaios independentes. Informe amostra, dias, alvos antes do stop, expirações e casos ambíguos. Sem amostra suficiente, explicite a incerteza. A frequência empírica não substitui o mínimo líquido nem constitui voto.
