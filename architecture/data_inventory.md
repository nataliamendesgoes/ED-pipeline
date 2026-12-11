# NorthMart — Inventário de dados pessoais (PA3)

Todos os campos das encomendas em bruto, dos clientes e dos perfis de vendedores,
classificados em três categorias:

| Categoria | Significado |
|---|---|
| **Identificador** | identifica uma pessoa sozinho, diretamente (email, telefone) ou por ser uma chave única dela num sistema (`customer_id`) |
| **Quase-identificador** | não identifica sozinho, mas combinado com outros campos pode isolar uma pessoa (CEP, data e hora de uma compra) |
| **Não pessoal** | não diz nada sobre quem é a pessoa (preço, estado da encomenda) |

A coluna **Marts** diz se o campo chega à camada analítica (`fact_sales` e dimensões) e
de que forma. A finalidade e a retenção são indicadas para o que guardamos.

## Regras de retenção por camada

| Camada | O que é | Retenção | Porquê |
|---|---|---|---|
| `data/raw/<dia>/` | respostas da API tal como chegaram | 90 dias | só servem para reprocessar um lote recente |
| tabelas `raw_*` | cópia fiel das fontes, com identificadores em claro; acesso restrito | 13 meses | reprocessamento e comparação com o mesmo mês do ano anterior |
| marts | `fact_sales` e dimensões, sem identificadores diretos | 5 anos | análise de tendências de vendas |
| `customer_hash` | pseudónimo do cliente na `dim_customer` | 24 meses depois da última compra | só serve para saber se o cliente voltou a comprar |

## 1. Encomendas em bruto — API (`raw_api_orders`, `data/raw/`)

| Campo | Classificação | Marts | Finalidade | Retenção |
|---|---|---|---|---|
| `extraction_date` | não pessoal | não (só filtra o lote) | saber de que lote veio a linha | camada raw |
| `order_id` | quase-identificador | sim, tal como está | grão da fact e carga sem duplicados; liga a uma pessoa só através do sistema de origem | 5 anos |
| `order_item_id` | não pessoal | sim | grão da fact | 5 anos |
| `customer_id` | **identificador** | **não**; serve só para chegar ao `customer_hash` | ligar a encomenda ao cliente | camada raw |
| `product_id` | não pessoal | trocado por `product_key` | análise por produto | 5 anos |
| `seller_id` | identificador (do vendedor) | trocado por `seller_key` | análise por vendedor | 5 anos |
| `order_status` | não pessoal | sim | filtrar por estado | 5 anos |
| `order_purchase_timestamp` | quase-identificador | **generalizado para o dia** (`date_key`) | análise por data | 5 anos |
| `price` | não pessoal | sim | receita | 5 anos |
| `freight_value` | não pessoal | sim | custo de envio | 5 anos |

## 2. Encomendas em bruto — Olist (`raw_orders`)

| Campo | Classificação | Marts | Finalidade | Retenção |
|---|---|---|---|---|
| `order_id` | quase-identificador | sim (PA1) | grão da fact | 5 anos |
| `customer_id` | **identificador** | **não** | ligar a encomenda ao cliente | camada raw |
| `order_status` | não pessoal | sim | filtrar por estado | 5 anos |
| `order_purchase_timestamp` | quase-identificador | generalizado para o dia | análise por data | 5 anos |
| `order_approved_at` | quase-identificador | não | — | camada raw |
| `order_delivered_carrier_date` | quase-identificador | não | — | camada raw |
| `order_delivered_customer_date` | quase-identificador | não | — | camada raw |
| `order_estimated_delivery_date` | quase-identificador | não | — | camada raw |

## 3. Itens de encomenda em bruto — Olist (`raw_order_items`)

| Campo | Classificação | Marts | Finalidade | Retenção |
|---|---|---|---|---|
| `order_id` | quase-identificador | sim (PA1) | grão da fact; liga ao cliente só através de `raw_orders` | 5 anos |
| `order_item_id` | não pessoal | sim | grão da fact | 5 anos |
| `product_id` | não pessoal | trocado por `product_key` | análise por produto | 5 anos |
| `seller_id` | identificador (do vendedor) | trocado por `seller_key` | análise por vendedor | 5 anos |
| `shipping_limit_date` | quase-identificador | não | — | camada raw |
| `price` | não pessoal | sim | receita | 5 anos |
| `freight_value` | não pessoal | sim | custo de envio | 5 anos |

## 4. Clientes (`raw_customers`)

| Campo | Classificação | Marts | Finalidade | Retenção |
|---|---|---|---|---|
| `customer_id` | **identificador** (um por encomenda) | **não** | ligar encomenda e cliente | camada raw |
| `customer_unique_id` | **identificador** (a pessoa) | **só como `customer_hash`** (hash com chave) | contar clientes e clientes que voltam, sem saber quem são | 24 meses depois da última compra |
| `customer_zip_code_prefix` | quase-identificador | **não** | — | camada raw |
| `customer_city` | quase-identificador | **não** | — | camada raw |
| `customer_state` | quase-identificador (grosso) | sim, como `state`, mais a `region` | análise de vendas por estado e região | 5 anos |

Porquê só o estado: ao nível do CEP há 15 034 grupos e 3 136 têm uma única pessoa; ao
nível da cidade, 1 295 dos 4 310 grupos têm uma única pessoa; ao nível do estado são 27
grupos e o mais pequeno (RR) tem 45 pessoas.

## 5. Perfis de vendedores (`raw_seller_profiles`, JSON)

Os vendedores são empresas, mas muitos são pessoas em nome individual, por isso os
contactos são tratados como dados pessoais.

| Campo | Classificação | Marts | Finalidade | Retenção |
|---|---|---|---|---|
| `seller_id` | identificador (do vendedor) | trocado por `seller_key`; fica na `dim_seller` como chave natural | reconciliar com a origem | 5 anos |
| `updated_at` | não pessoal | não (só escolhe a versão mais recente) | deduplicar perfis | camada raw |
| `profile.tier` | não pessoal | sim | análise por nível do vendedor | 5 anos |
| `profile.joined_on` | quase-identificador | sim | antiguidade do vendedor | 5 anos |
| `contact.email` | **identificador** | **não** (excluído desde o PA1) | — | camada raw |
| `contact.phone` | **identificador** | **não** (excluído desde o PA1) | — | camada raw |
| `shipping.carriers` | não pessoal | não | — | camada raw |
| `shipping.handling_days` | não pessoal | sim | prazo de preparação | 5 anos |

## 6. Texto livre (`raw_reviews`)

| Campo | Classificação | Marts | Nota |
|---|---|---|---|
| `review_comment_title` | texto livre: pode conter qualquer dado pessoal | **nunca** | 11 568 reviews têm título |
| `review_comment_message` | texto livre: pode conter qualquer dado pessoal | **nunca** | 40 977 reviews têm mensagem |

Um campo de texto livre não se consegue classificar à partida: o cliente pode escrever
o nome, o telefone ou a morada. Por isso não entra nos marts de forma nenhuma, e um
teste dbt (`marts_sem_dados_pessoais`) falha se alguma destas colunas lá aparecer.

## Resumo: o que os marts guardam do cliente

| Antes do PA3 | Depois do PA3 |
|---|---|
| `dim_customer.customer_unique_id` em claro | `dim_customer.customer_hash` (hash com chave) |
| `dim_location` com CEP, cidade e estado (15 034 linhas) | `dim_location` com estado e região (27 linhas) |
| data e hora da compra só no raw | igual: a fact guarda só o dia (`date_key`) |
| texto das reviews só no raw | igual, e agora garantido por um teste |
