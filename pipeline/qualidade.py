"""Checagens de qualidade. `bloqueia=True` interrompe o pipeline; `False` só registra um aviso."""

from dataclasses import dataclass

import duckdb


@dataclass
class Checagem:
    nome: str
    sql: str  # deve retornar um único número: quantidade de violações (0 = ok)
    bloqueia: bool


CHECAGENS = [
    # Chave única em cada fonte depois do staging: se falhar, um JOIN multiplicaria linhas.
    *[
        Checagem(f"chave única em staging.{t}",
                 f"SELECT count(*) - count(DISTINCT (date, terminal, horizonte, run_id)) FROM staging.{t} "
                 "WHERE run_id IS NOT NULL AND terminal IS NOT NULL",  # pendentes não têm chave ainda
                 bloqueia=True)
        for t in ["previsao", "realizado", "fila_porto", "indicadores_porto", "chuva"]
    ],
    Checagem("realizado pendente: sem terminal no de-para",
             "SELECT count(*) FROM staging.realizado WHERE terminal IS NULL", bloqueia=False),
    # Valores conflitantes para a mesma chave dentro do MESMO arquivo: não há como saber qual vale.
    Checagem("conflito na mesma carga: previsão",
             "SELECT count(*) FROM (SELECT date, terminal, horizonte, run_id, _carga FROM raw.previsao GROUP BY ALL "
             "HAVING count(DISTINCT (produtividade_media, horas, unload_count)) > 1)", bloqueia=True),
    Checagem("conflito na mesma carga: fila",
             "SELECT count(*) FROM (SELECT date, terminal, horizonte, run_id, metrica, _carga FROM raw.fila_porto "
             "GROUP BY ALL HAVING count(DISTINCT valor) > 1)", bloqueia=True),
    Checagem("conflito na mesma carga: chuva",
             "SELECT count(*) FROM (SELECT data, cod_terminal, horizonte, run_id, referencia, _carga FROM raw.chuva "
             "GROUP BY ALL HAVING count(DISTINCT chuva_mm) > 1)", bloqueia=True),
    # Pendentes: o controle de execuções pode chegar depois do realizado; resolve-se no próximo lote.
    Checagem("realizado pendente: sem execução correspondente (ingestion_ts)",
             "SELECT count(*) FROM staging.realizado WHERE run_id IS NULL", bloqueia=False),
    Checagem("horizonte fora de 0..7",
             "SELECT count(*) FROM staging.previsao WHERE horizonte NOT BETWEEN 0 AND 7", bloqueia=True),
    Checagem("indicadores em partição de mês diferente da data",
             "SELECT count(*) FROM staging.indicadores_porto "
             "WHERE particao_ano <> year(date) OR particao_mes <> month(date)", bloqueia=False),
    Checagem("previsão nula", "SELECT count(*) FROM staging.previsao WHERE produtividade_media IS NULL",
             bloqueia=False),
    Checagem("realizado negativo", "SELECT count(*) FROM staging.realizado WHERE produtividade_real < 0",
             bloqueia=False),
    # Linhas de contexto sem previsão correspondente seriam descartadas pelo LEFT JOIN: só avisamos.
    *[
        Checagem(f"linhas de staging.{t} sem previsão correspondente",
                 f"SELECT count(*) FROM staging.{t} s "
                 f"ANTI JOIN staging.previsao p USING (date, terminal, horizonte, run_id)",
                 bloqueia=False)
        for t in ["realizado", "fila_porto", "indicadores_porto", "chuva"]
    ],
    # Garante que nenhum JOIN multiplicou ou perdeu linhas (nos dados do case: 15.647, conferido nos testes).
    Checagem("base reconstruída com uma linha por previsão",
             "SELECT abs((SELECT count(*) FROM core.base_reconstruida) - (SELECT count(*) FROM staging.previsao))",
             bloqueia=True),
]


def rodar(con: duckdb.DuckDBPyConnection, fase: str) -> None:
    """Roda as checagens cujas tabelas já existem na fase atual e grava o resultado em quality.checagens."""
    con.execute("CREATE SCHEMA IF NOT EXISTS quality")
    con.execute("CREATE TABLE IF NOT EXISTS quality.checagens "
                "(fase VARCHAR, nome VARCHAR, nivel VARCHAR, violacoes BIGINT)")
    con.execute("DELETE FROM quality.checagens WHERE fase = ?", [fase])
    for c in CHECAGENS:
        if (fase == "staging") == ("core." in c.sql):
            continue
        n = con.execute(c.sql).fetchone()[0]
        con.execute("INSERT INTO quality.checagens VALUES (?, ?, ?, ?)",
                    [fase, c.nome, "bloqueia" if c.bloqueia else "avisa", n])
        if n == 0:
            print(f"  ok      {c.nome}")
        elif c.bloqueia:
            raise RuntimeError(f"Checagem bloqueante falhou: {c.nome} ({n} violações)")
        else:
            print(f"  aviso   {c.nome}: {n}")
