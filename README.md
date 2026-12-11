# NorthMart — Data Engineering 2026/27

Plataforma de dados construída em três etapas (PA1, PA2, PA3) sobre o
[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
e o export de perfis de vendedores `northmart_seller_profiles.json`.

## Grupo

| Nome | Número |
|---|---|
| Natália Mendes Goes | a71139 |
| Rafael Augusto de Souza | a71140 |

## Setup

Requisitos: Python 3.11+.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (PowerShell)
# source .venv/bin/activate     # Linux / macOS / WSL
pip install -r requirements.txt
```

Dados de origem (não estão no repositório):

1. Descarregar os 9 CSV da Olist (conta Kaggle gratuita) — manualmente ou com
   `python src/download_olist.py` — e copiá-los, com os nomes originais, para `data/source/`.
2. Copiar `northmart_seller_profiles.json` (página da disciplina) para `data/source/`.

Para correr qualquer script SQL e ver o resultado de cada query:

```bash
python src/run_sql.py sql/<ficheiro>.sql
```

> No Windows, se aparecer `UnicodeEncodeError`, correr antes `$env:PYTHONIOENCODING="utf-8"`.

---

## PA1 — From raw files to a star schema

### Tarefa 1 — Profiling

Script: [`sql/profiling.sql`](sql/profiling.sql) ·
Executar: `python src/run_sql.py sql/profiling.sql`

O script está organizado em quatro secções: (1) contagem de linhas por ficheiro,
(2) chaves e duplicados no JSON, (3) taxas de nulos, (4) chaves nos CSV.

#### Volume

| Ficheiro | Linhas |
|---|---:|
| orders | 99 441 |
| order_items | 112 650 |
| customers | 99 441 |
| payments | 103 886 |
| reviews | 99 224 |
| products | 32 951 |
| sellers | 3 095 |
| geolocation | 1 000 163 |
| category_name_translation | 71 |
| seller_profiles (JSON) | 3 095 |

#### Conclusões sobre o JSON (`northmart_seller_profiles.json`)

1. **Vendedores repetidos.** O JSON tem 3 095 registos mas apenas 3 070 `seller_id`
   distintos: 25 vendedores aparecem duas vezes. Não são cópias — são versões
   diferentes do mesmo perfil, com `updated_at` distinto, e em 7 delas o `tier` muda
   (ex.: de bronze para gold). Para manter um registo por vendedor fica-se com a
   versão de `updated_at` mais recente.
2. **Cobertura incompleta.** 40 vendedores do `olist_sellers_dataset.csv` não têm
   perfil no JSON e 15 perfis do JSON referem vendedores que não existem no CSV.
   As contagens de linhas coincidem (3 095) apenas por acaso: as 15 linhas
   sem vendedor mais as 25 repetições compensam exatamente os 40 vendedores em
   falta (3 055 + 15 + 25 = 3 055 + 40). Comparar contagens não basta — é preciso
   comparar chaves.
3. **`tier` com grafias inconsistentes.** Há 9 variantes para 3 valores
   (`bronze`/`Bronze`/`BRONZE`, `silver`/`Silver`/`SILVER`, `gold`/`Gold`/`GOLD`).
   Tem de ser normalizado (`lower`) antes de ir para a dimensão.
4. **`updated_at` com valor por defeito.** Todas as versões antigas dos vendedores
   repetidos têm `updated_at = 2017-06-15 09:00:00`, por vezes anterior ao próprio
   `joined_on` (ex.: vendedor `05730013…` aderiu em 2018-03-11). Não é uma
   atualização real mas um valor carimbado em massa no export.
5. **`handling_days` em falta.** 30 perfis (0,97 %) não têm `handling_days`;
   `tier` e `joined_on` não têm nulos. Os nulos ficam `NULL` na dimensão
   (desconhecido), em vez de 0 ou da média, para não enviesar médias.

#### Conclusões sobre os CSV

6. **Chaves.** `order_id` é chave simples de `orders` (99 441 linhas, 99 441
   distintos). Em `order_items` o `order_id` repete-se (98 666 encomendas para
   112 650 linhas), mas o par (`order_id`, `order_item_id`) é único — é a chave
   composta e o grão da tabela de factos.
7. **Datas de entrega vs. estado.** 2,98 % das encomendas não têm
   `order_delivered_customer_date` (0,16 % sem aprovação, 1,79 % sem entrega à
   transportadora). Quase todos os nulos são esperados — encomendas ainda não
   entregues (`shipped`, `processing`, …) ou que nunca o serão (`canceled`,
   `unavailable`). Há, porém, 8 encomendas `delivered` sem data de entrega e 6
   `canceled` com data de entrega: inconsistências entre estado e datas.
8. **Encomendas sem itens.** 775 encomendas (0,8 %) não têm nenhuma linha em
   `order_items`: 603 `unavailable`, 164 `canceled`, 5 `created`, 2 `invoiced` e
   1 `shipped` (esta última é anómala). Como a fact está ao nível do item, estas
   encomendas não aparecem nela.
9. **`customer_id` não identifica o cliente.** `customer_id` é único (99 441), mas
   é criado por encomenda — há tantos quantos encomendas. A pessoa real é o
   `customer_unique_id` (96 096): 3 345 encomendas pertencem a clientes que
   voltaram a comprar. Contar clientes por `customer_id` sobrestima-os.

### Tarefa 2 — Esquema em estrela

Diagrama, grão, medidas e decisões: [`architecture/star_schema.md`](architecture/star_schema.md).

- **Grão:** um item de uma encomenda (`order_id`, `order_item_id`).
- **Fact:** `fact_sales`, com as medidas `price` e `freight_value`.
- **Dimensões:** `dim_date`, `dim_product`, `dim_seller`, `dim_customer`, `dim_location`.
- **Decisão não óbvia:** a `dim_customer` tem uma linha por pessoa
  (`customer_unique_id`) e não por `customer_id`, que é criado a cada encomenda.

### Tarefa 3 — Implementação (`sql/build_model.sql`)

```bash
python src/run_sql.py sql/build_model.sql northmart.duckdb
```

O script é idempotente (`CREATE OR REPLACE`) e constrói, por esta ordem:

1. **Camada raw** — os 9 CSV e o JSON carregados sem alterações (`raw_*`).
2. **`dim_date`** — gerada, um dia por linha de 2016-01-01 a 2018-12-31 (1 096 dias).
3. **`dim_product`** — `LEFT JOIN` à tradução; categoria em falta → nome em PT ou `unknown`.
4. **`dim_seller`** — CSV `LEFT JOIN` perfis JSON achatados (`profile.tier`, …),
   deduplicados (versão de `updated_at` mais recente) e com `tier` normalizado.
5. **`dim_customer`** — uma linha por `customer_unique_id`.
6. **`dim_location`** — uma linha por morada (CEP + cidade + estado).
7. **`fact_sales`** — um item por linha; as chaves naturais são trocadas pelas chaves
   substitutas (`row_number()`) através de `LEFT JOIN` às dimensões. Cada venda guarda
   a morada daquela compra (`location_key`), por isso o histórico não se perde.
8. **Verificações referenciais.**

Resultado das verificações:

| Verificação | Resultado |
|---|---|
| Linhas da fact = linhas de `raw_order_items` | 112 650 = 112 650 |
| Órfãos (FK sem dimensão): date / product / seller / customer / location | 0 / 0 / 0 / 0 / 0 |
| Duplicados no grão (`order_id`, `order_item_id`) | 0 |
| Receita total raw vs fact | 13 591 643,70 = 13 591 643,70 |
| Uma linha por chave natural em cada dimensão | sim (32 951 produtos, 3 095 vendedores, 96 096 clientes, 15 034 moradas) |
| Tiers após normalização | bronze 1 828 · silver 919 · gold 308 · `NULL` 40 (sem perfil) |

### Tarefa 4 — Parquet e benchmark

```bash
python src/run_sql.py sql/export.sql northmart.duckdb   # exporta a fact em 3 formatos
python src/benchmark.py                                  # mede tamanhos e tempos
```

**Exportação** ([`sql/export.sql`](sql/export.sql)), para `data/curated/`:
`fact_sales.csv`, `fact_sales.parquet` e `fact_sales_by_month/` — Parquet particionado
por `year_month` (AAAAMM, `date_key // 100`), em formato Hive (`year_month=201805/`).
O mês foi escolhido por ser o filtro da query Q2 e por dar ~24 partições de tamanho
equilibrado; `date_key` ou `product_key` criariam centenas/milhares de ficheiros
minúsculos, e `order_status` é desequilibrado (~97 % `delivered`) e não é filtrado
por nenhuma query.

**Método** ([`src/benchmark.py`](src/benchmark.py), queries em
[`sql/benchmark_queries.sql`](sql/benchmark_queries.sql)):
- as 3 queries têm o mesmo texto nos 3 formatos — correm sobre uma view `fact` que
  aponta, à vez, para cada ficheiro; a Q3 junta à `dim_product` da base de dados;
- por formato e query: 1 execução de aquecimento (descartada) + 5 execuções
  cronometradas com `time.perf_counter`; reporta-se a mediana, o mínimo e o máximo;
- o script confirma que os 3 formatos devolvem resultados idênticos;
- DuckDB 1.5.6, Windows 11, portátil pessoal, ficheiros em disco local.

**Resultados** (também em [`evidence/benchmark.md`](evidence/benchmark.md)):

| Formato | Tamanho (MB) | Q1 receita/mês (ms) | Q2 um mês (ms) | Q3 top 5 categorias (ms) |
|---|---:|---:|---:|---:|
| CSV | 9,33 | 178,2 | 184,3 | 218,1 |
| Parquet | 4,83 | 9,7 | 3,8 | 20,6 |
| Parquet particionado (mês) | 5,33 | 23,2 | 16,6 | 43,8 |

_(medianas de 5 execuções)_

### Tarefa 5 — Data warehouse, data lake ou lakehouse?

A NorthMart seria mais bem servida por um **data warehouse**. Os seus dados são
pequenos e estruturados, e os problemas dos analistas são relatórios lentos e
joins feitos de forma diferente por cada um.

Primeiro, no nosso benchmark, a receita por mês demorou 178,2 ms em CSV e 9,7 ms
em Parquet — 18 vezes mais rápido. Um warehouse com armazenamento colunar e um
único modelo em estrela, com as regras de limpeza aplicadas uma vez, resolve a
lentidão e a inconsistência.

Segundo, a tabela de factos ocupa apenas 4,83 MB e o particionamento por mês
tornou a query de um só mês mais lenta (16,6 ms contra 3,8 ms). A este volume, as
técnicas de data lake acrescentam complexidade sem benefício.

Um lakehouse passaria a compensar se o volume crescesse várias ordens de grandeza
ou se chegassem dados não estruturados, como imagens de produtos.

---

## PA2 — Pipeline diário orquestrado (API → raw → dbt → Airflow)

> Evidências em [`evidence/`](evidence/), recolhidas num backfill dos 14 dias corrido a
> 14/11/2026 (macOS, Python 3.12, Airflow 3.4.0, dbt-core 1.12.6, DuckDB 1.5.6).

### Visão geral

```
mock API (HTTP) ──extract──► data/raw/<dia>/page_<n>.json ──load──► raw_api_orders
     ──dbt run stg_orders──► stg_orders ──dbt test──► ✔ ──dbt run fact_sales──► fact_sales
```

Diagrama completo e decisões: [`architecture/pipeline.md`](architecture/pipeline.md).

Cada execução da DAG trata **um dia** (`{{ ds }}`). O pipeline só fala com a API por
HTTP; as dimensões ficam como na PA1 e só a `fact_sales` é alimentada pelo pipeline.

| Peça | Ficheiro |
|---|---|
| API de teste (fornecida) | [`mock_api.py`](mock_api.py) |
| Extração | [`src/extract.py`](src/extract.py) |
| Load para a camada raw | [`src/load.py`](src/load.py) |
| Projeto dbt | [`dbt/`](dbt/) |
| DAG | [`airflow/dags/northmart_pa2.py`](airflow/dags/northmart_pa2.py) |
| Arranque do Airflow | [`airflow/start_airflow.sh`](airflow/start_airflow.sh) |

### Reprodução

O Airflow não corre no Windows, por isso **todos os comandos desta secção correm no
Ubuntu (WSL2)**, na raiz do repositório (`/mnt/c/.../ED-work`). Requisitos: os dados
da PA1 em `data/source/` e o ficheiro `northmart_api_feed.parquet` (página da
disciplina), também em `data/source/`.

**1. Ambientes (uma vez).** Dois ambientes fora do repositório: um para o pipeline e
o dbt, outro para o Airflow, para as dependências não entrarem em conflito.

```bash
sudo apt install -y python3-venv
python3 -m venv ~/venvs/pipeline
~/venvs/pipeline/bin/pip install -r requirements.txt -r requirements-dbt.txt
python3 -m venv ~/venvs/airflow
~/venvs/airflow/bin/pip install "apache-airflow==3.4.0" \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.0/constraints-3.14.txt
```

_(As constraints têm de corresponder à versão do Python: aqui 3.14. Noutra versão,
troca-se o número no nome do ficheiro, por exemplo `constraints-3.12.txt`. O pipeline
também foi corrido em macOS com Python 3.12; aí, se a instalação do dbt falhar com
`CERTIFICATE_VERIFY_FAILED`, falta instalar os certificados do Python
(`Install Certificates.command`).)_

**2. Base de dados (uma vez).** Constrói as dimensões da PA1 e esvazia a fact:

```bash
~/venvs/pipeline/bin/python src/run_sql.py sql/build_model.sql northmart_pa2.duckdb
~/venvs/pipeline/bin/python src/run_sql.py sql/prepare_pa2.sql northmart_pa2.duckdb
```

**3. Arrancar a API e o Airflow** (cada um no seu terminal, e deixá-los abertos):

```bash
~/venvs/pipeline/bin/python -m uvicorn mock_api:app --port 8000   # terminal 1
bash airflow/start_airflow.sh                                     # terminal 2 → http://localhost:8080
```

Utilizador `admin`; a password está em `~/airflow/simple_auth_manager_passwords.json.generated`.

**4. Correr o pipeline** (terminal 3):

```bash
export AIRFLOW_HOME=~/airflow PATH=~/venvs/airflow/bin:$PATH
airflow dags unpause northmart_pa2
# um dia
airflow dags trigger northmart_pa2 --logical-date 2018-05-03T00:00:00+00:00
# backfill dos 14 dias, um dia de cada vez (o DuckDB só aceita um escritor)
airflow backfill create --dag-id northmart_pa2 --from-date 2018-05-01 --to-date 2018-05-14 --max-active-runs 1
# reprocessar um dia que já correu (completed = dia que passou; failed = dia que falhou)
airflow backfill create --dag-id northmart_pa2 --from-date 2018-05-03 --to-date 2018-05-03 --reprocess-behavior completed --max-active-runs 1
```

Contar as linhas (com nenhuma tarefa a correr, por causa do bloqueio do DuckDB):

```bash
# total da fact
~/venvs/pipeline/bin/python -c "import duckdb; print(duckdb.connect('northmart_pa2.duckdb', read_only=True).sql('SELECT count(*) FROM fact_sales').fetchone())"
# linhas por dia no raw e na fact
~/venvs/pipeline/bin/python src/run_sql.py sql/pa2_counts.sql northmart_pa2.duckdb
```

Cada passo também pode correr à mão, sem Airflow (útil para depurar):

```bash
~/venvs/pipeline/bin/python src/extract.py 2018-05-03
~/venvs/pipeline/bin/python src/load.py 2018-05-03
~/venvs/pipeline/bin/dbt run  --project-dir dbt --profiles-dir dbt --select stg_orders --vars "{execution_date: '2018-05-03'}"
~/venvs/pipeline/bin/dbt test --project-dir dbt --profiles-dir dbt --select stg_orders --vars "{execution_date: '2018-05-03'}"
~/venvs/pipeline/bin/dbt run  --project-dir dbt --profiles-dir dbt --select fact_sales --vars "{execution_date: '2018-05-03'}"
```

### Tarefa 1 — Extração e landing raw

**Extração** ([`src/extract.py`](src/extract.py)) — `python src/extract.py <dia>`:
- **Paginação:** pede a página 1, lê `total_pages` da resposta e continua até à última.
- **Retry:** um `503` (serviço indisponível) é repetido até 5 vezes, com espera
  crescente (1 s, 2 s, 3 s, …); ao fim de 5 tentativas a tarefa falha.
- **Erros que não se repetem:** um `400` (pedido mal feito, ex.: data inválida) falha
  logo — repetir o mesmo pedido daria o mesmo erro.
- **Raw sem alterações:** cada resposta é gravada tal como chegou (`resposta.text`) em
  `data/raw/<dia>/page_<n>.json`. A pasta só é criada depois de uma resposta válida.
- Limitação conhecida: erros de ligação ou *timeout* não são repetidos.

**Load** ([`src/load.py`](src/load.py)) — `python src/load.py <dia>`:
- Lê os JSON do dia com `read_json` e desdobra os itens com `unnest` para a tabela
  `raw_api_orders` (uma linha por item, mais a coluna `extraction_date`).
- **Todas as colunas são `VARCHAR`:** um dia com dados corrompidos (ex.: um preço que
  não é número) é carregado na mesma e os problemas são apanhados pelos testes, em vez
  de o load rebentar sem dizer porquê.
- **Idempotente:** numa transação, apaga primeiro as linhas desse `extraction_date` e
  insere-as de novo — recarregar um dia não duplica linhas.
- Fecha a ligação no fim: o DuckDB só aceita um processo a escrever de cada vez.

### Tarefa 2 — Modelos dbt

- [`stg_orders`](dbt/models/staging/stg_orders.sql) (view): os itens **de um só dia**
  (`WHERE extraction_date = var('execution_date')`), com tipos corretos (`TRY_CAST`:
  um valor inválido fica `NULL` e é apanhado pelos testes) e `order_status` normalizado
  (`lower(trim(...))`).
- [`fact_sales`](dbt/models/marts/fact_sales.sql) (**incremental**, `delete+insert`,
  `unique_key = [order_id, order_item_id]`): troca as chaves naturais pelas chaves
  substitutas das dimensões da PA1, com o mesmo grão e as mesmas colunas. Ao
  reprocessar um dia, as linhas desse dia são apagadas e inseridas de novo.
- As dimensões e `raw_customers` são declaradas como `source` em
  [`sources.yml`](dbt/models/staging/sources.yml) e não são alteradas pelo dbt.
- Os `LEFT JOIN` às dimensões são de propósito: um item sem correspondência não
  desaparece em silêncio — é apanhado pelos testes antes de chegar à fact.

### Tarefa 3 — Testes dbt

Os testes correm sobre o `stg_orders` (o lote do dia), **antes** de a fact ser
atualizada. 10 testes, em [`schema.yml`](dbt/models/staging/schema.yml) e
[`dbt/tests/`](dbt/tests/):

| Categoria | Teste | O que garante |
|---|---|---|
| Unicidade | [`item_unico`](dbt/tests/item_unico.sql) | o par (`order_id`, `order_item_id`) — o grão da fact — não se repete |
| Não nulo | `not_null` em `order_id`, `customer_id`, `price` | campos essenciais preenchidos (e com tipo válido, por causa do `TRY_CAST`) |
| Integridade referencial | `relationships` `product_id` → `dim_product`, `seller_id` → `dim_seller`, `customer_id` → `raw_customers` | cada item encontra o produto, o vendedor e o cliente |
| Valores aceites | `accepted_values` em `order_status` | só os 8 estados conhecidos |
| Intervalo aceite | [`price_positivo`](dbt/tests/price_positivo.sql) | `price > 0` |
| Regra de negócio | [`compra_no_dia_do_lote`](dbt/tests/compra_no_dia_do_lote.sql) | a data de compra de cada item é o dia do lote (e é uma data válida) |

Os testes personalizados devolvem as **linhas que violam a regra**: 0 linhas = PASS.
A regra de negócio usa `IS DISTINCT FROM` em vez de `<>` para também falhar quando a
data é inválida (`NULL`).

Num dia limpo (2018-05-03): `PASS=10`. Para confirmar que os testes falham quando
devem, foram inseridos numa cópia da base de dados um item duplicado, um cliente
inexistente, um preço negativo e duas datas erradas: falharam `item_unico`,
`relationships` do `customer_id`, `price_positivo` e `compra_no_dia_do_lote`.

Output do `dbt test`:
- dia limpo, `PASS=10`: [`evidence/dbt_test_2018-05-03_limpo.txt`](evidence/dbt_test_2018-05-03_limpo.txt)
- dia corrompido, `PASS=7 ERROR=3`: [`evidence/dbt_test_2018-05-09_corrompido.txt`](evidence/dbt_test_2018-05-09_corrompido.txt)

### Tarefa 4 — DAG no Airflow

[`airflow/dags/northmart_pa2.py`](airflow/dags/northmart_pa2.py):

```
extract >> load >> transform_staging >> test >> transform_marts
```

- **Agendamento diário** (`@daily`), de 2018-05-01 a 2018-05-14; cada execução passa o
  seu dia (`{{ ds }}`) aos scripts e ao dbt (`--vars`).
- **Testes entre o staging e o mart:** se a tarefa `test` falhar, a `transform_marts`
  não corre (`upstream_failed`) e a `fact_sales` desse dia não é tocada.
- **`max_active_runs=1`:** o backfill corre um dia de cada vez. Com dois dias em
  paralelo, o segundo processo falharia ao abrir o DuckDB, que só aceita um escritor.
  No Airflow 3 o comando de backfill tem o seu próprio limite, por isso leva também
  `--max-active-runs 1`.
- **Caminho do projeto calculado pela DAG** a partir da sua própria localização
  (`Path(__file__).resolve().parents[2]`): corre em qualquer máquina sem editar caminhos.
- **Opções do dbt depois do subcomando** (`dbt run --project-dir dbt ...`): o dbt 1.12
  não as aceita antes de `run`/`test`.
- **`catchup=False`:** os dias antigos não arrancam sozinhos ao ligar a DAG; o backfill
  é lançado à mão (`airflow backfill create`).
- **Reprocessar um dia não duplica:** o load apaga o dia antes de o inserir, e a fact
  usa `delete+insert` pela chave `order_id` + `order_item_id`.

Evidências:
- Grelha do Airflow depois do backfill: [`evidence/airflow_grid.png`](evidence/airflow_grid.png)
  — 13 execuções a verde e a de 2018-05-09 a vermelho.
- Linhas por dia no raw e na fact depois do backfill:
  [`evidence/pa2_counts.txt`](evidence/pa2_counts.txt) — 4 471 no raw, 4 059 na fact.
- Reprocessar 2018-05-03 pelo Airflow não duplicou linhas: a `fact_sales` tinha 4 059
  linhas antes e 4 059 depois (357 desse dia antes e depois, 0 duplicados no grão):
  [`evidence/idempotencia_2018-05-03.txt`](evidence/idempotencia_2018-05-03.txt).

### Tarefa 5 — Incidente

**Dia corrompido: 2018-05-09.** No `dbt test` desse dia falharam três testes
(`PASS=7 ERROR=3`, ver
[`evidence/dbt_test_2018-05-09_corrompido.txt`](evidence/dbt_test_2018-05-09_corrompido.txt)):

| Teste que falhou | Linhas | Defeito no lote |
|---|---:|---|
| `item_unico` | 20 | 20 pares (`order_id`, `order_item_id`) aparecem duas vezes |
| `not_null` em `customer_id` | 10 | itens sem cliente |
| `price_positivo` | 15 | preços negativos (o mais baixo é −299,00) |

O lote tem 412 linhas e 62 têm pelo menos um defeito. Um perfil da `raw_api_orders`
confirmou que não há outro tipo de defeito nesse dia e que os outros 13 dias estão limpos.

A grelha mostra a tarefa `test` a vermelho e a `transform_marts` em `upstream_failed`,
por isso a `fact_sales` não foi atualizada nesse dia: o raw tem 412 linhas de
2018-05-09 e a fact tem 0. A fact ficou com 4 059 linhas, as dos 13 dias limpos
(4 471 − 412), ver [`evidence/pa2_counts.txt`](evidence/pa2_counts.txt).

Como tratar o lote:

1. O lote de 2018-05-09 fica guardado tal como chegou (JSON em `data/raw/2018-05-09/` e linhas em `raw_api_orders`), sem correções à mão, para servir de prova e permitir repetir o processamento.
2. A `fact_sales` desse dia não é atualizada: a DAG parou na tarefa `test` e a `transform_marts` não correu, por isso os relatórios mostram um dia em falta, e não números errados.
3. A equipa responsável pela API é avisada com os testes que falharam (`item_unico`, `not_null` do `customer_id` e `price_positivo`) e exemplos das linhas com defeito, para corrigir os dados na origem.
4. Quando chegarem dados corrigidos, corre-se de novo a DAG para esse dia: o extract volta a pedir os dados à API e o load substitui o lote antigo, porque apaga primeiro as linhas desse dia.
5. Se os testes passarem, a `transform_marts` atualiza a fact com `delete+insert` pela chave `order_id` + `order_item_id`, por isso repetir o dia não cria duplicados.

### Tarefa 6 — Tarefa mais lenta

Nas durações do Airflow (13 dias limpos do backfill,
[`evidence/airflow_task_durations.txt`](evidence/airflow_task_durations.txt)), a tarefa
mais lenta foi a **`transform_staging`**: 5,4 s em média, contra 4,2 s (`test`), 3,9 s
(`transform_marts`), 2,2 s (`load`) e 2,1 s (`extract`). A view cria-se em 0,04 s; o
resto é o arranque do dbt, que nessa tarefa reanalisa o projeto inteiro porque o
`--vars` mudou de dia. Otimização: juntar os três passos numa só chamada,
`dbt build --select stg_orders+`, que arranca uma vez e não carrega a fact se um teste
falhar. Medido à mão: 3,1 s contra 7,8 s.

---

## PA3 — Proteção de dados e exploração de uma ferramenta (Apache Spark)

> Evidências em [`evidence/`](evidence/), recolhidas a 25/11/2026 (macOS, Apple M2 com
> 8 núcleos e 8 GB, Python 3.12, dbt-core 1.12.6, DuckDB 1.5.6, PySpark 4.3.0, Java 25).

### Visão geral

| Parte | Tarefa | Onde está |
|---|---|---|
| A | 1 · Inventário de dados pessoais | [`architecture/data_inventory.md`](architecture/data_inventory.md) |
| A | 2 · Proteção nos modelos dbt | [`dbt/macros/pseudonymize.sql`](dbt/macros/pseudonymize.sql), [`stg_customers`](dbt/models/staging/stg_customers.sql), [`dim_customer`](dbt/models/marts/dim_customer.sql), [`dim_location`](dbt/models/marts/dim_location.sql), [`fact_sales`](dbt/models/marts/fact_sales.sql) |
| A | 3 · Apagamento de um cliente | [`src/erase_customer.py`](src/erase_customer.py), [`sql/erase_customer.sql`](sql/erase_customer.sql) |
| B | 4 · Spark a correr, exemplo e log | [`exploration/spark_example.py`](exploration/spark_example.py), [`exploration/log.md`](exploration/log.md) |
| B | 5 · Experiência Spark vs DuckDB | [`exploration/spark_vs_duckdb.py`](exploration/spark_vs_duckdb.py) |
| B | 6 · Avaliação | nesta secção |

O pipeline é o da PA2. O que mudou: a `dim_customer` e a `dim_location` deixaram de ser
tabelas herdadas da PA1 e passaram a ser **modelos dbt protegidos**, e o dbt precisa de
uma chave secreta que vive fora do repositório.

### Reprodução

Na raiz do repositório, com os ambientes e a base de dados da PA2 já criados.

**1. Chave do hash (uma vez).** A chave fica no ficheiro `.env`, que está no `.gitignore`.

```bash
cp .env.example .env
~/venvs/pipeline/bin/python -c "import secrets; print(secrets.token_hex(32))"   # colar no .env
```

**2. Dimensões protegidas** (uma vez, e de novo se a chave mudar):

```bash
set -a && . ./.env && set +a      # carrega a chave para o ambiente
~/venvs/pipeline/bin/dbt run --select dim_customer dim_location --project-dir dbt --profiles-dir dbt --vars "{execution_date: '2018-05-01'}"
```

**3. Reprocessar os 14 dias** com a API e o Airflow a correr, como na PA2. A DAG carrega
o `.env` antes de cada chamada ao dbt.

```bash
airflow backfill create --dag-id northmart_pa2 --from-date 2018-05-01 --to-date 2018-05-14 --reprocess-behavior completed --max-active-runs 1
```

**4. Verificar a proteção** (com nenhuma tarefa a correr):

```bash
~/venvs/pipeline/bin/python src/run_sql.py sql/pa3_protection.sql northmart_pa2.duckdb
~/venvs/pipeline/bin/dbt test --select dim_customer dim_location marts_sem_dados_pessoais --project-dir dbt --profiles-dir dbt --vars "{execution_date: '2018-05-03'}"
```

**5. Apagar um cliente:**

```bash
~/venvs/pipeline/bin/python src/erase_customer.py <identificador> --dry-run   # só mostra o que seria apagado
~/venvs/pipeline/bin/python src/erase_customer.py <identificador>             # apaga e grava a evidência
```

**6. Spark** (precisa de um Java 17, 21 ou 25 instalado):

```bash
~/venvs/pipeline/bin/pip install -r exploration/requirements.txt
~/venvs/pipeline/bin/python src/run_sql.py exploration/export_dim_product.sql northmart_pa2.duckdb
~/venvs/pipeline/bin/python exploration/spark_example.py > evidence/spark_example.txt
~/venvs/pipeline/bin/python exploration/spark_vs_duckdb.py
```

### Parte A — Proteção de dados

#### Tarefa 1 — Inventário de dados pessoais

A tabela completa está em [`architecture/data_inventory.md`](architecture/data_inventory.md):
todos os campos das encomendas em bruto (API e Olist), dos clientes e dos perfis de
vendedores, cada um classificado como **identificador**, **quase-identificador** ou
**não pessoal**, com a finalidade e o prazo de retenção do que guardamos.

Resumo do que chega aos marts:

| Dado na origem | Classificação | Nos marts |
|---|---|---|
| `customer_id`, `customer_unique_id` | identificador | só o `customer_hash` (hash com chave) |
| CEP e cidade do cliente | quase-identificador | não entram |
| estado do cliente | quase-identificador | `state` e `region` na `dim_location` |
| data e hora da compra | quase-identificador | só o dia (`date_key`) |
| email e telefone do vendedor | identificador | não entram (já excluídos na PA1) |
| título e texto das reviews | texto livre | não entram |

Retenção por camada: `data/raw/` 90 dias, tabelas `raw_*` 13 meses, marts 5 anos e o
`customer_hash` 24 meses depois da última compra.

#### Tarefa 2 — Proteção no pipeline

**Identificador do cliente: hash com chave.** A macro
[`pseudonymize`](dbt/macros/pseudonymize.sql) calcula
`sha256(chave || '|' || customer_unique_id)`. A chave é lida da variável de ambiente
`NORTHMART_HASH_KEY` com `env_var()`; sem ela o dbt recusa correr
(`Env var required but not provided`). O modelo
[`stg_customers`](dbt/models/staging/stg_customers.sql) aplica a macro e é *ephemeral*:
não cria nada na base de dados, por isso a ligação entre identificador e hash não fica
guardada. A [`dim_customer`](dbt/models/marts/dim_customer.sql) fica só com
`customer_key` e `customer_hash`: 96 096 linhas, uma por pessoa.

**Localização: generalizada.** A [`dim_location`](dbt/models/marts/dim_location.sql)
passou de CEP, cidade e estado para `state` e `region`: 27 linhas. A escolha foi medida
em `raw_customers`:

| Nível | Grupos | Grupo mais pequeno | Grupos com 1 só pessoa |
|---|---:|---:|---:|
| CEP + cidade + estado | 15 034 | 1 | 3 136 |
| cidade + estado | 4 310 | 1 | 1 295 |
| estado | 27 | 45 | 0 |

**Texto livre: nunca entra.** Nenhum modelo lê `raw_reviews`. O teste
[`marts_sem_dados_pessoais`](dbt/tests/marts_sem_dados_pessoais.sql) falha se alguma
coluna com nome de identificador, CEP, cidade, contacto ou comentário aparecer na
`fact_sales`, na `dim_customer` ou na `dim_location`.

Evidência: [`evidence/pa3_protection.txt`](evidence/pa3_protection.txt) e
[`evidence/dbt_test_pa3_marts.txt`](evidence/dbt_test_pa3_marts.txt) (`PASS=8`). Depois
de reprocessar os 14 dias a fact ficou como na PA2: 4 059 linhas, com o dia 2018-05-09
a falhar nos testes. A análise continua possível: receita por região e 22 clientes que
voltaram a comprar em 3 500, sem saber quem são.

**Porque é que o resultado é pseudonimizado e não anonimizado.** Anonimizar é tornar
impossível voltar à pessoa, para qualquer um e para sempre; dados assim deixam de ser
dados pessoais. Os nossos marts não chegam lá, por quatro razões:

1. **O hash é reversível para quem tem a chave.** Com a chave e um
   `customer_unique_id` conhecido, recalcula-se o hash e encontra-se a pessoa. É assim
   que o próprio apagamento da Tarefa 3 localiza a linha na `dim_customer`.
2. **A tabela de origem continua a existir.** `raw_customers` guarda os identificadores
   em claro; quem tiver acesso à camada raw e à chave refaz a ligação toda.
3. **O pseudónimo é estável.** A mesma pessoa tem sempre o mesmo `customer_hash`, por
   isso todas as suas compras continuam ligadas entre si. É o que permite contar
   clientes que voltam, e é também o que permite seguir o histórico de uma pessoa.
4. **Os quase-identificadores que ficam ainda isolam pessoas.** Nas vendas carregadas
   pelo pipeline, o estado menos frequente tem 1 só cliente (por região, o grupo mais
   pequeno tem 56). Quem souber que alguém desse estado comprou num certo dia encontra
   as linhas dessa pessoa. O `order_id` também se mantém, e liga à pessoa através do
   sistema de origem.

Por isso os marts continuam a ser **dados pessoais** para o RGPD: aplicam-se os prazos
de retenção, o controlo de acessos e o direito ao apagamento. O que a pseudonimização
dá é redução de risco: quem consulta os marts sem a chave e sem a camada raw não vê
quem é o cliente. Mudar a chave obriga a reconstruir a `dim_customer` e a reprocessar a
fact, porque a `customer_key` é atribuída pela ordem do hash.

#### Tarefa 3 — Apagamento

`python src/erase_customer.py <identificador>` aceita o `customer_unique_id` (a pessoa)
ou um `customer_id` (uma encomenda dela) e trata todas as camadas:

1. **Identifica** ([`sql/erase_customer.sql`](sql/erase_customer.sql)): a pessoa, todos
   os seus `customer_id` (a origem cria um por encomenda) e todas as suas encomendas,
   nas duas fontes (`raw_orders` e `raw_api_orders`).
2. **Conta** as linhas dessa pessoa em cada camada (o "antes").
3. **Apaga as tabelas** numa só transação, tudo ou nada: `fact_sales`, `dim_customer`
   (a linha é encontrada recalculando o hash com a chave), `raw_api_orders`,
   `raw_order_items`, `raw_payments`, `raw_reviews`, `raw_orders` e `raw_customers`.
4. **Reescreve os ficheiros** sem as linhas da pessoa: os JSON de `data/raw/` e as
   exportações de `data/curated/` (CSV, Parquet e Parquet particionado).
5. **Conta de novo** (o "depois") e grava `evidence/erasure_<8 caracteres>.txt`. O
   identificador aparece cortado: a evidência não pode voltar a guardar o dado apagado.

Se o cliente não existir, o script termina com "não encontrado: nada foi alterado", o
que também acontece numa segunda execução para o mesmo cliente.

**Evidência** ([`evidence/erasure_02e9109b.txt`](evidence/erasure_02e9109b.txt)). O pedido
foi executado a 25/11/2026 para um cliente escolhido por nós, que existe em todas as
camadas: 3 `customer_id` e 3 encomendas, uma de 2017 e duas nos 14 dias da API. O
identificador do cliente que pediu o apagamento não chegou a ser fornecido, por isso
escolhemos um cliente que aparece em todas as camadas (marts, tabelas raw, JSON de
`data/raw/` e as três exportações de `data/curated/`), para o procedimento ser posto à
prova em cada uma delas. O script aceita qualquer outro identificador sem alterações.

| Camada | Antes | Depois |
|---|---:|---:|
| marts · `fact_sales` | 4 | 0 |
| marts · `dim_customer` | 1 | 0 |
| raw · `raw_api_orders` | 4 | 0 |
| raw · `raw_order_items` | 5 | 0 |
| raw · `raw_payments` | 3 | 0 |
| raw · `raw_reviews` | 3 | 0 |
| raw · `raw_orders` | 3 | 0 |
| raw · `raw_customers` | 3 | 0 |
| ficheiros · `data/raw/*.json` | 4 | 0 |
| ficheiros · `curated/fact_sales.csv` | 5 | 0 |
| ficheiros · `curated/fact_sales.parquet` | 5 | 0 |
| ficheiros · `curated/fact_sales_by_month/` | 5 | 0 |
| **Total** | **45** | **0** |

Conferido à parte, o total de cada camada desceu exatamente o número de linhas do cliente:

| Total de linhas | Antes | Depois |
|---|---:|---:|
| `fact_sales` | 4 059 | 4 055 |
| `dim_customer` | 96 096 | 96 095 |
| `raw_api_orders` e itens nos JSON | 4 471 | 4 467 |
| `raw_order_items` e cada exportação de `data/curated/` | 112 650 | 112 645 |
| `raw_orders` e `raw_customers` | 99 441 | 99 438 |

Os esquemas dos ficheiros ficaram iguais, a fact continua sem chaves a `NULL`, e os três
formatos exportados continuam a dar o mesmo resultado. Só foram reescritos os ficheiros
que tinham linhas do cliente: o CSV, o Parquet e duas das 24 partições mensais. Uma
segunda execução para o mesmo cliente responde "não encontrado". O procedimento tinha
sido ensaiado antes numa cópia isolada da base e das pastas de dados.

As evidências das Tarefas 2, 4 e 5 foram recolhidas **antes** deste apagamento, por isso
mostram os totais anteriores: 112 650 linhas na fact exportada e 22 clientes que
voltaram a comprar em 3 500. Agora são 112 645 linhas, e 21 em 3 499.

**O que o apagamento não alcança** (limitações conhecidas):

- `data/source/` são os ficheiros de origem, que o enunciado manda nunca editar. Se a
  base for reconstruída a partir deles, o cliente volta: o pedido tem de ser tratado
  também no sistema de origem.
- A API de origem continua a servir as encomendas do cliente. Reprocessar os dias
  2018-05-13 ou 2018-05-14 voltaria a pô-las na camada raw; como o cliente já não existe
  em `raw_customers`, o teste `relationships` falharia (3 itens e 1 item) e a fact não
  seria atualizada nesses dias.
- O histórico do git guarda versões antigas dos ficheiros de `data/curated/`.
- O DuckDB marca as linhas como apagadas e só liberta o espaço mais tarde. O script
  faz `CHECKPOINT`; para garantir a remoção física seria preciso reescrever o ficheiro
  da base.
- Cópias de segurança e ficheiros já entregues a terceiros ficam fora do script.

### Parte B — Exploração do Apache Spark

#### Tarefa 4 — Spark a correr e exemplo mínimo

O Spark corre em **modo local** (`local[*]`): tudo dentro de um processo Java neste
computador, com uma thread por núcleo. Instala-se com `pip install pyspark` e precisa
de um Java instalado.

O exemplo [`exploration/spark_example.py`](exploration/spark_example.py) lê a
`fact_sales` e a `dim_product` em Parquet, calcula a receita por mês com a API de
DataFrames e as 5 categorias com mais receita com Spark SQL, mostra o plano de execução
e confirma no DuckDB que o resultado é o mesmo. Output em
[`evidence/spark_example.txt`](evidence/spark_example.txt): 112 650 linhas lidas,
24 meses, receita total de 13 591 643,70 nos dois motores.

O log do que foi tentado, do que falhou e de como se resolveu está em
[`exploration/log.md`](exploration/log.md). Os três problemas principais:

| O que falhou | Como se resolveu |
|---|---|
| O Spark não lê o ficheiro `.duckdb` (`No suitable driver`) | exportar a `dim_product` para Parquet, o formato que os dois motores leem |
| `date_key // 100` dá erro de sintaxe no Spark SQL | no Spark a divisão inteira é `div` |
| Os tempos do Spark oscilam muito de execução para execução | 30 execuções por medição em vez de 5, com mediana, mínimo e máximo |

#### Tarefa 5 — Experiência

**Pergunta:** com os dados da NorthMart, a mesma agregação é mais rápida em Spark ou em
DuckDB, e porquê?

**Método** ([`exploration/spark_vs_duckdb.py`](exploration/spark_vs_duckdb.py)), o do
benchmark da PA1: os dois motores leem os mesmos ficheiros Parquet; as queries são as de
[`sql/benchmark_queries.sql`](sql/benchmark_queries.sql), com o mesmo texto nos dois; a
1.ª execução é guardada à parte e seguem-se 30 execuções cronometradas, das quais se
reporta a mediana; confirma-se que os dois motores devolvem o mesmo resultado.

**Resposta: o DuckDB, em todas as medições.** Tempos em milissegundos
([`evidence/spark_vs_duckdb.md`](evidence/spark_vs_duckdb.md)):

Arranque do motor: DuckDB 6 ms, Spark 4,5 s.

*Parte A — as 3 queries da PA1 no tamanho real (112 650 linhas, 5 MB)*

| Query | DuckDB | Spark | Spark / DuckDB | DuckDB 1.ª execução | Spark 1.ª execução |
|---|---:|---:|---:|---:|---:|
| Q1 receita por mês | 2,1 | 86,1 | 41x | 3,4 | 1 063,5 |
| Q2 um mês (2018-05) | 0,9 | 36,7 | 41x | 2,8 | 102,2 |
| Q3 top 5 categorias | 5,8 | 125,8 | 22x | 10,7 | 275,2 |

*Parte B — a Q1 com a fact 1, 10 e 100 vezes maior*

| Tamanho | Linhas | Parquet (MB) | DuckDB | Spark | Spark / DuckDB |
|---|---:|---:|---:|---:|---:|
| x1 | 112 650 | 5 | 2,0 | 73,1 | 37x |
| x10 | 1 126 500 | 48 | 4,6 | 98,8 | 21x |
| x100 | 11 265 000 | 483 | 27,2 | 156,0 | 6x |

*Parte C — a Q1 no tamanho real com o Spark afinado (DuckDB: 1,9 ms)*

| Configuração do Spark | Mediana | Spark / DuckDB |
|---|---:|---:|
| 8 núcleos, 200 partições de shuffle (por omissão) | 55,4 | 29x |
| 8 núcleos, 1 partição de shuffle | 38,4 | 20x |
| 1 núcleo, 200 partições de shuffle | 54,7 | 29x |
| 1 núcleo, 1 partição de shuffle | 36,2 | 19x |

**Porquê:**

1. **O Spark paga um custo fixo em cada query.** Foi desenhado para repartir trabalho
   por várias máquinas: planeia, divide em jobs e tarefas e troca dados entre partições
   (*shuffle*). Na Q1 são 4 jobs para ler 5 MB. Esse custo paga-se com muitos ou poucos
   dados: com 100 vezes mais linhas o tempo do DuckDB subiu 14 vezes e o do Spark só 2.
2. **Não há nada para distribuir.** 5 MB são 2 partições. Com 1 núcleo ou com 8 a Q1
   demora o mesmo (54,7 e 55,4 ms).
3. **As configurações por omissão são para dados grandes.** Com 1 partição de shuffle
   em vez de 200, a Q1 desce cerca de 30 %. Mesmo afinado, o Spark fica 19 a 20 vezes
   mais lento.
4. **O custo por linha também é maior.** De x10 para x100 são mais 10 milhões de
   linhas: o DuckDB gastou mais 23 ms e o Spark mais 57 ms. A diferença encolhe de 37x
   para 6x porque o custo fixo se dilui, não porque o Spark seja mais rápido por linha.
   Numa só máquina não chegámos a nenhum tamanho em que ele ganhe.
5. **A frio é pior.** Num pipeline diário cada query corre uma vez. Contando o arranque
   e a 1.ª execução da Q1, são cerca de 5,6 s no Spark contra 0,01 s no DuckDB.

**Limites da experiência:** uma só máquina e só o modo local, por isso não medimos
aquilo para que o Spark serve, que é usar várias máquinas; os dados maiores são cópias
da fact; os tempos do Spark oscilam (a Q1 no tamanho real foi medida três vezes ao longo
do script e deu 86, 73 e 55 ms), mas a ordem de grandeza não muda.

#### Tarefa 6 — Avaliação

**Para que serve.** O Apache Spark é um motor de processamento distribuído: divide os
dados em partições e reparte o trabalho por vários computadores, com tolerância a
falhas. Serve quando os dados não cabem numa só máquina ou quando o mesmo motor tem de
fazer batch, streaming e machine learning.

**Quando não usar.** Com dados que cabem na memória de um portátil, como os nossos. A
NorthMart tem 112 650 itens em 5 MB de Parquet: o DuckDB respondeu em 1 a 6 ms e o
Spark em 37 a 126 ms, 22 a 41 vezes mais lento, e demorou 4,5 s só a arrancar. Com 100
vezes mais dados continuou 6 vezes mais lento. Também não serve para consultas
interativas rápidas nem como base de dados transacional.

**O que custa em complexidade.** Uma JVM com uma versão de Java compatível, um pacote
de 456 MB e conceitos novos para a equipa: driver e executores, partições, shuffle,
avaliação preguiçosa e leitura de planos. As configurações por omissão estão pensadas
para dados grandes e têm de ser afinadas. O dialeto SQL difere do DuckDB, e o Spark não
lê a nossa base sem um driver extra. Em produção acresce um cluster para gerir,
monitorizar e pagar.

**A NorthMart deve adotar agora?** Não. O pipeline atual, com DuckDB, dbt e Airflow,
processa um dia em segundos e está muito longe do limite de uma máquina. O Spark traria
custo e complexidade sem nenhum ganho medido. A decisão deve ser revista se o volume
crescer várias ordens de grandeza, se os dados deixarem de caber numa máquina ou se
surgir processamento em streaming. Como os dados já estão em Parquet, essa mudança não
obrigaria a migrar ficheiros: o Spark leu os nossos sem alterações.

### Limitações conhecidas da PA3

- A chave aparece em claro nas pastas `dbt/target/` e `dbt/logs/`, porque o dbt escreve
  lá o SQL compilado. Estão no `.gitignore` e não devem ser entregues nem partilhadas.
- O hash é `sha256(chave || '|' || identificador)` e não um HMAC, porque o DuckDB 1.5.6
  não tem essa função. Não vemos um ataque prático para este uso, mas um HMAC seria a
  construção de referência.
- Ao nível do estado continua a haver grupos de 1 cliente nas vendas carregadas; a
  região é o nível seguro para publicar resultados.
- A `customer_key` vem de `row_number()`: reconstruir a `dim_customer`, por exemplo
  depois de mudar a chave, desloca as chaves, e a fact tem de ser reprocessada a seguir.
