# PA3 · Parte B — Log da exploração do Apache Spark

Ferramenta: **Apache Spark** com PySpark, em modo local. Exploração feita a 25/11/2026
num portátil Apple M2 com 8 núcleos e 8 GB de memória (macOS, Python 3.12.4,
Java Temurin 25.0.1, PySpark 4.3.0, DuckDB 1.5.6).

As medições são anteriores ao apagamento da Tarefa 3: nessa altura a fact exportada
tinha 112 650 linhas. Depois do apagamento tem 112 645, por isso voltar a correr os
scripts dá contagens ligeiramente diferentes.

Ficheiros desta pasta:

| Ficheiro | Para que serve |
|---|---|
| [`requirements.txt`](requirements.txt) | a versão do PySpark usada |
| [`export_dim_product.sql`](export_dim_product.sql) | exporta a `dim_product` para Parquet, para o Spark a conseguir ler |
| [`spark_example.py`](spark_example.py) | Tarefa 4: exemplo mínimo com dados da NorthMart |
| [`spark_vs_duckdb.py`](spark_vs_duckdb.py) | Tarefa 5: a experiência Spark vs DuckDB |

Outputs guardados: [`evidence/spark_example.txt`](../evidence/spark_example.txt),
[`evidence/spark_vs_duckdb.md`](../evidence/spark_vs_duckdb.md) e
[`evidence/spark_vs_duckdb.csv`](../evidence/spark_vs_duckdb.csv).

## Como repetir

```bash
~/venvs/pipeline/bin/pip install -r exploration/requirements.txt
~/venvs/pipeline/bin/python src/run_sql.py exploration/export_dim_product.sql northmart_pa2.duckdb
~/venvs/pipeline/bin/python exploration/spark_example.py > evidence/spark_example.txt
~/venvs/pipeline/bin/python exploration/spark_vs_duckdb.py
```

O Spark precisa de um Java instalado (17, 21 ou 25). A experiência cria cerca de
500 MB de cópias temporárias em `exploration/tmp/` e apaga-as no fim.

## O que tentámos, o que falhou e como resolvemos

Pela ordem em que aconteceu.

