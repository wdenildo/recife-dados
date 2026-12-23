# recife-dados: o 156 da Emlurb, de ponta a ponta

Sou Wdenildo Júnior, analista de dados no Recife. Este projeto pega os chamados da central 156 da Emlurb no Portal de Dados Abertos da prefeitura e leva até um painel. No caminho passa por bronze, silver e gold em DuckDB, com testes e checagens de qualidade.

**[Abrir o painel interativo](https://wdenildo.github.io/recife-dados/)**: filtre por período, região, bairro e tipo de serviço, no computador ou no celular.

[![Abertura do painel interativo](site/previa.png)](https://wdenildo.github.io/recife-dados/)

## O problema

Quando a lâmpada do poste queima, a rua alaga, o mato cresce na calçada ou abre um buraco no asfalto, o recifense liga para o 156. Quem atende é a Emlurb, responsável por limpeza urbana, iluminação pública, drenagem, pavimentação e manutenção da cidade.

O cidadão faz o pedido e quer saber duas coisas: se foi atendido e quanto tempo levou. A prefeitura publica esses chamados em CSV, um arquivo por ano. Os dados existem, mas não estão prontos para responder nada. Cada ano vem num formato um pouco diferente, não existe ID do chamado e o mesmo pedido pode aparecer em dois arquivos.

Quis montar um pipeline que trate isso direito e deixe as perguntas fáceis de responder:

- Quantos chamados a cidade abre por mês, e a tendência?
- Quais bairros mais pedem, e o quê?
- Quanto tempo cada serviço leva até a última atualização?
- Quanto foi atendido e quanto segue em aberto em cada RPA?
- Em que dia da semana as demandas chegam?

## Arquitetura

```mermaid
flowchart LR
    A[CKAN<br/>dados.recife.pe.gov.br] -->|package_show + CSV| B[bronze<br/>CSV bruto + manifesto<br/>Parquet em texto]
    B -->|sql/silver| C[silver<br/>tipagem, limpeza<br/>deduplicação]
    C -->|sql/gold| D[gold<br/>modelo estrela<br/>DuckDB + Parquet]
    D --> E[checks<br/>26 regras]
    E --> F[Streamlit<br/>painel]
```

**Bronze.** Consulto a API do CKAN, filtro os recursos CSV pelo ano no nome e baixo 2024, 2025 e 2026. Cada ano fica em `data/bronze/ano=AAAA/` com o arquivo original, um `manifesto.json` (url, sha256, bytes, linhas, last_modified, baixado_em) e um Parquet com todas as colunas como texto, mais as colunas de linhagem `_arquivo`, `_ano_recurso`, `_linha` e `_ingestao_em`. Se o download de um ano falhar, o erro vai para `data/bronze/falhas.json` e os outros anos seguem.

**Silver.** SQL puro em `sql/silver/`. Tipa datas e inteiros, faz trim, colapsa espaços, cria a chave do bairro em maiúsculas sem acento (mantendo o nome de exibição), valida coordenadas, calcula `dias_ate_ult_situacao` e deduplica. Sai em `data/silver/chamados.parquet`.

**Gold.** SQL puro em `sql/gold/`. Modelo estrela em `data/gold/recife156.duckdb`, com cópia de cada tabela em `data/gold/parquet/`:

| Tabela | Grão |
|---|---|
| `fato_chamado` | um chamado |
| `dim_servico` | grupo de serviço + serviço |
| `dim_bairro` | bairro, com a RPA |
| `dim_situacao` | situação do chamado, com a flag `atendida` |
| `dim_data` | um dia, com dia da semana e mês em português e fim de semana |
| `agg_chamados_bairro_mes` | bairro, mês e grupo de serviço |
| `agg_tempo_servico` | ano e serviço: mediana, p90 e média de dias |
| `agg_situacao_rpa` | ano, RPA e grupo: atendidos e em aberto |
| `meta_ingestao`, `meta_silver`, `meta_gold` | linhagem e números de cada etapa |

Todas as dimensões têm chave substituta inteira e um membro `-1` para valor desconhecido. Assim a fato nunca tem chave nula.

**Checks.** `src/recife156/checks.py` roda 26 regras sobre a gold: chaves únicas, nenhuma FK órfã, nenhuma chave nula, datas dentro do escopo, `dias_ate_ult_situacao` nunca negativo, coordenadas dentro da faixa, fato batendo com a silver e agregado batendo com a fato. Se alguma falhar, o pipeline para e lista o que quebrou.

**Painel.** `app/dashboard.py` lê só a gold, com filtro por ano e por grupo de serviço.

## Como rodar

Precisa de [uv](https://docs.astral.sh/uv/) e `make`.

```bash
make all         # setup, bronze, silver, gold, checks, lint e testes
make dashboard   # painel em http://localhost:8599
```

Cada etapa também roda sozinha, pelo Makefile ou pela CLI:

```bash
uv run python -m recife156 bronze   # ou silver, gold, checks, all
make test
make lint
make achados     # números citados neste README
make prints      # sobe o painel em headless e atualiza os prints em docs/
make clean       # apaga data/ (menos o .gitkeep) e os caches
```

Para os prints é preciso instalar o navegador do Playwright uma vez: `uv run playwright install chromium`.

Para validar sem internet, `uv run pytest -q -m "not gold"` roda os testes que não dependem da base real. Os testes de qualidade da gold pulam sozinhos quando a gold não existe.

## Estrutura

```
.
├── app/dashboard.py          painel Streamlit
├── data/                     bronze, silver e gold (fora do git)
├── docs/                     prints do painel
├── scripts/
│   ├── achados.py            números do README, calculados na gold
│   └── capturar_prints.py    sobe o painel e tira os prints com Playwright
├── sql/
│   ├── silver/               macros de limpeza, tipagem e deduplicação
│   └── gold/                 dimensões, fato, agregados e metadados
├── src/recife156/
│   ├── __main__.py           CLI
│   ├── config.py             caminhos, anos, faixa geográfica
│   ├── limpeza.py            leitura do CSV, encoding, escolha dos recursos
│   ├── bronze.py             download idempotente e Parquet bruto
│   ├── sql_runner.py         executa os .sql em ordem
│   ├── silver.py
│   ├── gold.py
│   └── checks.py             checagens de dados
├── tests/                    pytest com fixtures fictícias
├── Makefile
└── pyproject.toml
```

## Decisões técnicas e trade-offs

**DuckDB em vez de Postgres ou Spark.** São 280.540 registros na silver. DuckDB lê CSV e Parquet direto, roda dentro do processo Python e o banco inteiro é um arquivo. Não preciso subir servidor nem cluster para isso. Se o volume crescer muito ou se várias pessoas precisarem escrever ao mesmo tempo, aí vale migrar para um banco servidor.

**SQL puro em vez de dbt.** As transformações ficam em arquivos `.sql` numerados, versionados no git, e um runner curto em Python executa tudo em ordem com substituição de variáveis. Para esse tamanho de projeto o dbt traria mais configuração do que ganho. O preço é que não tenho de graça a documentação, o grafo de dependências e os testes declarativos do dbt. As checagens eu escrevi na mão.

**Deduplicação por hash, sem ID natural.** A fonte não tem número do chamado. Faço em duas etapas:

1. Hash SHA-256 da linha normalizada (texto limpo, bairro sem acento, NUMERO sem espaços). Linhas iguais viram uma só. Nos dados atuais essa etapa não removeu nenhuma linha, mas ela fica como proteção.
2. O mesmo chamado aparece no arquivo de um ano e de novo no arquivo do ano seguinte, com a situação atualizada. Uso um segundo hash sem a situação e sem a data da última situação. Quando ele aparece em mais de um arquivo, fico só com a versão do arquivo mais recente. Foram 3.420 linhas antigas removidas assim.

Dentro de um mesmo arquivo não removo nada na segunda etapa. Sem ID, dois pedidos iguais no mesmo endereço e no mesmo dia podem ser dois cidadãos diferentes. Prefiro contar a mais nesse caso raro do que apagar chamado de verdade.

**Idempotência por sha256 e last_modified.** O manifesto guarda o sha256 do arquivo e o `last_modified` do recurso no CKAN. Se o recurso não mudou e o arquivo local ainda bate com o hash, não baixo de novo. Se alguém apagar ou corromper o arquivo local, ele volta. O portal às vezes responde 503, então o download tenta quatro vezes com espera crescente.

**Dois recursos para o mesmo ano.** O portal tem dois CSVs de 2025 e dois de 2024. Fico com o de `last_modified` mais recente. Em 2025 isso faz diferença: a versão antiga vai só até setembro, e a nova tem 114.653 linhas e cobre o ano todo.

**Formatos diferentes por ano.** O arquivo de 2025 vem com aspas e com o NUMERO cheio de espaços à direita. O de 2026 vem sem aspas, em UTF-8 com CRLF, e muitas vezes sem latitude e longitude. A leitura tenta UTF-8 e cai para latin-1, e confere o cabeçalho antes de aceitar o arquivo.

**Coordenadas fora da faixa viram nulo.** Uso uma caixa aproximada do Recife (latitude de -8,20 a -7,90 e longitude de -35,05 a -34,80). Fora disso, latitude e longitude viram nulo juntas, e a linha ganha a flag `coordenada_descartada`. Não tento corrigir ponto trocado de lugar. Só 40,4% dos chamados da gold têm coordenada válida, por isso o painel trabalha com bairro e RPA e não com mapa.

**Escopo a partir de 2024.** Os arquivos anuais trazem chamados abertos anos antes que mudaram de situação naquele ano. A silver guarda tudo; a gold fica só com chamados abertos de 01/01/2024 até hoje. Foram 17.129 chamados antigos fora do modelo.

**DATA_ULT_SITUACAO não é data de conclusão.** É a data da última mudança de situação. Para um chamado atendido, costuma ser o dia em que foi marcado como atendido, mas não há garantia de que o serviço terminou ali. Por isso chamo a métrica de "dias até a última situação" e só calculo mediana sobre chamados atendidos. Quando essa data vem antes da data da demanda, o número de dias vira nulo.

**Atendido x em aberto.** Só a situação ATENDIDA conta como atendida. Cadastrada, em preparação, em execução, com pendência, em fiscalização e em monitoramento contam como em aberto.

## Achados

Período coberto: chamados abertos de 01/01/2024 a 19/06/2026, 263.411 chamados na fato. Todos os números deste README saem de `scripts/achados.py`, que consulta a gold (`make achados`). A bronze tem 108.082 linhas de 2024, 114.653 de 2025 e 61.225 de 2026, num total de 283.960; depois da deduplicação ficam 280.540 na silver.

**1. Iluminação pública é quase metade do 156, e é o que mais funciona.** Foram 121.577 chamados de iluminação pública, 46,2% do total, com 97,3% atendidos. Só "manutenção em lâmpada apagada" soma 94.325 chamados (35,8% do total), com mediana de 2 dias até a última situação nos atendidos.

**2. Drenagem e pavimentação ficam paradas no cadastro.** Drenagem teve 22.834 chamados, 17.970 em aberto (78,7%). Pavimentação teve 11.003, com 8.668 em aberto (78,8%). Dos 26.638 em aberto nesses dois grupos, 25.186 (94,5%) ainda estão como "cadastrada", ou seja, nem entraram em preparação. A operação tapa-buraco é exceção dentro de pavimentação: 2.755 chamados, 2.089 atendidos (75,8%), com mediana de 26 dias nos atendidos.

**3. O 156 é um serviço de dia útil.** Terça-feira é o dia com mais demandas, com 51.385 chamados. A média é de 366 chamados por dia útil contra 106 por dia de fim de semana, 3,4 vezes mais. A cidade não para no sábado, mas o registro dos pedidos quase para.

## Painel

Três abas, com filtro por ano e grupo de serviço no topo. O rodapé mostra a fonte e a data da última ingestão.

Visão geral: volume mensal com média móvel de 3 meses (o último mês aparece mais claro porque a fonte ainda não fechou o mês), dia da semana e grupos mais pedidos.

![Visão geral](docs/painel-visao-geral.png)

Bairros e RPAs: os 15 bairros com mais chamados, empilhados por grupo de serviço, e o percentual de atendidos e em aberto por RPA.

![Bairros e RPAs](docs/painel-bairros.png)

Dias até a última situação: mediana de dias até a última situação por serviço, só atendidos e só serviços com pelo menos 100 chamados atendidos no filtro. A coluna `DATA_ULT_SITUACAO` é a data da última mudança de situação, não a de conclusão do serviço.

![Dias até a última situação](docs/painel-dias-ultima-situacao.png)

## Painel web estático

A pasta `site/` é um painel em HTML, CSS e JavaScript puro, sem framework, sem CDN e sem rastreamento, pensado para abrir por link no celular ou no computador. Ele baixa `site/dados/chamados.bin` e `site/dados/dimensoes.json` (gerados por `scripts/exportar_painel.py` a partir da gold) e recalcula tudo no navegador a cada filtro.

- Filtros por período, RPA, bairro e tipo de serviço, combináveis, com o estado na URL (`?de=2025-01&ate=2025-12&rpa=6&bairro=boa-viagem&grupo=drenagem`). Clicar numa barra também filtra.
- Gráficos em SVG e HTML, sem biblioteca, cada um com o tamanho da amostra e tabela equivalente. Todos seguem todos os filtros: com grupo, RPA ou bairro escolhido, o gráfico daquele filtro mostra só os itens escolhidos, com os números do recorte.
- Só caminhos relativos, para funcionar no subcaminho `/recife-dados/` do GitHub Pages.

Publicado no GitHub Pages em https://wdenildo.github.io/recife-dados/; a pasta `site/` é o conteúdo publicado.

```bash
make painel-web   # gera os dados e serve em http://localhost:8600/recife-dados/
npm test          # testes do núcleo de cálculo e do estado dos filtros (node:test)
```

Módulos: `dados.js` (decodificar, filtrar, resumir), `estado.js` (filtros e URL), `recorte.js` (o que cada gráfico mostra em cada recorte e as frases de leitura), `graficos.js` (desenho), `formato.js` (números em pt-BR) e `painel.js` (tela).

## Próximos passos

- Incluir os anos de 2012 a 2023, que estão no mesmo conjunto, e checar se o formato mudou ao longo do tempo.
- Agendar a ingestão (cron ou GitHub Actions) e guardar o histórico dos manifestos para ver quando cada arquivo muda no portal.
- Cruzar com população por bairro do IBGE para comparar chamados por mil habitantes em vez de números absolutos.
- Usar as coordenadas válidas para um mapa de calor, deixando claro que só 40,4% dos chamados têm ponto.
- Acompanhar o mesmo chamado entre arquivos para medir quanto tempo ele passa em cada situação.

## Fonte e licença

Dados: Portal de Dados Abertos da Prefeitura do Recife, conjunto [Central de Atendimento de Serviços da Emlurb 156](https://dados.recife.pe.gov.br/dataset/central-de-atendimento-de-servicos-da-emlurb-156), publicado sob a licença [Open Data Commons Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). Os dados derivados deste projeto seguem a mesma licença. Os arquivos de dados não ficam no repositório; o pipeline baixa tudo direto da fonte.
