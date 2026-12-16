# Operação do normas-vv

## Fluxo

1. `coleta.py` consulta páginas do Município por HTTPS. A consulta inicial percorre os anos disponíveis. Cada lote só substitui os registros anteriores quando a contagem de IDs distintos coincide com a listagem municipal. A opção `--completa` refaz a coleta dos metadados de todos os anos.
2. `textos.py` lê os atos elegíveis, busca o arquivo na ficha quando necessário e registra o SHA-256. `--revalidar` inclui a parcela diária do histórico. `digitalizados.py` usa Poppler e Tesseract em português. O limite é 14 MB por HTML e 40 MB por arquivo original. Para PDFs com mais de 14 MB ou 120 páginas, o Poppler tenta extrair as primeiras 240 páginas. O OCR tenta até 40 páginas por documento.
3. `publicar.py` cria um novo arquivo a partir dos registros ativos, aplica as regras de revisão, monta o índice e troca a cópia pública ao concluir as verificações. Execute um único publicador por vez. Não distribua o banco de coleta, arquivos temporários, logs ou dados de sessão.
4. `api.py` lê o banco publicado. As consultas não fazem pedidos ao portal municipal. A aplicação em `docs/` usa a constante `API` para localizar o serviço.

## Executar na própria máquina

Em ambiente virtual, instale `requirements.txt`. Para o OCR, instale também Poppler, Tesseract e o idioma português. O portal é um serviço compartilhado. Para consultas comuns, utilize a base pronta. Uma nova coleta completa pode levar horas.

```sh
python -m unittest -v
python coleta.py
python textos.py
python digitalizados.py
python publicar.py
python -m uvicorn api:app --host 127.0.0.1 --port 8080
```

Por padrão, os diretórios locais são `dados/` e `publico/`. As variáveis `DADOS` e `PUBLICO` permitem alterá-los. Para testar a interface em uma cópia local, aponte `API` em `docs/index.html` para `http://127.0.0.1:8080/normas-vv/` e sirva apenas o diretório `docs`.

## Serviço Linux com Docker e systemd

Os arquivos de serviço pressupõem os fontes em `/opt/normas-vv/app`. O diretório `app` deve ser gravável apenas pelo administrador. Os processos de coleta usam UID e GID 10001. A API recebe apenas o código e o diretório de publicação, ambos com montagem de leitura.

Em uma instalação nova, após copiar os fontes para o diretório `app`, execute como administrador do host:

```sh
cd /opt/normas-vv/app
install -d -m 0700 -o 10001 -g 10001 ../dados
install -d -m 0755 -o 10001 -g 10001 ../publico
docker build -t normas-vv:0.3 .
install -m 0644 normas-vv-*.timer normas-vv-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now normas-vv-diario.timer normas-vv-fila.timer
systemctl start normas-vv-diario.service
```

O supervisor `rotina.py` roda no host. A trava impede que dois ciclos de publicação se sobreponham. Os trabalhadores de texto e OCR continuam em segundo plano. Cada ciclo da fila verifica os processos antes de iniciar um substituto. Se uma publicação ficar pendente no primeiro ciclo, aguarde a leitura de documentos e o ciclo seguinte. A rotina tenta reconciliar novamente um catálogo incompleto após uma hora.

Após a primeira publicação, execute `REDE=nome_da_rede sh iniciar_api.sh` na pasta `app`, informando a rede do proxy. Adapte [o exemplo do Traefik](traefik.exemplo.yaml) ao nome público do serviço, à rede e ao resolvedor TLS. Configure o GitHub Pages para servir `/docs` da branch `main`. Em outra implantação, atualize os links e a constante `API` antes da publicação.

## Oferecer o MCP por HTTPS

A partir de `/opt/normas-vv/app`, com o banco publicado, execute os comandos abaixo ajustando o domínio e a rede do proxy. Mantenha o serviço MCP separado da coleta.

```sh
docker build -f Dockerfile.mcp -t normas-vv-mcp:1.0 .
REDE=nome_da_rede MCP_DOMINIO=exemplo.org sh iniciar_mcp.sh
```

Adapte [a rota do MCP no Traefik](traefik.mcp.exemplo.yaml) para o mesmo domínio. A regra exata `/normas-vv/mcp` tem prioridade sobre o prefixo da API. O serviço usa Streamable HTTP sem sessão e monta apenas `busca.py`, `servidor.py` e o diretório de publicação, em modo de leitura. Cada consulta abre a edição atual do índice. A mudança do conteúdo do banco dispensa reiniciar o serviço. Ao atualizar o código dos dois arquivos montados, recrie o contêiner para carregar a nova versão.

