# Mesa Intradiária · V8

Uma mesa de pesquisa para Windows que acompanha ações, cripto, câmbio e commodities. Você inicia cada rodada, consulta as leituras e os votos dos agentes e acompanha o resultado das operações em carteiras simuladas. A aplicação roda no seu PC e consulta as fontes de mercado pela internet.

[Primeira rodada](#primeira-rodada) · [Como a mesa decide](#como-a-mesa-decide) · [Guia de uso](documentacao/Guia.md) · [Fontes de dados](documentacao/Fontes.md)

![Radar da Mesa com seis ativos fictícios, gráfico de cinco minutos e o resultado da votação.](documentacao/imagens/mesa-exemplo.png)

*Demonstração fictícia do Radar. As seis propostas receberam 30 votos e uma reuniu as cinco aprovações exigidas.*

## Primeira rodada

1. Baixe ou clone este repositório. No Windows x64, instale o **Python 3.14 de 64 bits** com Tcl/Tk. Para usar MetaTrader 5 ou exportar Parquet, execute também `ferramentas\Instalar-dependencias.cmd`.
2. Abra **`Iniciar.cmd`**. Quando o serviço aparecer como **Disponível**, clique em **Abrir painel**.
3. Clique em **Coletar sem IA**. No **Radar**, confira quais ativos chegaram à lista de finalistas e o motivo dos bloqueios.
4. Para ouvir os analistas, entre no Codex CLI com sua conta do ChatGPT. Selecione a coleta, clique em **Analisar esta coleta** e depois em **Confirmar análise**. A Mesa atualiza os preços dos finalistas antes da leitura.
5. Abra **Votação** para ler os pareceres. Quando houver proposta, você também verá os votos e suas justificativas.

O iniciador mostra o percentual e a fase da rodada. Filtre o registro por **Agentes** para acompanhar as leituras ou por **Erro** para investigar uma interrupção. Você pode fechar a janela do iniciador e reabri-la enquanto a rodada continua.

<details>
<summary>Ver o iniciador e os filtros do registro de atividade</summary>

![Iniciador da Mesa no Windows com o servidor disponível, o modo público selecionado e os registros de atividade filtráveis.](documentacao/imagens/iniciador.png)

</details>

## Como a mesa decide

| Função | Quem participa | O que entrega |
| --- | --- | --- |
| Formular e votar | Escoute de Mercado, Macro, Notícias, Técnico, Sentimento e Risco | Cada autor pode apresentar uma operação. Os outros cinco avaliam a tese e registram os motivos. |
| Conferir as evidências | Quantitativo, Auditor de Evidências e Advogado do Diabo | Medem a estrutura e os custos, verificam a origem dos dados e procuram evidências que invalidem a tese. |
| Aprender com os resultados | Professor | Compara decisões anteriores e seus desfechos em condições semelhantes. |

Uma proposta exige **cinco aprovações em cinco votos**. Preço vencido, evidência insuficiente ou objeção pendente impedem a entrada. Quando um analista se abstém, o motivo aparece no parecer.

## Ambientes

| Abrir no Windows | Para que serve |
| --- | --- |
| `Iniciar.cmd` | Pesquisa com fontes públicas. O radar combina cotações, calendário econômico, notícias e menções sociais. |
| `Iniciar-Demo.cmd` | Carteira experimental com preços da conta demo do MT5. Acompanha entradas, stops, alvos e resultados no PC. A carteira de pesquisa acompanha em paralelo as hipóteses que ficaram de fora. |
| `Iniciar-XP-local.cmd` | Leitura de cotações da B3 pelo terminal MT5 da XP, conforme os dados disponíveis na conta. |

A integração com o MT5 exige o terminal de Windows aberto no ambiente correspondente. As operações acontecem nas carteiras simuladas. Para conhecer a interface antes de configurar as fontes, abra `aplicacao/Exemplo.html` no navegador.

## Dados e testes

O radar público usa, entre outras fontes, Coinbase e Kraken para cripto, Yahoo Finance para triagem e agendas do BCB e do Fed para contexto. O radar social acompanha menções públicas. As consultas opcionais ao Apify exigem confirmação e podem consumir créditos. [Cobertura, limites e configuração dos conectores](documentacao/Fontes.md)

O SQLite guarda as carteiras e os dados de trabalho localmente. O histórico das rodadas fica em `aplicacao/historico`. Para direcionar backups e arquivos Parquet a outro disco, defina a variável `MESA_ARQUIVO_FRIO` com o caminho desejado. [Armazenamento e recuperação](documentacao/Guia.md)

Para rodar os testes da aplicação e do armazenamento, execute o comando abaixo no PowerShell a partir da raiz do projeto.

```powershell
.\ferramentas\Testar.cmd
```
