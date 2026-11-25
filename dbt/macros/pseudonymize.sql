{#
  Pseudónimo de um identificador: SHA-256 da chave secreta seguida do valor.
  A chave vem da variável de ambiente NORTHMART_HASH_KEY (ficheiro .env, fora do git).
  Sem a chave não se consegue recalcular o hash a partir de um identificador conhecido.
  Se a variável não existir, o dbt pára com erro: nunca corre sem chave.
#}
{% macro pseudonymize(column) -%}
    sha256('{{ env_var("NORTHMART_HASH_KEY") }}' || '|' || CAST({{ column }} AS VARCHAR))
{%- endmacro %}
