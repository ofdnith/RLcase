"""Acesso ao banco, com dois backends e o mesmo SQL.

* DuckDB (padrão, Opção A): lê o arquivo gerado pelo pipeline, em modo somente leitura.
* Postgres (Opção B / AWS): usado quando a variável DATABASE_URL existe. As tabelas são as mesmas,
  copiadas do DuckDB pelo passo de publicação (`python -m pipeline.publicar`).

As consultas usam parâmetros nomeados no formato `:nome`, traduzidos para o formato de cada driver.
"""

import os
import re
from pathlib import Path
from typing import Any

from pipeline.config import DB_PATH

DATABASE_URL = os.getenv("DATABASE_URL")
DUCKDB_PATH = Path(os.getenv("RLCASE_DB", DB_PATH))

_PARAM = re.compile(r"(?<!:):([a-z_]+)")


class BancoIndisponivel(RuntimeError):
    """O banco ainda não existe ou não está acessível (pipeline não rodou, Postgres fora do ar)."""


def backend() -> str:
    return "postgres" if DATABASE_URL else "duckdb"


def consultar(sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    params = params or {}
    if DATABASE_URL:
        return _postgres(_PARAM.sub(r"%(\1)s", sql), params)
    return _duckdb(_PARAM.sub(r"$\1", sql), params)


def _duckdb(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    import duckdb

    if not DUCKDB_PATH.exists():
        raise BancoIndisponivel(f"Banco não encontrado em {DUCKDB_PATH}. Rode antes: python -m pipeline --do-zero")
    # Uma conexão por consulta: simples e segura para leitura; o arquivo é pequeno.
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as con:
        cur = con.execute(sql, params)
        nomes = [d[0] for d in cur.description]
        return [dict(zip(nomes, linha, strict=True)) for linha in cur.fetchall()]


def _postgres(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    import psycopg
    from psycopg.rows import dict_row

    try:
        with psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=5) as con:
            return list(con.execute(sql, params).fetchall())
    except psycopg.OperationalError as e:
        raise BancoIndisponivel(f"Postgres indisponível: {e}") from e
