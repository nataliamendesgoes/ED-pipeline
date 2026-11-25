-- =====================================================================
-- PA3 · Tarefa 2 — Verificações da proteção dos dados pessoais nos marts
-- Executar com nenhuma tarefa da DAG a correr (o DuckDB só aceita um escritor):
--   python src/run_sql.py sql/pa3_protection.sql northmart_pa2.duckdb
-- =====================================================================

-- 1. Colunas dos marts: não pode haver identificadores, CEP, cidade nem texto livre
SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position) AS colunas
FROM information_schema.columns
WHERE table_name IN ('fact_sales', 'dim_customer', 'dim_location')
GROUP BY table_name
ORDER BY table_name;

-- 2. A dimensão de cliente protegida: só a chave e o pseudónimo (aqui cortado a 16 caracteres)
SELECT customer_key, left(customer_hash, 16) || '…' AS customer_hash
FROM dim_customer
ORDER BY customer_key
LIMIT 5;

-- 2a. Uma linha por pessoa, e o pseudónimo tem sempre 64 caracteres (SHA-256)
SELECT count(*)                       AS linhas,
       count(DISTINCT customer_hash)  AS pseudonimos,
       min(length(customer_hash))     AS tamanho_min,
       max(length(customer_hash))     AS tamanho_max
FROM dim_customer;

-- 3. A localização generalizada: 27 estados em 5 regiões
SELECT region, count(*) AS estados, string_agg(state, ' ' ORDER BY state) AS lista
FROM dim_location
GROUP BY region
ORDER BY region;

-- 4. Porquê generalizar até ao estado: pessoas por grupo em cada nível de localização
SELECT 'CEP + cidade + estado' AS nivel, count(*) AS grupos, min(pessoas) AS grupo_mais_pequeno,
       count(*) FILTER (WHERE pessoas = 1) AS grupos_de_1_pessoa
FROM (SELECT count(DISTINCT customer_unique_id) AS pessoas FROM raw_customers
      GROUP BY customer_zip_code_prefix, customer_city, customer_state)
UNION ALL
SELECT 'cidade + estado', count(*), min(pessoas), count(*) FILTER (WHERE pessoas = 1)
FROM (SELECT count(DISTINCT customer_unique_id) AS pessoas FROM raw_customers
      GROUP BY customer_city, customer_state)
UNION ALL
SELECT 'estado', count(*), min(pessoas), count(*) FILTER (WHERE pessoas = 1)
FROM (SELECT count(DISTINCT customer_unique_id) AS pessoas FROM raw_customers
      GROUP BY customer_state);

-- 5. O risco que fica: clientes distintos por grupo, só nas vendas carregadas pelo pipeline
SELECT 'estado' AS nivel, count(*) AS grupos, min(clientes) AS grupo_mais_pequeno
FROM (SELECT l.state, count(DISTINCT f.customer_key) AS clientes
      FROM fact_sales f JOIN dim_location l ON f.location_key = l.location_key GROUP BY l.state)
UNION ALL
SELECT 'região', count(*), min(clientes)
FROM (SELECT l.region, count(DISTINCT f.customer_key) AS clientes
      FROM fact_sales f JOIN dim_location l ON f.location_key = l.location_key GROUP BY l.region);

-- 6. A análise continua a funcionar: receita por região
SELECT l.region, count(*) AS itens, round(sum(f.price), 2) AS receita
FROM fact_sales f
JOIN dim_location l ON f.location_key = l.location_key
GROUP BY l.region
ORDER BY receita DESC;

-- 6a. E clientes que voltaram a comprar, sem saber quem são
SELECT count(DISTINCT customer_key) AS clientes,
       (SELECT count(*) FROM (SELECT customer_key FROM fact_sales
                              GROUP BY customer_key HAVING count(DISTINCT order_id) > 1)) AS clientes_que_voltaram
FROM fact_sales;