Teste com `python verificar_mcp.py --url https://exemplo.org/normas-vv/mcp` a partir de outro computador com as dependências de `requirements.txt`. Para testar o transporte HTTP localmente, execute `python servidor.py --http` com o banco na mesma pasta e use o endereço `http://127.0.0.1:8081/normas-vv/mcp`.

Quando o navegador pede HTML ao abrir o endereço MCP, o serviço devolve um redirecionamento temporário para a seção `#ia` do site. Em outra implantação, ajuste `SITE` em `servidor.py` e o endereço no guia. O teste de abertura no navegador verifica o guia. Use o cliente MCP para testar as ferramentas.

## Publicar os trechos filtrados do Diário Oficial

O conector público usa o arquivo `diario-publico.sqlite3` na mesma pasta da base de normas. Somente o publicador administrativo lê o acervo de origem. O MCP não recebe os PDFs, a base de origem, credenciais ou acesso à coleta. A API HTTP de normas mantém suas rotas originais. As instalações sem o índice do Diário continuam atendendo consultas de normas.

O publicador espera um banco SQLite de edições já importadas com as tabelas `edicoes`, `paginas`, `busca` e `coletas`. O arquivo `test_diario_publico.py` documenta o formato mínimo com dados sintéticos. A coleta de edições é independente. Instale as duas unidades `normas-vv-publicar-diario` apenas se esse acervo existir.

1. Instale `publicar_diario.py` em `/opt/normas-vv/app` e confira o suporte a FTS5 do Python do host.
2. Crie `/etc/normas-vv/diario-publico.conf` com `FONTE_DIARIO=/caminho/privado/diario.sqlite3`. Mantenha o arquivo fora do repositório, acessível apenas ao administrador.
3. Instale os arquivos `.service` e `.timer` correspondentes em `/etc/systemd/system/`. Execute `systemctl daemon-reload`, `systemctl start normas-vv-publicar-diario.service` e confira o registro da publicação antes de ativar `systemctl enable --now normas-vv-publicar-diario.timer`.
4. Verifique `consultar_cobertura` e `listar_edicoes`. Compare a data da última coleta, a última edição importada e a geração do índice público. Verifique edições extras separadamente.

A cada 15 minutos, a rotina local verifica os metadados de importação, a última coleta e a versão do filtro. A rotina abre a origem em modo de leitura, copia apenas campos selecionados, valida a paginação e o FTS5 e substitui o arquivo de uma só vez. Em caso de falha, investigue `journalctl -u normas-vv-publicar-diario.service`. O índice anterior permanece disponível. Para corrigir uma extração sem alterar os metadados, atualize a marca da coleta de origem ou a versão do filtro e execute a unidade de publicação novamente.

A busca e a leitura usam exclusivamente os trechos filtrados. A lista de termos municipais e o padrão para referências de atos em `publicar_diario.py` limitam o texto e os números reproduzidos. Revise alterações com exemplos sintéticos e confira amostras filtradas. O filtro reduz o risco de exposição e também omite palavras de interesse público. Evite atribuir uma passagem a uma pessoa, inferir autoria pela proximidade ou tratar o resultado como cópia fiel do ato.

O publicador identifica títulos de atos em linhas próprias e confere a abertura do texto antes de gravar a referência estruturada na tabela `publicacoes` do Diário. Só a identificação e a localização são gravadas nessa tabela. Na instalação de uma versão que altera essa estrutura, execute primeiro a unidade de publicação e verifique o índice do Diário antes de atualizar o servidor MCP.

A consulta complementar usa os sete dias corridos até hoje em Brasília e é recalculada a cada busca de identificação sem ficha. O acervo de normas recebe dados exclusivamente da rotina do Legislação Online. O prazo de sete dias não aciona importação nem exclusão. A verificação a cada 15 minutos sincroniza a cópia pública do Diário com a coleta já existente, sem novas requisições ao portal.

## Verificar e recuperar

```sh
systemctl list-timers 'normas-vv*'
journalctl -u normas-vv-diario.service -u normas-vv-fila.service -n 40
docker ps --filter name=normas-vv-
cd /opt/normas-vv/publico
sha256sum -c normas.sha256
```

Confira o horário de `fim_catalogo` e os totais de `especies` em `/normas-vv/cobertura`. Se a data estiver antiga, consulte os serviços e a tabela privada `lotes`. A página mostra um alerta após 36 horas sem nova conferência. Os horários da API têm fuso explícito.

Para repetir uma verificação, use `systemctl start normas-vv-fila.service`. Para antecipar o ciclo do catálogo, use `systemctl start normas-vv-diario.service`. O estado permanece em `dados/coleta.db`. Faça cópias com a API de backup do SQLite para incluir as transações confirmadas no WAL. Não edite a base publicada em uso.
