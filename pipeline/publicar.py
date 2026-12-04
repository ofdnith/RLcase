"""Publica as tabelas de consumo do DuckDB num Postgres (Opção B: Docker Compose / AWS).

    DATABASE_URL=postgresql://usuario:senha@host:5432/rlcase python -m pipeline.publicar

Por que existe: o DuckDB é ótimo para processar (um arquivo, sem servidor), mas só aceita um
processo escrevendo por vez. Para servir a API enquanto o pipeline roda, copiamos o resultado para
um Postgres. A cópia acontece numa única transação: quem lê vê a versão anterior inteira até o
COMMIT e depois a nova inteira, nunca uma carga pela metade. Rodar duas vezes dá o mesmo resultado.

As camadas raw e staging ficam só no DuckDB: são de processamento, não de consumo.
Views do DuckDB (ex.: metrics.validos) viram tabelas no Postgres.
"""

import os
import re
import sys

import duckdb

from pipeline.config import DB_PATH

SCHEMAS_PUBLICADOS = ("core", "metrics", "alerts", "quality", "analysis")

# Índices para os filtros que a API usa.
INDICES = {
    "core.base_consolidada": "(terminal, date, horizonte)",
    "core.base_reconstruida": "(terminal, date, horizonte)",
    "alerts.wape_diario": "(terminal, date)",
    "metrics.pares": "(terminal, date)",
}


def tipo_postgres(tipo_duckdb: str) -> str:
    t = tipo_duckdb.upper()
    if t.startswith("DECIMAL"):
        return t.replace("DECIMAL", "NUMERIC")
    return {
        "VARCHAR": "TEXT",
        "DATE": "DATE",
        "TIMESTAMP": "TIMESTAMP",
        "TIMESTAMP WITH TIME ZONE": "TIMESTAMPTZ",
        "DOUBLE": "DOUBLE PRECISION",
        "FLOAT": "REAL",
        "BIGINT": "BIGINT",
        "INTEGER": "INTEGER",
        "SMALLINT": "SMALLINT",
        "TINYINT": "SMALLINT",
        "HUGEINT": "BIGINT",  # contagens; nunca passam de bigint aqui
        "UBIGINT": "BIGINT",
        "UINTEGER": "BIGINT",
        "BOOLEAN": "BOOLEAN",
    }[t]


def _q(nome: str) -> str:
    """Aspas em identificadores: há colunas com espaço e hífen (ex.: "chuva observada_mm_d-1")."""
    return '"' + nome.replace('"', '""') + '"'


def publicar(url: str, db_path=DB_PATH) -> dict[str, int]:
    import psycopg

    contagens: dict[str, int] = {}
    with duckdb.connect(str(db_path), read_only=True) as origem, psycopg.connect(url) as destino:
        tabelas = origem.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_schema IN (SELECT unnest($s)) ORDER BY 1, 2",
            {"s": list(SCHEMAS_PUBLICADOS)},
        ).fetchall()
        with destino.transaction(), destino.cursor() as cur:
            for schema in SCHEMAS_PUBLICADOS:
                cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
            for schema, tabela in tabelas:
                nome = f"{schema}.{tabela}"
                colunas = origem.execute(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema = $1 AND table_name = $2 ORDER BY ordinal_position",
                    [schema, tabela],
                ).fetchall()
                ddl = ", ".join(f"{_q(c)} {tipo_postgres(t)}" for c, t in colunas)
                cur.execute(f"DROP TABLE IF EXISTS {nome}")
                cur.execute(f"CREATE TABLE {nome} ({ddl})")
                lista = ", ".join(_q(c) for c, _ in colunas)
                linhas = origem.execute(f"SELECT * FROM {nome}").fetchall()
                with cur.copy(f"COPY {nome} ({lista}) FROM STDIN") as copia:
                    for linha in linhas:
                        copia.write_row(linha)
                if nome in INDICES:
                    indice = re.sub(r"\W", "_", nome) + "_idx"
                    cur.execute(f"CREATE INDEX {indice} ON {nome} {INDICES[nome]}")
                contagens[nome] = len(linhas)
    return contagens


def main() -> int:
    url = os.getenv("DATABASE_URL")
    if not url:
        print("Defina DATABASE_URL (ex.: postgresql://rlcase:rlcase@localhost:5432/rlcase)", file=sys.stderr)
        return 2
    if not DB_PATH.exists():
        print(f"Banco DuckDB não encontrado em {DB_PATH}. Rode antes: python -m pipeline", file=sys.stderr)
        return 1
    contagens = publicar(url)
    for nome, n in contagens.items():
        print(f"  {nome:40s} {n:>7,} linhas".replace(",", "."))
    print(f"Publicadas {len(contagens)} tabelas no Postgres.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
