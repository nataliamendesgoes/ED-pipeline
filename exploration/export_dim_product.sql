-- =====================================================================
-- PA3 · Parte B — Exporta a dimensão de produto para Parquet
-- O Spark não lê o ficheiro .duckdb, por isso a dimensão sai para um
-- ficheiro que os dois motores conseguem ler. Não tem dados pessoais.
-- Executar: python src/run_sql.py exploration/export_dim_product.sql northmart_pa2.duckdb
-- =====================================================================

COPY (SELECT * FROM dim_product ORDER BY product_key)
TO 'data/curated/dim_product.parquet' (FORMAT parquet);
