"""Executa o pipeline do zero: staging -> base reconstruída -> base consolidada -> relatório de qualidade -> exportação.

Idempotente: o banco local é recriado a cada execução e todas as tabelas usam CREATE OR REPLACE,
então rodar duas vezes produz exatamente o mesmo resultado.
"""

import sys

import duckdb

from pipeline import config, qualidade, relatorio_qualidade

ETAPAS_STAGING = ["terminais", "execucoes", "previsao", "realizado",
                  "fila_porto", "indicadores_porto", "chuva"]
ETAPAS_CORE = ["base_reconstruida", "base_consolidada"]


def checar_fontes() -> None:
    faltando = [f for f in config.FONTES if not (config.DATA_DIR / f).exists()]
    if not list(config.DATA_DIR.glob("indicadores_porto/ano=*/mes=*/indicadores_porto.csv")):
        faltando.append("indicadores_porto/ano=*/mes=*/indicadores_porto.csv")
    if faltando:
        sys.exit(
            f"Fontes não encontradas em {config.DATA_DIR}:\n  - " + "\n  - ".join(faltando)
            + "\nCopie a pasta `dados/` do case para a raiz do projeto ou defina DATA_DIR."
        )


def executar_sql(con: duckdb.DuckDBPyConnection, camada: str, nome: str) -> None:
    sql = (config.SQL_DIR / camada / f"{nome}.sql").read_text(encoding="utf-8")
    con.execute(sql.format(data_dir=config.DATA_DIR.as_posix()))
    n = con.execute(f"SELECT count(*) FROM {camada}.{nome}").fetchone()[0]
    print(f"  {camada}.{nome}: {n:,} linhas".replace(",", "."))


def main() -> None:
    checar_fontes()
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    config.DB_PATH.unlink(missing_ok=True)

    con = duckdb.connect(str(config.DB_PATH))
    con.execute("SET TimeZone = 'UTC'")  # resultado não depende do fuso da máquina
    for schema in ("staging", "core"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    print("1/5 Staging (leitura e padronização das 6 fontes)")
    for nome in ETAPAS_STAGING:
        executar_sql(con, "staging", nome)
    qualidade.rodar(con, "staging")

    print("2/5 Base reconstruída e 3/5 base consolidada")
    for nome in ETAPAS_CORE:
        executar_sql(con, "core", nome)
    qualidade.rodar(con, "core")

    print("4/5 Relatório de qualidade")
    relatorio_qualidade.gerar(con, config.DATA_DIR, config.OUTPUT_DIR / "qualidade")
    print(f"  {config.OUTPUT_DIR / 'qualidade' / 'relatorio_qualidade.md'}")

    print("5/5 Exportação")
    for nome in ETAPAS_CORE:
        destino = config.OUTPUT_DIR / f"{nome}.csv"
        con.execute(
            f"COPY (SELECT * REPLACE (strftime(ingestion_ts, '%Y-%m-%d %H:%M:%S') AS ingestion_ts) "
            f"FROM core.{nome}) TO '{destino.as_posix()}' (HEADER, DELIMITER ',')"
        )
        con.execute(f"COPY core.{nome} TO '{destino.with_suffix('.parquet').as_posix()}' (FORMAT parquet)")
        print(f"  {destino} (+ .parquet)")
    con.close()
    print(f"Banco local: {config.DB_PATH}")


if __name__ == "__main__":
    main()
