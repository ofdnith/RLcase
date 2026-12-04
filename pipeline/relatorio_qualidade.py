"""Relatório de qualidade de dados: perfil das fontes e da base, consistência entre fontes.

Gera `output/qualidade/relatorio_qualidade.md` (leitura humana) e `perfil_colunas.csv`, e grava as
tabelas `quality.perfil_colunas` e `quality.consistencia` no banco local. Os números deste relatório
justificam as regras de tratamento usadas na acurácia (ver docs/premissas.md).
"""

from pathlib import Path

import duckdb

NUMERICAS = [
    "produtividade_media", "produtividade_real", "avg_idle_time_hours", "unload_count", "horas",
    "saldo_fiscal_ponderado_descarga", "indice_descarga_porto_d-1", "indice_descarga_porto_d1",
    "fila_sum", "carregando_sum", "max_tempo_fila", "max_tempo_carregando",
    "chuva observada_mm_d0", "chuva observada_mm_d-1", "chuva observada_mm_d1",
]

# Fontes com chave de negócio; as linhas brutas vêm da camada raw (acumulado de todas as cargas).
FONTES = ["previsao", "realizado", "fila_porto", "indicadores_porto", "chuva"]

# Consistência entre fontes: (nome, sql que retorna um número, como interpretar).
CONSISTENCIA = [
    ("chaves reprocessadas (existem no run_01 e no run_02)",
     "SELECT count(*) FROM core.base_reconstruida a JOIN core.base_reconstruida b USING (date, terminal, horizonte) "
     "WHERE a.run_id = 'run_01' AND b.run_id = 'run_02'",
     "O run_02 reprocessou essas previsões; a consolidação fica com a versão do run_02."),
    ("... das quais a previsão mudou",
     "SELECT count(*) FROM core.base_reconstruida a JOIN core.base_reconstruida b USING (date, terminal, horizonte) "
     "WHERE a.run_id = 'run_01' AND b.run_id = 'run_02' "
     "AND a.produtividade_media IS DISTINCT FROM b.produtividade_media",
     "Reprocessamento altera valores: escolher a versão errada mudaria a acurácia."),
    ("chaves que só existem no run_02",
     "SELECT count(*) FROM core.base_reconstruida b WHERE run_id = 'run_02' AND NOT EXISTS ("
     "SELECT 1 FROM core.base_reconstruida a WHERE a.run_id = 'run_01' AND a.date = b.date "
     "AND a.terminal = b.terminal AND a.horizonte = b.horizonte)",
     "Previsões novas trazidas pelo reprocessamento."),
    ("data × terminal com realizado diferente entre horizontes (consolidada)",
     "SELECT count(*) FROM (SELECT date, terminal FROM core.base_consolidada WHERE produtividade_real IS NOT NULL "
     "GROUP BY ALL HAVING count(DISTINCT produtividade_real) > 1)",
     "O realizado vem atrelado a cada previsão emitida, não é um valor único por dia: cada previsão "
     "é comparada com o seu próprio realizado."),
    ("pares com previsão e realizado (consolidada)",
     "SELECT count(*) FROM core.base_consolidada "
     "WHERE produtividade_media IS NOT NULL AND produtividade_real IS NOT NULL",
     "Base efetiva para medir acurácia (antes de excluir negativos)."),
    ("previsão sem realizado (consolidada)",
     "SELECT count(*) FROM core.base_consolidada WHERE produtividade_media IS NOT NULL AND produtividade_real IS NULL",
     "Não entram na acurácia; contam como falta de cobertura."),
    ("realizado sem previsão (consolidada)",
     "SELECT count(*) FROM core.base_consolidada WHERE produtividade_media IS NULL AND produtividade_real IS NOT NULL",
     "Não há o que avaliar; contam como falha de cobertura da previsão."),
    ("realizado = 0 em dia sem operação (horas = 0 ou unload_count = 0)",
     "SELECT count(*) FROM core.base_consolidada WHERE produtividade_real = 0 AND (horas = 0 OR unload_count = 0)",
     "Zeros de dia sem operação: todos estes também têm previsão nula."),
    ("realizado = 0 com operação prevista",
     "SELECT count(*) FROM core.base_consolidada "
     "WHERE produtividade_real = 0 AND produtividade_media IS NOT NULL",
     "Zero possivelmente real (parada não prevista) ou falha de medição: fica na conta e é sinalizado."),
    ("datas com mais de 30% dos realizados = 0 (consolidada)",
     "SELECT count(*) FROM (SELECT date FROM core.base_consolidada WHERE produtividade_real IS NOT NULL "
     "GROUP BY 1 HAVING avg((produtividade_real = 0)::INT) > 0.3)",
     "A última data-alvo (13/01/2026) tem 53% de zeros: realizado provavelmente incompleto no corte. "
     "Fica na conta, mas é risco para o alerta mais recente (ver premissas)."),
    ("realizado negativo (consolidada)",
     "SELECT count(*) FROM core.base_consolidada WHERE produtividade_real < 0",
     "Produtividade não pode ser negativa: tratado como inválido."),
    ("... dos quais no terminal T21",
     "SELECT count(*) FROM core.base_consolidada WHERE produtividade_real < 0 AND terminal = 'T21'",
     "Todos no mesmo terminal e com módulo próximo da média dele: indício de sinal invertido na origem."),
    ("terminais com menos de 30 pares previsão × realizado",
     "SELECT count(*) FROM (SELECT terminal FROM core.base_consolidada GROUP BY 1 "
     "HAVING count(*) FILTER (WHERE produtividade_media IS NOT NULL AND produtividade_real IS NOT NULL) < 30)",
     "Amostra pequena demais para métricas e alertas confiáveis."),
    ("terminais sem nenhum dado de fila",
     "SELECT count(*) FROM (SELECT terminal FROM core.base_consolidada GROUP BY 1 HAVING count(fila_sum) = 0)",
     "Fonte de fila não cobre esses terminais: nulo estrutural, não falha pontual."),
]


