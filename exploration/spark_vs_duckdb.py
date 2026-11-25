"""PA3 · Tarefa 5 — Experiência: a mesma agregação é mais rápida em Spark ou em DuckDB?

Executar a partir da raiz do repositório (precisa de cerca de 500 MB livres em disco):
    python exploration/spark_vs_duckdb.py

Pergunta: com os dados da NorthMart, a mesma agregação é mais rápida em Spark ou em
DuckDB, e porquê?

Método (o do benchmark do PA1):
- os dois motores leem os mesmos ficheiros Parquet de data/curated/;
- as queries são as de sql/benchmark_queries.sql, com o mesmo texto nos dois motores;
- por cada medição: a 1.ª execução é guardada à parte e seguem-se RUNS execuções
  cronometradas com time.perf_counter; reporta-se a mediana, o mínimo e o máximo;
- confirma-se que os dois motores devolvem o mesmo resultado.

Parte A: as 3 queries do PA1 no tamanho real da fact.
Parte B: a Q1 com 1, 10 e 100 cópias da fact, para ver o efeito do tamanho.
Parte C: a Q1 no tamanho real com o Spark afinado para dados pequenos.

Resultados: evidence/spark_vs_duckdb.md e evidence/spark_vs_duckdb.csv
"""
import csv
import shutil
import statistics
import time
from pathlib import Path

import duckdb
import pyspark
from pyspark.sql import SparkSession

RUNS = 30                              # mais do que as 5 do PA1: os tempos do Spark oscilam mais
ESCALAS = [1, 10, 100]
FACT = Path("data/curated/fact_sales.parquet")
PRODUCT = Path("data/curated/dim_product.parquet")
TMP = Path("exploration/tmp")          # cópias temporárias da fact, apagadas no fim
EVIDENCE = Path("evidence")

QUERY_NAMES = ["Q1 receita por mês", "Q2 um mês (2018-05)", "Q3 top 5 categorias"]


def load_queries():
    sql = Path("sql/benchmark_queries.sql").read_text(encoding="utf-8")
    linhas = [l for l in sql.splitlines() if not l.strip().startswith("--")]
    return [q.strip() for q in "\n".join(linhas).split(";") if q.strip()]


def medir(correr):
    """Corre a query 1 + RUNS vezes. Devolve o resultado e os tempos em milissegundos."""
    inicio = time.perf_counter()
    resultado = correr()
    primeira = (time.perf_counter() - inicio) * 1000
    tempos = []
    for _ in range(RUNS):
        inicio = time.perf_counter()
        correr()
        tempos.append((time.perf_counter() - inicio) * 1000)
    return resultado, {"primeira_ms": round(primeira, 1),
                       "mediana_ms": round(statistics.median(tempos), 1),
                       "min_ms": round(min(tempos), 1),
                       "max_ms": round(max(tempos), 1)}


def iguais(a, b):
    """Mesmo resultado nos dois motores (os valores em euros podem diferir 1 cêntimo no arredondamento)."""
    if len(a) != len(b):
        return False
    for linha_a, linha_b in zip(a, b):
        for x, y in zip(linha_a, linha_b):
            if isinstance(x, float):
                if abs(x - y) > 0.011:
                    return False
            elif x != y:
                return False
    return True


# ---------- DuckDB ----------
def iniciar_duckdb():
    con = duckdb.connect()             # em memória: só lê os ficheiros Parquet
    con.execute(f"CREATE VIEW dim_product AS SELECT * FROM read_parquet('{PRODUCT}')")
    return con


def duckdb_fact(con, ficheiros):
    lista = ", ".join(f"'{f}'" for f in ficheiros)
    con.execute("CREATE OR REPLACE VIEW fact AS "
                f"SELECT *, date_key // 100 AS year_month FROM read_parquet([{lista}])")


def correr_duckdb(con, query):
    return lambda: con.sql(query).fetchall()


