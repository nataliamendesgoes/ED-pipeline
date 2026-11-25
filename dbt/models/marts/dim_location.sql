-- Localização generalizada: uma linha por estado (27), com a região.
-- Substitui a dim_location da PA1, que tinha CEP e cidade (15 034 linhas).
{{ config(materialized='table') }}

SELECT
    row_number() OVER (ORDER BY state) AS location_key,
    state,
    CASE
        WHEN state IN ('AC', 'AP', 'AM', 'PA', 'RO', 'RR', 'TO')             THEN 'Norte'
        WHEN state IN ('AL', 'BA', 'CE', 'MA', 'PB', 'PE', 'PI', 'RN', 'SE') THEN 'Nordeste'
        WHEN state IN ('DF', 'GO', 'MT', 'MS')                               THEN 'Centro-Oeste'
        WHEN state IN ('ES', 'MG', 'RJ', 'SP')                               THEN 'Sudeste'
        WHEN state IN ('PR', 'RS', 'SC')                                     THEN 'Sul'
    END AS region
FROM (SELECT DISTINCT state FROM {{ ref('stg_customers') }})
