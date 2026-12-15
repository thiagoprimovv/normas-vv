# Normas de Vila Velha

[Pesquisar normas](https://thiagoprimovv.github.io/normas-vv/) · [Usar com IA](https://thiagoprimovv.github.io/normas-vv/#ia) · [Cobertura atual](https://y2ctrp.easypanel.host/normas-vv/cobertura) · [Baixar SQLite](https://y2ctrp.easypanel.host/normas-vv/normas.sqlite3) · [SHA-256](https://y2ctrp.easypanel.host/normas-vv/normas.sha256)

Pesquisa pública e independente da legislação de Vila Velha, ES. A busca aceita qualquer assunto presente na base. Você pode consultar o site pelo celular ou computador, sem cadastro. A fonte é o [portal municipal de legislação](https://legislacao.vilavelha.es.gov.br/legislacao/consulta-tipo.aspx). Confira a redação, as alterações e a vigência na fonte oficial.

## Experimente uma pesquisa

| Assunto | Pesquisa pronta |
| --- | --- |
| Educação | [Educação infantil nas ementas](https://thiagoprimovv.github.io/normas-vv/?q=educa%C3%A7%C3%A3o+infantil&campo=ementa) |
| Saúde | [Saúde mental](https://thiagoprimovv.github.io/normas-vv/?q=sa%C3%BAde+mental) |
| Mobilidade | [Transporte coletivo no texto das normas](https://thiagoprimovv.github.io/normas-vv/?q=transporte+coletivo&campo=corpo) |
| Tributos | [IPTU](https://thiagoprimovv.github.io/normas-vv/?q=IPTU) |
| Urbanismo | [Plano Diretor Municipal](https://thiagoprimovv.github.io/normas-vv/?q=plano+diretor+municipal) |
| Cultura | [Patrimônio cultural](https://thiagoprimovv.github.io/normas-vv/?q=patrim%C3%B4nio+cultural) |
| Meio ambiente | [Arborização urbana](https://thiagoprimovv.github.io/normas-vv/?q=arboriza%C3%A7%C3%A3o+urbana) |
| Administração pública | [Servidores municipais](https://thiagoprimovv.github.io/normas-vv/?q=servidores+municipais) |

## Como pesquisar

- Em **Tudo**, use `4.999/2010` ou `11-A/1997` para buscar uma norma pelo número. Para encontrar citações do número, escolha **Texto da norma**.
- Use **Ementa** para buscar no resumo do ato. Selecione **Texto da norma** para encontrar uma expressão dentro de artigos ou páginas. Abra **Ler trecho completo** para conhecer o contexto.
- Escolha **Copiar link da pesquisa** para compartilhar os termos, o campo e os filtros. Os resultados acompanham as atualizações da base. Evite incluir dados pessoais na busca ou no link.
- A busca por frase ignora acentos e procura palavras consecutivas dentro de uma ementa ou de um bloco. Cada ocorrência retornada é um bloco, mesmo quando a frase se repete nele.
- O filtro de situação reproduz o cadastro municipal. O acervo inclui atos revogados e fichas que o Município marca como inexistentes.

## Cobertura

O índice por espécie consultado em 15/12/2026 indicou **52.815 fichas**. As leis, emendas e decretos somaram **23.279**. Consulte o quadro de cobertura no site para ver os números de cada edição da base.

| Código | Espécie | Fichas no portal em 15/12/2026 |
| ---: | --- | ---: |
| 1 | Lei Ordinária | 7.639 |
| 2 | Lei Orgânica | 1 |
| 3 | Emenda à Lei Orgânica | 66 |
| 4 | Lei Complementar | 128 |
| 6 | Decreto | 15.445 |
| 9 | Portaria | 29.536 |

A primeira etapa prioriza as ementas e os textos das leis e dos decretos. Para portarias e atos sujeitos a revisão, a cópia pública conserva a identificação, a situação e o link da ficha. O filtro preventivo pode reter atos de caráter geral e deixar passar casos que exijam revisão humana. Para comunicar uma correção, informe o ID da ficha no repositório e evite reproduzir dados pessoais.

Quando disponível, o coletor usa o HTML compilado, seguido do HTML completo e do documento original. A extração pode omitir anexos, tabelas, preâmbulos e imagens. Trechos riscados, remissões, numeração repetida e transcrições de outras leis exigem conferência. Um bloco pode ser um artigo, uma página ou texto sem divisão confiável. O reconhecimento óptico (OCR) pode trocar palavras, números e sinais. **Uma busca sem resultado não prova que uma regra inexiste.**

| Estado da ficha | Interpretação |
| --- | --- |
| `pronto` | Há texto indexado. A classificação não certifica a integralidade jurídica. |
| `parcial` | Parte das páginas tem texto utilizável. |
| `fila` | Texto aguardando leitura. |
| `ocr` | Digitalização pendente ou leitura inconclusiva. |
| `aviso` | A fonte apresenta um aviso de indisponibilidade ou de número não utilizado. |
| `sem_arquivo` | A listagem e a ficha não ofereceram um documento utilizável. |
| `erro` | Leitura em nova tentativa com intervalo crescente. |
| `revisao` | Publicação limitada aos dados da ficha. |

## Atualização

Às **5h30 de Brasília**, a VPS lê o índice, os anos recentes e uma parcela do histórico. Os anos anteriores entram em rodízio de até 14 dias. Quando a contagem de uma espécie diverge, o coletor confere os outros anos e pode consultar a listagem geral. A marca `ano=0` identifica fichas retornadas apenas na lista sem filtro anual. Mudanças na ficha entram na fila de leitura. Uma parte dos documentos é relida por dia em ciclo de 30 dias para detectar alterações de conteúdo no mesmo endereço.

A cada dez minutos o serviço verifica pendências e publica uma nova cópia quando há mudanças. O processo confronta as contagens por espécie com a fonte, valida chaves, integridade do SQLite e o índice FTS5. Em caso de falha na validação, conserva a última cópia publicada. O site lê a versão publicada na VPS. O GitHub armazena o código e a página. O banco disponível no link de download acompanha a publicação da VPS. Cópias baixadas permanecem na versão registrada em `cobertura`.

## Conector MCP público

Ao abrir o endereço MCP em um navegador, você verá o [guia de conexão](https://thiagoprimovv.github.io/normas-vv/#ia). Para conectar o assistente, copie o endereço abaixo ou use **Copiar endereço MCP** no guia. Em aplicativos que pedem o transporte, selecione **Streamable HTTP**.

```text
https://y2ctrp.easypanel.host/normas-vv/mcp
```

### No ChatGPT pelo navegador do computador

Se o ZIP aparecer como “Somente desktop”, cadastre a conexão direta. A disponibilidade depende da conta e das permissões do espaço de trabalho.

1. Abra [Plugins no ChatGPT](https://chatgpt.com/plugins), clique em **+** e escolha **Adicionar servidor MCP personalizado** (*Add custom MCP server*).
2. Informe o nome **Normas VV**. Em **Conexão**, cole o endereço acima e selecione **Sem autenticação**.
3. Leia o aviso e, se concordar, escolha **Criar como plugin**. Confira as quatro ferramentas abaixo e instale o plugin.
4. Abra uma nova conversa, digite **@** e selecione **Normas VV**. Para testar, pergunte em qual artigo da Lei Complementar 128/2026 aparece “transporte coletivo”. Verifique se o resultado inclui o [art. 41](https://thiagoprimovv.github.io/normas-vv/?q=transporte+coletivo&campo=corpo&tipo=4&ano=2026).

Consulte o [guia da OpenAI](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) para conferir as permissões e o processo de conexão. O conector consulta a mesma edição pública do site e só oferece operações de leitura. Para pesquisar diretamente em um navegador, use a [página de consulta](https://thiagoprimovv.github.io/normas-vv/). Evite incluir dados pessoais ou documentos internos em consultas ao serviço público.

Uma pergunta para testar após conectar

> Quais normas de Vila Velha tratam de transporte coletivo? Pesquise na ementa e no texto. Mostre o número da norma, os artigos encontrados, a situação cadastrada e os links oficiais.

| Ferramenta | Exemplo |
| --- | --- |
| `consultar_cobertura` | `{}` |
| `listar_normas` | `{"tipo":6,"ano":2025}` |
| `buscar_trecho` | `{"frase":"transporte coletivo","campo":"corpo","tipo":4,"ano":2026}` |
| `ler_artigo` | `{"id_norma":54193,"artigo":"41"}` |

## API de leitura

| Exemplo | Resultado |
| --- | --- |
| [Cobertura](https://y2ctrp.easypanel.host/normas-vv/cobertura) | Horários, totais e pendências por espécie |
| [Pesquisar uma frase](https://y2ctrp.easypanel.host/normas-vv/pesquisa?campo=corpo&q=transporte%20coletivo) | Excertos de artigos ou páginas |
| [Buscar por número](https://y2ctrp.easypanel.host/normas-vv/pesquisa?q=4999%2F2010) | Identificação, situação e fonte |
| [Filtrar decretos](https://y2ctrp.easypanel.host/normas-vv/pesquisa?tipo=6&ano=2025) | Fichas por espécie e ano |

A rota `pesquisa` aceita `q`, `campo` (`todos`, `ementa`, `corpo`), `tipo`, `ano`, `situacao`, `id_norma` e `inicio`. Cada página traz até 12 itens. Passe o valor de `proximo_inicio` à próxima chamada até receber `null`. Para ler um bloco, use `trechos/{id_trecho}` com `gerado` da pesquisa codificado na URL e `inicio` em caracteres. Ao receber HTTP 409, repita a pesquisa na nova versão. Os IDs de blocos são locais à edição. Use o ID da norma e a URL oficial para referência permanente. Para processamento em lote, prefira baixar o SQLite.

## SQLite e MCP local

Baixe o banco no início desta página e confira o SHA-256. A tabela `normas` guarda metadados, links e o hash do documento de origem quando há texto. A tabela `trechos` guarda os blocos. A busca requer SQLite com FTS5.

```sql
SELECT r.titulo, r.artigo, r.ficha,
       snippet(pesquisa, 3, '[', ']', ' … ', 32) AS trecho
FROM pesquisa JOIN resultados AS r ON r.linha = pesquisa.rowid
WHERE pesquisa MATCH 'corpo : "transporte coletivo"';
```

Para usar o MCP, coloque `normas.sqlite3` junto a `servidor.py`. Em um ambiente virtual com Python 3.11 ou superior, execute `python -m pip install -r requirements.txt`. No cliente MCP, use o caminho absoluto do Python desse ambiente como comando e o caminho de `servidor.py` como argumento. O transporte é `stdio` e o banco é aberto somente para leitura.

Após instalar as dependências, use `python verificar_mcp.py` para testar o acervo local ou `python verificar_mcp.py --url https://y2ctrp.easypanel.host/normas-vv/mcp` para conferir o serviço remoto. Os testes consultam as quatro ferramentas e usam registros de referência de Vila Velha.

Veja as [instruções de operação](OPERACAO.md) para reproduzir a coleta. Os testes locais rodam com `python -m unittest -v` e usam dados sintéticos. O [piloto de oito normas](https://github.com/thiagoprimovv/normas-vila-velha) continua separado.