# ---------- Spark ----------
def iniciar_spark(master):
    spark = (SparkSession.builder
             .master(master)
             .appName("northmart-experiencia")
             .config("spark.ui.showConsoleProgress", "false")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    spark.read.parquet(str(PRODUCT)).createOrReplaceTempView("dim_product")
    return spark


def spark_fact(spark, ficheiros):
    # no Spark SQL a divisão inteira escreve-se "div" (no DuckDB é "//")
    (spark.read.parquet(*[str(f) for f in ficheiros])
          .selectExpr("*", "date_key div 100 AS year_month")
          .createOrReplaceTempView("fact"))


def correr_spark(spark, query):
    return lambda: [tuple(linha) for linha in spark.sql(query).collect()]


# ---------- Experiência ----------
def criar_copias(quantas):
    """Cópias do ficheiro da fact: ler n cópias simula uma fact n vezes maior."""
    TMP.mkdir(parents=True, exist_ok=True)
    copias = [TMP / f"fact_{i:03d}.parquet" for i in range(quantas)]
    for copia in copias:
        shutil.copy(FACT, copia)
    return copias


def tabela(cabecalho, linhas):
    alinhamento = ["---" if i == 0 else "---:" for i in range(len(cabecalho))]
    partes = [cabecalho, alinhamento] + [[str(v) for v in linha] for linha in linhas]
    return "\n".join("| " + " | ".join(p) + " |" for p in partes)


def main():
    queries = load_queries()
    q1 = queries[0]
    registos = []                      # tudo o que foi medido, para o CSV

    def registar(parte, cenario, motor, tempos):
        registos.append({"parte": parte, "cenario": cenario, "motor": motor, **tempos})

    # Arranque de cada motor
    inicio = time.perf_counter()
    con = iniciar_duckdb()
    arranque_duckdb = (time.perf_counter() - inicio) * 1000
    inicio = time.perf_counter()
    spark = iniciar_spark("local[*]")
    arranque_spark = time.perf_counter() - inicio
    nucleos = spark.sparkContext.defaultParallelism

    # Parte A: as 3 queries no tamanho real
    duckdb_fact(con, [FACT])
    spark_fact(spark, [FACT])
    linhas_reais = f"{con.sql('SELECT count(*) FROM fact').fetchone()[0]:,}".replace(",", " ")
    linhas_a = []
    for nome, query in zip(QUERY_NAMES, queries):
        res_d, t_d = medir(correr_duckdb(con, query))
        res_s, t_s = medir(correr_spark(spark, query))
        assert iguais(res_d, res_s), f"{nome}: os motores dão resultados diferentes"
        registar("A", nome, "DuckDB", t_d)
        registar("A", nome, "Spark", t_s)
        linhas_a.append([nome, t_d["mediana_ms"], t_s["mediana_ms"],
                         f"{t_s['mediana_ms'] / t_d['mediana_ms']:.0f}x",
                         t_d["primeira_ms"], t_s["primeira_ms"]])

    # Parte B: a Q1 com a fact 1, 10 e 100 vezes maior
    copias = criar_copias(max(ESCALAS))
    tamanho_mb = FACT.stat().st_size / 1024 / 1024
    linhas_b = []
    for n in ESCALAS:
        duckdb_fact(con, copias[:n])
        spark_fact(spark, copias[:n])
        n_linhas = con.sql("SELECT count(*) FROM fact").fetchone()[0]
        res_d, t_d = medir(correr_duckdb(con, q1))
        res_s, t_s = medir(correr_spark(spark, q1))
        assert iguais(res_d, res_s), f"x{n}: os motores dão resultados diferentes"
        registar("B", f"Q1 x{n}", "DuckDB", t_d)
        registar("B", f"Q1 x{n}", "Spark", t_s)
        linhas_b.append([f"x{n}", f"{n_linhas:,}".replace(",", " "), f"{tamanho_mb * n:.0f}",
                         t_d["mediana_ms"], t_s["mediana_ms"],
                         f"{t_s['mediana_ms'] / t_d['mediana_ms']:.0f}x"])

    # Parte C: a Q1 no tamanho real, com menos núcleos e menos partições de shuffle
    duckdb_fact(con, [FACT])
    _, t_d = medir(correr_duckdb(con, q1))
    registar("C", "Q1", "DuckDB", t_d)
    linhas_c = []
    for master in ("local[*]", "local[1]"):
        spark.stop()
        spark = iniciar_spark(master)
        spark_fact(spark, [FACT])
        for particoes in (200, 1):
            spark.conf.set("spark.sql.shuffle.partitions", particoes)
            _, t_s = medir(correr_spark(spark, q1))
            nome = f"{master} · {particoes} " + ("partição" if particoes == 1 else "partições") + " de shuffle"
            registar("C", "Q1", f"Spark {nome}", t_s)
            linhas_c.append([nome + (" (por omissão)" if (master, particoes) == ("local[*]", 200) else ""),
                             t_s["mediana_ms"], f"{t_s['mediana_ms'] / t_d['mediana_ms']:.0f}x"])
    spark.stop()
    shutil.rmtree(TMP)

    # Evidência
    EVIDENCE.mkdir(exist_ok=True)
    with open(EVIDENCE / "spark_vs_duckdb.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=registos[0].keys())
        writer.writeheader()
        writer.writerows(registos)

    texto = "\n\n".join([
        "# PA3 · Tarefa 5 — Spark vs DuckDB",
        f"Comando: `python exploration/spark_vs_duckdb.py`. Spark {pyspark.__version__} em modo local "
        f"com {nucleos} núcleos; DuckDB {duckdb.__version__}. Tempos em milissegundos: mediana de "
        f"{RUNS} execuções depois da 1.ª. Os dois motores leem os mesmos ficheiros Parquet e "
        "devolvem o mesmo resultado em todas as medições.",
        f"Arranque do motor: DuckDB {arranque_duckdb:.0f} ms · Spark {arranque_spark:.1f} s.",
        f"## Parte A — as 3 queries do PA1 no tamanho real ({linhas_reais} linhas)",
        tabela(["Query", "DuckDB", "Spark", "Spark / DuckDB", "DuckDB 1.ª execução", "Spark 1.ª execução"],
               linhas_a),
        "## Parte B — a Q1 com a fact 1, 10 e 100 vezes maior",
        tabela(["Tamanho", "Linhas", "Parquet (MB)", "DuckDB", "Spark", "Spark / DuckDB"], linhas_b),
        f"## Parte C — a Q1 no tamanho real com o Spark afinado (DuckDB: {t_d['mediana_ms']} ms)",
        tabela(["Configuração do Spark", "Mediana", "Spark / DuckDB"], linhas_c),
    ]) + "\n"
    (EVIDENCE / "spark_vs_duckdb.md").write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()
