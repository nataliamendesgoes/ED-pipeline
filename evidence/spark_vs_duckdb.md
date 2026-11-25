# PA3 · Tarefa 5 — Spark vs DuckDB

Comando: `python exploration/spark_vs_duckdb.py`. Spark 4.3.0 em modo local com 8 núcleos; DuckDB 1.5.6. Tempos em milissegundos: mediana de 30 execuções depois da 1.ª. Os dois motores leem os mesmos ficheiros Parquet e devolvem o mesmo resultado em todas as medições.

Arranque do motor: DuckDB 6 ms · Spark 4.5 s.

## Parte A — as 3 queries do PA1 no tamanho real (112 650 linhas)

| Query | DuckDB | Spark | Spark / DuckDB | DuckDB 1.ª execução | Spark 1.ª execução |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q1 receita por mês | 2.1 | 86.1 | 41x | 3.4 | 1063.5 |
| Q2 um mês (2018-05) | 0.9 | 36.7 | 41x | 2.8 | 102.2 |
| Q3 top 5 categorias | 5.8 | 125.8 | 22x | 10.7 | 275.2 |

## Parte B — a Q1 com a fact 1, 10 e 100 vezes maior

| Tamanho | Linhas | Parquet (MB) | DuckDB | Spark | Spark / DuckDB |
| --- | ---: | ---: | ---: | ---: | ---: |
| x1 | 112 650 | 5 | 2.0 | 73.1 | 37x |
| x10 | 1 126 500 | 48 | 4.6 | 98.8 | 21x |
| x100 | 11 265 000 | 483 | 27.2 | 156.0 | 6x |

## Parte C — a Q1 no tamanho real com o Spark afinado (DuckDB: 1.9 ms)

| Configuração do Spark | Mediana | Spark / DuckDB |
| --- | ---: | ---: |
| local[*] · 200 partições de shuffle (por omissão) | 55.4 | 29x |
| local[*] · 1 partição de shuffle | 38.4 | 20x |
| local[1] · 200 partições de shuffle | 54.7 | 29x |
| local[1] · 1 partição de shuffle | 36.2 | 19x |
