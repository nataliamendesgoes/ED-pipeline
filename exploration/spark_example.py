"""PA3 · Tarefa 4 — Exemplo mínimo em Apache Spark (PySpark, modo local) com dados da NorthMart.

Executar a partir da raiz do repositório:
    python exploration/spark_example.py > evidence/spark_example.txt

O que faz:
1. arranca o Spark em modo local (tudo dentro deste computador);
2. lê a fact_sales e a dim_product exportadas em Parquet (data/curated/);
3. descreve a receita por mês com a API de DataFrames e mostra o plano, ainda sem calcular;
4. executa esse cálculo;
5. calcula as 5 categorias com mais receita com Spark SQL (a mesma query do PA1);
6. confirma no DuckDB que os dois motores dão a mesma resposta.
"""
import time

import duckdb
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

FACT = "data/curated/fact_sales.parquet"
PRODUCT = "data/curated/dim_product.parquet"

TOP_CATEGORIAS = """
    SELECT p.category_en, round(sum(f.price), 2) AS receita
    FROM fact f
    JOIN dim_product p ON f.product_key = p.product_key
    GROUP BY p.category_en
    ORDER BY receita DESC
    LIMIT 5
"""


def titulo(texto):
    print(f"\n=== {texto} ===")


# 1. Arranque. local[*] = modo local, com tantas threads quantos os núcleos da máquina.
inicio = time.perf_counter()
spark = (SparkSession.builder
         .master("local[*]")
         .appName("northmart-exemplo")
         .config("spark.ui.showConsoleProgress", "false")   # sem barras de progresso no output
         .getOrCreate())
spark.sparkContext.setLogLevel("ERROR")                     # esconde os avisos do Spark
arranque = time.perf_counter() - inicio

titulo("1. Arranque")
print(f"Spark {spark.version} · modo {spark.sparkContext.master} · "
      f"{spark.sparkContext.defaultParallelism} núcleos · arranque em {arranque:.1f} s")

# 2. Leitura. O Spark só lê o rodapé dos ficheiros para saber o esquema; os dados ainda não.
fact = spark.read.parquet(FACT)
product = spark.read.parquet(PRODUCT)

titulo("2. Dados lidos")
print(f"fact_sales:  {fact.count():>7} linhas · {len(fact.columns)} colunas · "
      f"{fact.rdd.getNumPartitions()} partições")
print(f"dim_product: {product.count():>7} linhas · {len(product.columns)} colunas · "
      f"{product.rdd.getNumPartitions()} partições")
fact.printSchema()

# 3. API de DataFrames: receita por mês.
# Estas linhas só descrevem o cálculo (transformações). Nada corre até haver uma ação.
receita_mes = (fact
               .withColumn("year_month", F.floor(F.col("date_key") / 100).cast("int"))
               .groupBy("year_month")
               .agg(F.round(F.sum("price"), 2).alias("receita"), F.count("*").alias("itens"))
               .orderBy("year_month"))

titulo("3. Receita por mês: o cálculo descrito, ainda sem correr")
print(receita_mes)                      # só o esquema do resultado: ainda não há dados
receita_mes.explain()                   # o plano lê-se de baixo para cima

# 4. Ação: é no collect() que o Spark lê os ficheiros e calcula.
spark.sparkContext.setJobGroup("receita_mes", "receita por mês")   # etiqueta para contar os jobs
inicio = time.perf_counter()
linhas_mes = receita_mes.collect()
executar = (time.perf_counter() - inicio) * 1000
jobs = spark.sparkContext.statusTracker().getJobIdsForGroup("receita_mes")

titulo("4. Receita por mês: resultado")
print(f"collect() demorou {executar:.0f} ms e o Spark dividiu o trabalho em {len(jobs)} jobs")
print(f"{len(linhas_mes)} meses · primeiros e últimos:")
for linha in linhas_mes[:3] + linhas_mes[-3:]:
    print(f"  {linha['year_month']}  {linha['receita']:>12.2f}  {linha['itens']:>6} itens")

# 5. Spark SQL: as tabelas ficam visíveis ao SQL como views temporárias.
fact.createOrReplaceTempView("fact")
product.createOrReplaceTempView("dim_product")
top = spark.sql(TOP_CATEGORIAS)

titulo("5. Top 5 categorias (Spark SQL com join)")
top.show(truncate=False)

# 6. Conferência: o DuckDB lê os mesmos ficheiros e tem de dar o mesmo.
con = duckdb.connect()
con.execute(f"CREATE VIEW fact AS SELECT * FROM read_parquet('{FACT}')")
con.execute(f"CREATE VIEW dim_product AS SELECT * FROM read_parquet('{PRODUCT}')")
duck_mes = con.sql("SELECT date_key // 100 AS year_month, round(sum(price), 2), count(*) "
                   "FROM fact GROUP BY 1 ORDER BY 1").fetchall()
duck_top = con.sql(TOP_CATEGORIAS).fetchall()

spark_mes = [(l["year_month"], l["receita"], l["itens"]) for l in linhas_mes]
spark_top = [(l["category_en"], l["receita"]) for l in top.collect()]

titulo("6. Conferência com o DuckDB")
print("receita por mês igual nos dois motores:  ", spark_mes == duck_mes)
print("top 5 categorias igual nos dois motores: ", spark_top == duck_top)
print(f"receita total: Spark {sum(r for _, r, _ in spark_mes):.2f} · "
      f"DuckDB {sum(r for _, r, _ in duck_mes):.2f}")

spark.stop()
