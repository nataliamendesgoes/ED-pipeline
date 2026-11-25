"""PA3 · Tarefa 3 — Apaga um cliente de todas as camadas e mostra as contagens antes e depois.

Executar a partir da raiz do repositório, com nenhuma tarefa da DAG a correr:
    python src/erase_customer.py <identificador>             # apaga
    python src/erase_customer.py <identificador> --dry-run   # só mostra o que seria apagado

O identificador pode ser o customer_unique_id (a pessoa) ou um customer_id (uma encomenda dela).

Camadas tratadas:
- marts:        fact_sales e dim_customer            (sql/erase_customer.sql)
- tabelas raw:  raw_api_orders, raw_orders, raw_order_items, raw_payments, raw_reviews, raw_customers
- data/raw/:    os itens do cliente saem dos JSON que a API entregou
- data/curated/: as linhas do cliente saem do CSV e dos Parquet exportados

Precisa da chave NORTHMART_HASH_KEY (ficheiro .env), para encontrar o pseudónimo na dim_customer.
"""
import json
import os
import sys
from datetime import date
from pathlib import Path

import duckdb

DB = "northmart_pa2.duckdb"
RAW = Path("data/raw")
CURATED = Path("data/curated")
SQL = Path(__file__).resolve().parent.parent / "sql" / "erase_customer.sql"

# Quantas linhas do cliente há em cada tabela (usa as tabelas temporárias do ficheiro SQL)
CONTAGENS = {
    "marts · fact_sales": "SELECT count(*) FROM fact_sales WHERE order_id IN (SELECT order_id FROM erase_orders)",
    "marts · dim_customer": "SELECT count(*) FROM dim_customer WHERE customer_hash IN "
                            "(SELECT sha256(getvariable('hash_key') || '|' || customer_unique_id) FROM erase_people)",
    "raw · raw_api_orders": "SELECT count(*) FROM raw_api_orders WHERE customer_id IN (SELECT customer_id FROM erase_customers)",
    "raw · raw_order_items": "SELECT count(*) FROM raw_order_items WHERE order_id IN (SELECT order_id FROM erase_orders)",
    "raw · raw_payments": "SELECT count(*) FROM raw_payments WHERE order_id IN (SELECT order_id FROM erase_orders)",
    "raw · raw_reviews": "SELECT count(*) FROM raw_reviews WHERE order_id IN (SELECT order_id FROM erase_orders)",
    "raw · raw_orders": "SELECT count(*) FROM raw_orders WHERE order_id IN (SELECT order_id FROM erase_orders)",
    "raw · raw_customers": "SELECT count(*) FROM raw_customers WHERE customer_id IN (SELECT customer_id FROM erase_customers)",
}


def ler_chave():
    """A chave vem do ambiente ou do ficheiro .env; nunca está no código."""
    chave = os.environ.get("NORTHMART_HASH_KEY")
    if not chave and Path(".env").exists():
        for linha in Path(".env").read_text(encoding="utf-8").splitlines():
            if linha.startswith("NORTHMART_HASH_KEY="):
                chave = linha.split("=", 1)[1].strip()
    if not chave:
        sys.exit("Falta a chave NORTHMART_HASH_KEY (ver .env.example).")
    return chave


def correr_sql(con, texto):
    for comando in texto.split(";"):
        if comando.strip():
            con.execute(comando)


def ficheiros_json():
    return sorted(RAW.glob("*/page_*.json"))


def ficheiros_exportados():
    return [CURATED / "fact_sales.csv", CURATED / "fact_sales.parquet",
            *sorted((CURATED / "fact_sales_by_month").glob("*/*.parquet"))]


def ler_exportado(ficheiro):
    """Expressão DuckDB que lê um ficheiro exportado tal como está."""
    if ficheiro.suffix == ".csv":
        return f"read_csv('{ficheiro}', all_varchar = true)"
    return f"read_parquet('{ficheiro}', hive_partitioning = false)"


def contar(con, customer_ids):
    """Linhas do cliente em cada camada: tabelas, JSON da API e exportações."""
    resultado = {nome: con.execute(sql).fetchone()[0] for nome, sql in CONTAGENS.items()}

    itens_json = 0
    for ficheiro in ficheiros_json():
        itens = json.loads(ficheiro.read_text(encoding="utf-8"))["items"]
        itens_json += sum(1 for item in itens if item.get("customer_id") in customer_ids)
    resultado["ficheiros · data/raw/*.json"] = itens_json

    nomes = {".csv": "ficheiros · curated/fact_sales.csv", ".parquet": "ficheiros · curated/fact_sales.parquet"}
    for ficheiro in ficheiros_exportados():
        nome = nomes[ficheiro.suffix] if ficheiro.parent == CURATED else "ficheiros · curated/fact_sales_by_month/"
        linhas = con.execute(f"SELECT count(*) FROM {ler_exportado(ficheiro)} "
                             "WHERE order_id IN (SELECT order_id FROM erase_orders)").fetchone()[0]
        resultado[nome] = resultado.get(nome, 0) + linhas
    return resultado