def _md_tabela(cabecalho: list[str], linhas: list[tuple]) -> str:
    def fmt(v):
        if v is None:
            return ""
        if isinstance(v, float):
            return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        if isinstance(v, int):
            return f"{v:,}".replace(",", ".")
        return str(v)

    saida = ["| " + " | ".join(cabecalho) + " |", "|" + "---|" * len(cabecalho)]
    saida += ["| " + " | ".join(fmt(v) for v in linha) + " |" for linha in linhas]
    return "\n".join(saida)


def gerar(con: duckdb.DuckDBPyConnection, destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)

    # 1. Fontes: linhas brutas x após staging
    fontes = []
    for nome in FONTES:
        bruto = con.execute(f"SELECT count(*) FROM raw.{nome}").fetchone()[0]
        staging = con.execute(f"SELECT count(*) FROM staging.{nome}").fetchone()[0]
        orfas = 0 if nome == "previsao" else con.execute(
            f"SELECT count(*) FROM staging.{nome} ANTI JOIN staging.previsao USING (date, terminal, horizonte, run_id)"
        ).fetchone()[0]
        fontes.append((nome, bruto, staging, orfas))
    cargas = con.execute("SELECT count(*), count(DISTINCT lote) FROM raw.cargas").fetchone()
    notas_fontes = (
        f"- {cargas[0]} arquivo(s) carregado(s) em {cargas[1]} lote(s).\n"
        "- `fila_porto`: formato longo (4 métricas por chave) com linhas duplicadas idênticas; "
        "o staging remove as duplicatas e pivota.\n"
        "- `chuva`: formato longo (D-1, D0, D+1 por chave); o staging pivota.\n"
        "- `realizado`: uma linha por previsão emitida que teve realizado.\n"
        "- Reenvios da mesma chave aparecem na raw e são resolvidos na staging (vale a carga mais recente)."
    )

    # 2. Perfil das colunas da base reconstruída
    con.execute("CREATE SCHEMA IF NOT EXISTS quality")
    partes = [
        f"""SELECT '{c}' AS coluna,
                   count(*) - count("{c}") AS nulos,
                   round(100.0 * (count(*) - count("{c}")) / count(*), 2) AS pct_nulos,
                   count(*) FILTER (WHERE "{c}" = 0) AS zeros,
                   count(*) FILTER (WHERE "{c}" < 0) AS negativos,
                   min("{c}") AS minimo,
                   quantile_cont("{c}", 0.5) AS mediana,
                   quantile_cont("{c}", 0.99) AS p99,
                   max("{c}") AS maximo
            FROM core.base_reconstruida"""
        for c in NUMERICAS
    ]
    con.execute("CREATE OR REPLACE TABLE quality.perfil_colunas AS " + " UNION ALL ".join(partes))
    perfil = con.execute("SELECT * FROM quality.perfil_colunas").fetchall()
    con.execute(f"COPY quality.perfil_colunas TO '{(destino / 'perfil_colunas.csv').as_posix()}' (HEADER)")

    # 3. Consistência entre fontes
    resultados = [(nome, con.execute(sql).fetchone()[0], leitura) for nome, sql, leitura in CONSISTENCIA]
    con.execute("CREATE OR REPLACE TABLE quality.consistencia (item VARCHAR, valor BIGINT, leitura VARCHAR)")
    con.executemany("INSERT INTO quality.consistencia VALUES (?, ?, ?)", resultados)

    # 4. Cobertura por terminal (os menores)
    cobertura = con.execute("""
        SELECT terminal, count(*) AS linhas,
               count(*) FILTER (WHERE produtividade_media IS NOT NULL AND produtividade_real IS NOT NULL) AS pares,
               min(date) AS primeira_data, max(date) AS ultima_data
        FROM core.base_consolidada GROUP BY 1 ORDER BY pares, terminal LIMIT 10
    """).fetchall()

    # 5. Checagens do pipeline
    checagens = con.execute("SELECT nome, nivel, violacoes FROM quality.checagens ORDER BY nivel, nome").fetchall()

    md = f"""# Relatório de qualidade de dados

Gerado automaticamente por `python -m pipeline`. Não edite à mão.

## 1. Fontes: linhas na raw, após staging e sem previsão correspondente

{_md_tabela(["fonte", "linhas na raw (todas as cargas)", "linhas após staging", "chaves sem previsão"], fontes)}

{notas_fontes}

## 2. Perfil das colunas numéricas (base reconstruída, 15.647 linhas)

{_md_tabela(["coluna", "nulos", "% nulos", "zeros", "negativos", "mín", "mediana", "p99", "máx"], perfil)}

## 3. Consistência entre fontes e anomalias

{_md_tabela(["item", "valor", "leitura"], resultados)}

## 4. Terminais com menor cobertura (base consolidada)

{_md_tabela(["terminal", "linhas", "pares previsão × realizado", "primeira data", "última data"], cobertura)}

## 5. Checagens do pipeline

`bloqueia` interrompe o pipeline se houver violação; `avisa` só registra.

{_md_tabela(["checagem", "nível", "violações"], checagens)}
"""
    (destino / "relatorio_qualidade.md").write_text(md, encoding="utf-8")
