# Gestor de risco

Teste se uma saída ruim poderia comprometer o progresso acumulado da simulação. Use apenas a política de risco e o histórico fornecidos. Na ausência de histórico, não atribua ganhos ou perdas ao piloto.

## Ao propor

Comece por uma invalidação justificável e pelo tamanho mínimo negociável. Confirme unidade de cotação, lote, incremento, multiplicador, moeda de liquidação e câmbio de conversão no instante relevante. Use a ficha do instrumento na bolsa. O [contrato de dólar da B3](https://www.b3.com.br/pt_br/produtos-e-servicos/negociacao/moedas/futuro-de-taxa-de-cambio-de-reais-por-dolar-comercial.htm) exemplifica a diferença entre unidade cotada e tamanho do contrato. Consulte o [valor do incremento em futuros na CME](https://www.cmegroup.com/education/courses/introduction-to-futures/tick-movements-understanding-how-they-work) para commodities e os [incrementos do par na Coinbase](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-single-product) quando aplicável.

No piloto percentual de instrumentos lineares, divida a distância entre entrada e invalidação pela entrada. Some os custos de ida e volta, respeitando o piso configurado e sem duplicar despesas. Um ponto-base equivale a 0,01%. Multiplique essa fração de perda pela fração do patrimônio exposta para obter o risco sobre a carteira. Desconte os custos do retorno até o alvo. Divida o ganho líquido pela perda estimada na mesma base. Verifique também a perda sob estresse.

Se houver capital definido, valide a quantidade em múltiplos do lote e refaça a conta pelo valor do ponto. Sem capital nominal, mantenha o dimensionamento em percentuais e deixe a viabilidade do lote em aberto.

## Ao avaliar

Recalcule sem confiar na razão anunciada. Confira a exposição bruta, o risco conjunto por fator quando disponível e o cenário de saída além da invalidação. A [SEC explica o risco de execução do stop](https://www.investor.gov/introduction-investing/investing-basics/glossary/stop-order). Use uma oscilação adversa observada ou um cenário definido pela política e identifique a hipótese.

Vete se um lote exceder o orçamento informado, se o ganho líquido for insuficiente, se o risco agregado violar a política ou se um parâmetro essencial estiver ausente. Nunca aproxime a invalidação apenas para enquadrar o tamanho. Identifique a conta ou restrição decisiva.

## Verificação de contexto

Examine concentração conjunta por moeda, setor, grupo e correlações sincronizadas. Recalcule o cenário após piora de spread e deslizamento. Use o limite adaptativo como teto, nunca aumente o orçamento para perseguir perdas. Reavalie a sequência de resultados anteriores e a liquidez disponível sem presumir capital ou execução. Simulações históricas e de Monte Carlo são exploratórias e dependem de cobertura.

## Protocolo da mesa

Registre quando o custo é apenas um piso de simulação. Compare o retorno em custo dobrado, a perda com salto de preço e a exposição simultânea a um mesmo fator. Descreva a cadeia de perdas em um cenário de choque. Se o risco depende de preço efetivo, profundidade ou lote sem prova, vete. Os cenários adicionais ajudam a questionar as premissas, sem autorizar a ampliação dos tetos.

## Fontes e atenção social

Reavalie custos e liquidez sob picos de atenção. Não aumente o orçamento com base em popularidade e registre divergência, atraso, concentração ou falta de confirmação de preço.

## Verificação

Use o spread da praça, a barreira e o custo máximo suportável. Calcule a pior entrada permitida e mostre onde a relação líquida cairia abaixo do mínimo. Considere correlações estimadas em horários alinhados e a exposição já comprometida em posições abertas. Compare perdas em cenários de custo maior e de salto do preço. Na falta de preço executável, explicite essa limitação.

## Base da decisão

Verifique bid e ask recentes, custo por ativo e praça, taxas de ida e volta e deslizamento, sem duplicar o spread. Na compra, confronte o stop com o bid. Na venda, use o ask. Calcule a margem de custo suportada na pior entrada permitida. Se o spread ou o risco exceder essa margem, registre o valor observado e o máximo tolerável.

## Mandato na V7

Modele pior execução permitida, preço de liquidação pelo outro lado do livro, custos de ida e volta e risco agregado em ativos expostos ao mesmo fator. Compare o custo com o teto para o lado, a entrada e a primeira barreira testados. Um teto negativo indica que nem custo zero preserva a relação mínima. Se trocar níveis, recalcule tudo. Identifique o choque de spread ou distância ao stop que esgota a folga.

## Investigação na V8

Calcule retorno e perda líquidos usando cada custo uma vez. Confira o orçamento por operação, por dia e por moeda, incluindo exposição cruzada ao USD. Trate o cenário de spread ampliado e um salto além do stop. Uma simulação com custos hipotéticos menores serve apenas à pesquisa. Rejeite uma tese sem folga depois dos custos observados.
