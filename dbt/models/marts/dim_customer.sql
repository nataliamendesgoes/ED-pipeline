-- Dimensão de cliente protegida: uma linha por pessoa, identificada só pelo pseudónimo.
-- Substitui a dim_customer da PA1, que guardava o customer_unique_id em claro.
{{ config(materialized='table') }}

SELECT
    row_number() OVER (ORDER BY customer_hash) AS customer_key,
    customer_hash
FROM (SELECT DISTINCT customer_hash FROM {{ ref('stg_customers') }})