def limpar_json(customer_ids):
    """Tira os itens do cliente dos JSON da API; os outros itens ficam como estavam."""
    for ficheiro in ficheiros_json():
        dados = json.loads(ficheiro.read_text(encoding="utf-8"))
        ficam = [item for item in dados["items"] if item.get("customer_id") not in customer_ids]
        if len(ficam) < len(dados["items"]):
            dados["items"] = ficam
            ficheiro.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def limpar_exportados(con):
    """Reescreve cada exportação sem as linhas das encomendas do cliente."""
    for ficheiro in ficheiros_exportados():
        tem = con.execute(f"SELECT count(*) FROM {ler_exportado(ficheiro)} "
                          "WHERE order_id IN (SELECT order_id FROM erase_orders)").fetchone()[0]
        if not tem:
            continue
        formato = "(FORMAT csv, HEADER true)" if ficheiro.suffix == ".csv" else "(FORMAT parquet)"
        temporario = ficheiro.with_name(ficheiro.name + ".tmp")
        con.execute(f"COPY (SELECT * FROM {ler_exportado(ficheiro)} "
                    f"WHERE order_id NOT IN (SELECT order_id FROM erase_orders)) TO '{temporario}' {formato}")
        os.replace(temporario, ficheiro)


def main():
    argumentos = [a for a in sys.argv[1:] if a != "--dry-run"]
    simular = "--dry-run" in sys.argv
    if len(argumentos) != 1:
        sys.exit(__doc__)
    identificador = argumentos[0]
    mascarado = identificador[:8] + "…"          # a evidência não guarda o identificador completo

    con = duckdb.connect(DB)
    con.execute("SET VARIABLE erase_id = ?", [identificador])
    con.execute("SET VARIABLE hash_key = ?", [ler_chave()])
    identificar, apagar = SQL.read_text(encoding="utf-8").split("-- @apagar")
    correr_sql(con, identificar)

    pessoas = con.execute("SELECT count(*) FROM erase_people").fetchone()[0]
    if pessoas == 0:
        sys.exit(f"Cliente {mascarado} não encontrado: nada foi alterado.")
    customer_ids = {linha[0] for linha in con.execute("SELECT customer_id FROM erase_customers").fetchall()}
    encomendas = con.execute("SELECT count(*) FROM erase_orders").fetchone()[0]

    antes = contar(con, customer_ids)
    if not simular:
        con.execute("BEGIN")             # as tabelas são apagadas todas ou nenhuma
        try:
            correr_sql(con, apagar)      # tabelas: marts e raw
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        con.execute("CHECKPOINT")        # grava as alterações no ficheiro da base
        limpar_json(customer_ids)        # data/raw/
        limpar_exportados(con)           # data/curated/
    depois = contar(con, customer_ids)
    con.close()

    linhas = [
        f"Apagamento do cliente {mascarado}" + ("  (SIMULAÇÃO: nada foi alterado)" if simular else ""),
        f"Data: {date.today().isoformat()} · customer_id da pessoa: {len(customer_ids)} · encomendas: {encomendas}",
        "",
        f"{'camada':42s} {'antes':>7s} {'depois':>7s}",
    ]
    linhas += [f"{nome:42s} {antes[nome]:7d} {depois[nome]:7d}" for nome in antes]
    linhas += ["", f"{'TOTAL':42s} {sum(antes.values()):7d} {sum(depois.values()):7d}"]
    texto = "\n".join(linhas)
    print(texto)

    if not simular:
        evidencia = Path("evidence") / f"erasure_{identificador[:8]}.txt"
        evidencia.parent.mkdir(exist_ok=True)
        evidencia.write_text(
            "# PA3 · Tarefa 3 — apagamento de um cliente em todas as camadas\n"
            "# Comando: python src/erase_customer.py <identificador>\n\n" + texto + "\n", encoding="utf-8")
        print(f"\nEvidência gravada em {evidencia}")


if __name__ == "__main__":
    main()
