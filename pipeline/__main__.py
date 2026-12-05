"""Executa o pipeline: raw -> staging -> core (incremental) -> qualidade -> acurácia e alerta -> exportação.

Uso:
    python -m pipeline                 # carrega a pasta DATA_DIR (arquivos já carregados são ignorados)
    python -m pipeline --lote PASTA    # carrega um lote novo (mesma estrutura de pastas das fontes)
    python -m pipeline --do-zero       # apaga o banco local e recomeça

Idempotência no cenário real (fontes chegando todo dia, reprocessamentos de dias passados):
* raw: só acrescenta; um arquivo com o mesmo conteúdo (hash) nunca é carregado duas vezes;
* staging: recalculada da raw, com a versão mais recente de cada chave por fonte;
* core: só as chaves afetadas pelo lote são recalculadas, via MERGE (upsert);
* consolidada: versão vigente pelo ingestion_ts, então a ordem de chegada dos lotes não importa.
"""

import argparse
import sys
from pathlib import Path

import duckdb

from pipeline import analise, config, qualidade, raw, relatorio_qualidade

ETAPAS_STAGING = ["terminais", "execucoes", "previsao", "realizado",
                  "fila_porto", "indicadores_porto", "chuva"]
FONTES_COM_CHAVE = ["previsao", "realizado", "fila_porto", "indicadores_porto", "chuva"]
CHAVE = "date, terminal, horizonte, run_id"


def _sql(camada: str, nome: str) -> str:
    return (config.SQL_DIR / camada / f"{nome}.sql").read_text(encoding="utf-8")


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def marcar_chaves_afetadas(con: duckdb.DuckDBPyConnection, cargas: list[raw.Carga]) -> int:
    """Cria a tabela temporária chaves_afetadas com as chaves tocadas pelas cargas novas."""
    ids = [c.carga for c in cargas]
    controle_mudou = any(c.fonte in ("execucoes", "terminais") for c in cargas)
    if controle_mudou:
        # Mudou o de-para ou as execuções: qualquer linha pode mudar, então recalculamos tudo.
        fontes_sql = " UNION ".join(f"SELECT {CHAVE} FROM staging.{f}" for f in FONTES_COM_CHAVE)
        con.execute(f"CREATE OR REPLACE TEMP TABLE chaves_afetadas AS {fontes_sql}")
    else:
        lista = ", ".join(map(str, ids)) or "NULL"
        fontes_sql = " UNION ".join(
            f"SELECT {CHAVE} FROM staging.{f} WHERE _carga IN ({lista})" for f in FONTES_COM_CHAVE
        )
        con.execute(f"CREATE OR REPLACE TEMP TABLE chaves_afetadas AS {fontes_sql}")
    con.execute("DELETE FROM chaves_afetadas WHERE run_id IS NULL OR terminal IS NULL")
    return con.execute("SELECT count(*) FROM chaves_afetadas").fetchone()[0]


def atualizar_core(con: duckdb.DuckDBPyConnection) -> None:
    select_base = _sql("core", "base_reconstruida")
    con.execute(f"CREATE TABLE IF NOT EXISTS core.base_reconstruida AS SELECT * FROM ({select_base}) LIMIT 0")
    con.execute(f"""
        MERGE INTO core.base_reconstruida USING ({select_base}) AS novo USING ({CHAVE})
        WHEN MATCHED THEN UPDATE
        WHEN NOT MATCHED THEN INSERT
    """)
    select_consolidada = _sql("core", "base_consolidada")
    con.execute(f"CREATE TABLE IF NOT EXISTS core.base_consolidada AS "
                f"SELECT * FROM ({select_consolidada}) LIMIT 0")
    con.execute("DELETE FROM core.base_consolidada WHERE (date, terminal, horizonte) IN "
                "(SELECT DISTINCT date, terminal, horizonte FROM chaves_afetadas)")
    con.execute(f"INSERT INTO core.base_consolidada {select_consolidada}")


