-- O que sai de raw_customers para o resto do projeto: nunca o identificador em claro.
-- Ephemeral: não cria nada na base de dados; o dbt insere este SELECT em quem o usa.
-- Assim a chave do hash não fica guardada em nenhuma view.
{{ config(materialized='ephemeral') }}

SELECT
    customer_id,                                              -- só para ligar à encomenda; não chega aos marts
    {{ pseudonymize('customer_unique_id') }} AS customer_hash, -- a pessoa, pseudonimizada
    customer_state                           AS state         -- localização generalizada: só o estado
FROM {{ source('raw', 'raw_customers') }}