| # | O que tentámos | O que aconteceu | Como resolvemos |
|--|----------|------------|------------|
| 1 | Ver se o Java da máquina serve: `java -version` | Java 25.0.1. A documentação do Spark 4.3.0 diz que corre em Java 17, 21 e 25, mas que o Java 25 anterior ao 25.0.3 está *deprecated* desde o Spark 4.2.0. | Não mexemos no Java: arrancou sem erros. Fica o risco anotado. Noutra máquina, a saída segura é um JDK 21 e a variável `JAVA_HOME` a apontar para ele. |
| 2 | Instalar: `pip install pyspark==4.3.0` | Não há *wheel* pronta: o pip descarrega o código-fonte e constrói um pacote de 456 MB. A máquina tinha 3,2 GB livres. | Instalámos com `--no-cache-dir` para não guardar uma segunda cópia. A versão ficou num `requirements.txt` próprio desta pasta, para o pipeline do PA2 não passar a depender do Spark. |
| 3 | Arrancar: `SparkSession.builder.master("local[*]").getOrCreate()` | Arrancou em 8,1 s na primeira vez e em 4 a 6 s nas seguintes, com quatro avisos: `Using incubator modules: jdk.incubator.vector`, `package sun.security.action not in java.base`, `NativeCodeLoader: Unable to load native-hadoop library` e `PySpark does not yet fully support pandas >= 3.0.0`. | Nenhum impede o trabalho. Os dois primeiros vêm do arranque da JVM com Java 25. O terceiro é normal fora de um cluster Hadoop: o Spark usa as classes Java em vez da biblioteca nativa. O quarto não nos afeta porque não convertemos nada para pandas; mantivemos o pandas 3.0.6 para não partir o ambiente do PA1 e do PA2. |
| 4 | Limpar o output | Cada execução enchia o terminal de avisos e barras de progresso (`[Stage 0:> (0 + 1) / 1]`). | `spark.sparkContext.setLogLevel("ERROR")` e a opção `spark.ui.showConsoleProgress=false`. Ao guardar a evidência, os avisos da JVM ficam de fora com `2>/dev/null`. |
| 5 | Ler a fact: `spark.read.parquet("data/curated/fact_sales.parquet")` | Funcionou à primeira: 112 650 linhas, tipos lidos do próprio ficheiro, 2 partições. | Nada a resolver. |
| 6 | Ler a `dim_product` diretamente da base DuckDB, por JDBC (`jdbc:duckdb:northmart_pa2.duckdb`) | `java.sql.SQLException: No suitable driver`. O Spark não traz o driver do DuckDB. Tentar ler o ficheiro `.duckdb` como Parquet deu `[FAILED_READ_FILE.CANNOT_READ_FILE_FOOTER] ... is not a Parquet file`. | Exportámos a dimensão para `data/curated/dim_product.parquet` com o DuckDB (`export_dim_product.sql`). O Parquet é o formato que os dois motores leem, e assim a comparação usa exatamente os mesmos ficheiros. Não seguimos a alternativa de descarregar o driver JDBC. |
| 7 | Reutilizar a view do PA1, que calcula o mês com `date_key // 100` | `[PARSE_SYNTAX_ERROR] Syntax error at or near '/'`. O operador `//` é do DuckDB. | No Spark SQL a divisão inteira é `div`. A diferença ficou só na criação da view `fact`; o texto das 3 queries do PA1 corre igual nos dois motores. |
| 8 | Ler a pasta particionada `fact_sales_by_month/` | Funcionou: 112 650 linhas, a coluna `year_month` foi reconhecida a partir dos nomes das pastas, 8 partições. | Nada a resolver. |
| 9 | Ler os JSON da API em `data/raw/` e desdobrar os itens com `explode(items)` | Funcionou: 53 ficheiros, 4 471 itens, o mesmo número de linhas da `raw_api_orders`. | Nada a resolver. Não entrou no exemplo para o manter mínimo. |
| 10 | Perceber quando é que o Spark calcula | Definir a receita por mês devolve logo um `DataFrame[...]` sem dados. Só o `collect()` lê os ficheiros: demorou cerca de 600 ms na primeira vez e o Spark dividiu o trabalho em 4 jobs. | É o comportamento esperado (avaliação preguiçosa). O exemplo mostra o plano antes de executar e conta os jobs. |
| 11 | Simular mais dados juntando a fact a `range(100)` num só ficheiro | O ficheiro com 11 milhões de linhas tinha só 27 MB: as linhas repetidas ficam seguidas e o Parquet comprime-as quase todas. Não se parece com dados reais. | Passámos a criar 100 cópias do ficheiro original (483 MB) e a ler 1, 10 ou 100 cópias. |
| 12 | Medir com 1 aquecimento e 5 execuções, como no PA1 | Os tempos do Spark oscilam muito: a mediana de blocos de 10 execuções da mesma query variou entre 64 e 167 ms. | Subimos para 30 execuções por medição e guardamos o mínimo e o máximo no CSV. A Q1 no tamanho real é medida três vezes ao longo do script e deu 86, 73 e 55 ms: a conclusão não depende desta oscilação. |
| 13 | Afinar o Spark para dados pequenos | Com 1 partição de shuffle em vez de 200, a Q1 desceu de 55 para 38 ms. Com 1 núcleo em vez de 8 ficou igual (55 ms). | Fica como Parte C da experiência: mesmo afinado, o Spark continua cerca de 20 vezes mais lento do que o DuckDB neste tamanho. |

## O que ficou por resolver

- O Java 25.0.1 funciona mas está marcado como *deprecated* pelo Spark; o correto era atualizar o JDK.
- O aviso do pandas 3 mantém-se. Se um dia usarmos `toPandas()`, é preciso um ambiente à parte com pandas 2.
- Só testámos o modo local. O Spark existe para correr em vários computadores, e isso não foi experimentado: os nossos números medem o custo de o usar numa só máquina, não o que ele consegue fazer num cluster.
- As medições foram feitas num portátil com outros programas abertos. Os valores exatos mudam de execução para execução; a ordem de grandeza não.