def exportar(con: duckdb.DuckDBPyConnection) -> None:
    ordem = {"base_reconstruida": "date, terminal, horizonte, run_id",
             "base_consolidada": "date, terminal, horizonte"}
    for nome, ordenar in ordem.items():
        destino = config.OUTPUT_DIR / f"{nome}.csv"
        consulta = f"SELECT * FROM core.{nome} ORDER BY {ordenar}"
        con.execute(f"COPY (SELECT * REPLACE (strftime(ingestion_ts, '%Y-%m-%d %H:%M:%S') AS ingestion_ts) "
                    f"FROM ({consulta})) TO '{destino.as_posix()}' (HEADER, DELIMITER ',')")
        con.execute(f"COPY ({consulta}) TO '{destino.with_suffix('.parquet').as_posix()}' (FORMAT parquet)")
        print(f"  {destino} (+ .parquet)")
    tabelas = {
        "acuracia/geral": ("metrics.acuracia_geral", "1"),
        "acuracia/por_horizonte": ("metrics.acuracia_horizonte", "horizonte"),
        "acuracia/por_terminal": ("metrics.acuracia_terminal", "terminal"),
        "acuracia/por_terminal_horizonte": ("metrics.acuracia_terminal_horizonte", "terminal, horizonte"),
        "acuracia/cobertura_por_terminal": ("metrics.cobertura_terminal", "terminal"),
        "alertas/ativos": ("alerts.ativos", "piora_pp DESC, terminal"),
        "alertas/episodios": ("alerts.episodios", "terminal, inicio"),
        "alertas/wape_diario": ("alerts.wape_diario", "terminal, date"),
        "alertas/cronicos_ativos": ("alerts.cronicos_ativos", "wape_recente DESC, terminal"),
        "alertas/episodios_cronico": ("alerts.episodios_cronico", "terminal, inicio"),
        "alertas/cronico_diario": ("alerts.cronico_diario", "terminal, date"),
        "alertas/sensibilidade": ("alerts.sensibilidade", "fator_piora, piora_minima_pp"),
        "analise/erro_por_fator": ("analysis.erro_por_fator", "fator, ordem"),
        "analise/amplitude_por_fator": ("analysis.amplitude_por_fator", "amplitude DESC"),
        "analise/baseline_comparacao": ("analysis.baseline_comparacao", "recorte, ordem"),
    }
    for nome, (tabela, ordenar) in tabelas.items():
        destino = config.OUTPUT_DIR / f"{nome}.csv"
        destino.parent.mkdir(parents=True, exist_ok=True)
        con.execute(f"COPY (SELECT * FROM {tabela} ORDER BY {ordenar}) TO '{destino.as_posix()}' (HEADER)")
    print(f"  {config.OUTPUT_DIR}/acuracia, alertas e analise (*.csv)")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lote", type=Path, default=config.DATA_DIR,
                        help="pasta do lote a carregar (padrão: DATA_DIR)")
    parser.add_argument("--do-zero", action="store_true", help="apaga o banco local antes de carregar")
    args = parser.parse_args(argv)

    lote = args.lote.resolve()
    if not lote.is_dir():
        sys.exit(f"Pasta do lote não encontrada: {lote}\n"
                 "Copie a pasta `dados/` do case para a raiz do projeto ou defina DATA_DIR.")

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.do_zero:
        config.DB_PATH.unlink(missing_ok=True)

    con = duckdb.connect(str(config.DB_PATH))
    con.execute("SET TimeZone = 'UTC'")  # resultado não depende do fuso da máquina
    for schema in ("staging", "core", "metrics", "alerts", "analysis"):
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    con.execute(_sql("raw", "tabelas"))

    print(f"1/5 Raw: lote {lote}")
    cargas, ignorados = raw.carregar_lote(con, lote)
    for c in cargas:
        print(f"  carga {c.carga}: {c.fonte} <- {c.arquivo} ({_fmt(c.linhas)} linhas)")
    print(f"  {len(cargas)} arquivo(s) novo(s), {ignorados} já carregado(s) antes (ignorados)")
    if not cargas and ignorados == 0:
        sys.exit(f"Nenhum arquivo de fonte reconhecido em {lote}")

    print("2/6 Staging (padronização e versão mais recente por fonte)")
    for nome in ETAPAS_STAGING:
        con.execute(_sql("staging", nome))
        print(f"  staging.{nome}: {_fmt(con.execute(f'SELECT count(*) FROM staging.{nome}').fetchone()[0])} linhas")
    qualidade.rodar(con, "staging")

    print("3/6 Core (MERGE das chaves afetadas)")
    afetadas = marcar_chaves_afetadas(con, cargas)
    atualizar_core(con)
    for nome in ("base_reconstruida", "base_consolidada"):
        print(f"  core.{nome}: {_fmt(con.execute(f'SELECT count(*) FROM core.{nome}').fetchone()[0])} linhas")
    print(f"  chaves recalculadas neste lote: {_fmt(afetadas)}")
    qualidade.rodar(con, "core")

    print("4/6 Relatório de qualidade")
    relatorio_qualidade.gerar(con, config.OUTPUT_DIR / "qualidade")
    print(f"  {config.OUTPUT_DIR / 'qualidade' / 'relatorio_qualidade.md'}")

    print("5/6 Acurácia e alerta")
    for camada, nome in (("metrics", "pares"), ("metrics", "acuracia"), ("alerts", "alerta_degradacao"),
                         ("alerts", "alerta_cronico"), ("alerts", "sensibilidade")):
        con.execute(_sql(camada, nome))
    geral = con.execute("SELECT n, wape, mae, vies FROM metrics.acuracia_geral").fetchone()
    if geral[0]:
        n, wape, mae, vies = geral
        print(f"  acurácia geral: {_fmt(n)} pares, WAPE {wape:.1%}, MAE {mae:.2f}, viés {vies:+.2f}")
    else:
        print("  acurácia geral: ainda não há pares previsão × realizado")
    for t, desde, situacao, base, rec in con.execute(
            "SELECT terminal, em_alerta_desde, situacao, wape_base, wape_recente FROM alerts.ativos").fetchall():
        print(f"  ALERTA {t} desde {desde} ({situacao}): WAPE {base:.0%} -> {rec:.0%}")
    for t, desde, motivo, rec in con.execute(
            "SELECT terminal, em_alerta_desde, motivo, wape_recente FROM alerts.cronicos_ativos").fetchall():
        print(f"  ERRO CRÔNICO {t} desde {desde} ({motivo}): WAPE 14 dias {rec:.0%}")

    con.execute(_sql("analysis", "base_erro"))
    analise.gerar(con)
    print("  análise do erro por fator: analysis.erro_por_fator")
    con.execute(_sql("analysis", "baseline_ingenua"))
    m, b7, b28 = con.execute("SELECT wape_modelo, wape_media7, wape_media28 FROM analysis.baseline_comparacao "
                             "WHERE recorte = 'geral'").fetchone() or (None, None, None)
    if m is not None:
        print(f"  modelo x previsão ingênua: WAPE {m:.1%} x média 7 dias {b7:.1%} x média 28 dias {b28:.1%}")

    print("6/6 Exportação")
    exportar(con)
    con.close()
    print(f"Banco local: {config.DB_PATH}")


if __name__ == "__main__":
    main()
