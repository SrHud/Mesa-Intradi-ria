# Verificação da Mesa V8

## Suíte local

Em um terminal PowerShell na raiz da instalação, execute o comando abaixo com Python 3.14 x64.

```powershell
.\ferramentas\Testar.cmd
```

O atalho executa a suíte da aplicação e a do armazenamento. Os cenários de teste usam diretórios descartáveis, cotações sintéticas e respostas controladas dos agentes. Para incluir os testes opcionais de exportação em Parquet, instale as dependências com `ferramentas\Instalar-dependencias.cmd`.

| Área | Comportamento verificado |
| --- | --- |
| Iniciador | Aberturas simultâneas do mesmo modo reutilizam o servidor. A janela acompanha o progresso, filtra eventos e identifica quedas e retornos da conexão. |
| Rodadas e votos | A coleta pode seguir para análise e revalidação dos finalistas. Os testes de votação cobrem votos duplicados, objeções pendentes e expiração de preços. |
| Carteiras | Os cenários de demonstração verificam hipóteses, posições, marcação e resultados com uma base temporária. |
| Armazenamento | Os testes exercitam os bancos SQLite, a persistência, as cópias e a exportação opcional em Parquet. |

## Conferência visual

1. Abra `aplicacao/Exemplo.html` para explorar a Mesa com dados fictícios.
2. Para conferir o iniciador, abra `Iniciar.cmd` e aguarde **Disponível**. Em **Abrir painel**, confira se o endereço no navegador corresponde ao da janela.
3. Feche a janela do iniciador e reabra o mesmo atalho. Com o serviço ativo, o endereço deve continuar igual. Os filtros e a opção **Incluir sessões anteriores do servidor** permitem localizar a atividade.
