-- =====================================================================
-- PA3 · Tarefa 3 — Apagar um cliente das tabelas (marts e camada raw)
-- Executar através do script, que mostra as contagens antes e depois:
--   python src/erase_customer.py <identificador>
-- O script define duas variáveis antes de correr este ficheiro:
--   erase_id = o identificador recebido (customer_unique_id ou customer_id)
--   hash_key = a chave do hash (NORTHMART_HASH_KEY), para encontrar o pseudónimo
-- Os ficheiros de data/raw/ e data/curated/ são tratados pelo script.
-- =====================================================================

-- 1. Quem é a pessoa: o identificador pode ser o da pessoa ou o de uma encomenda dela
CREATE OR REPLACE TEMP TABLE erase_people AS
SELECT DISTINCT customer_unique_id
FROM raw_customers
WHERE customer_unique_id = getvariable('erase_id')
   OR customer_id        = getvariable('erase_id');

-- 2. Todos os customer_id dessa pessoa (a origem cria um por encomenda)
CREATE OR REPLACE TEMP TABLE erase_customers AS
SELECT customer_id
FROM raw_customers
WHERE customer_unique_id IN (SELECT customer_unique_id FROM erase_people);

-- 3. Todas as encomendas dessa pessoa, nas duas fontes (CSV da Olist e API)
CREATE OR REPLACE TEMP TABLE erase_orders AS
SELECT order_id FROM raw_orders     WHERE customer_id IN (SELECT customer_id FROM erase_customers)
UNION
SELECT order_id FROM raw_api_orders WHERE customer_id IN (SELECT customer_id FROM erase_customers);

-- O script conta as linhas do cliente antes de passar da marca seguinte.
-- @apagar

-- 4. Marts: primeiro as vendas, depois a linha da pessoa na dimensão
DELETE FROM fact_sales
WHERE order_id IN (SELECT order_id FROM erase_orders);

DELETE FROM dim_customer
WHERE customer_hash IN (SELECT sha256(getvariable('hash_key') || '|' || customer_unique_id)
                        FROM erase_people);

-- 5. Camada raw: das tabelas que dependem da encomenda até à do cliente
DELETE FROM raw_api_orders  WHERE customer_id IN (SELECT customer_id FROM erase_customers);
DELETE FROM raw_order_items WHERE order_id    IN (SELECT order_id    FROM erase_orders);
DELETE FROM raw_payments    WHERE order_id    IN (SELECT order_id    FROM erase_orders);
DELETE FROM raw_reviews     WHERE order_id    IN (SELECT order_id    FROM erase_orders);
DELETE FROM raw_orders      WHERE order_id    IN (SELECT order_id    FROM erase_orders);
DELETE FROM raw_customers   WHERE customer_id IN (SELECT customer_id FROM erase_customers);
