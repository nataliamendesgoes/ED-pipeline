-- Falha se algum mart tiver uma coluna com identificador direto, localização fina
-- ou texto livre. Devolve as colunas proibidas encontradas: 0 linhas = PASS.
-- depends_on: {{ ref('dim_customer') }}
-- depends_on: {{ ref('dim_location') }}
-- depends_on: {{ ref('fact_sales') }}
SELECT table_name, column_name
FROM information_schema.columns
WHERE table_name IN ('fact_sales', 'dim_customer', 'dim_location')
  AND column_name IN ('customer_id', 'customer_unique_id',
                      'customer_zip_code_prefix', 'zip_code_prefix', 'customer_city', 'city',
                      'email', 'phone',
                      'review_comment_title', 'review_comment_message')
