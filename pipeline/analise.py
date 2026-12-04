"""Análise do erro, parte SQL: WAPE e viés quebrados por faixa de cada fator (tabela analysis.erro_por_fator).

Roda dentro do pipeline (só DuckDB). O modelo explicativo e os gráficos ficam em
`analise/explica_erro.py` e no notebook, que usam as bibliotecas de requirements-analise.txt.
"""

import duckdb

# fator -> (expressão SQL da faixa, momento em que o fator é conhecido)
#   "antes": disponível quando a previsão é feita; "depois": só após o dia (explica, mas não prevê)
FAIXAS_FIXAS = {
    "horizonte": ("horizonte::VARCHAR", "antes"),
    "fim_de_semana": ("CASE fim_de_semana WHEN 1 THEN 'sim' ELSE 'não' END", "antes"),
    "dia_semana": ("dia_semana", "antes"),
    "mes": ("mes", "antes"),
    "reprocessado": ("CASE WHEN reprocessado THEN 'sim (run_02)' ELSE 'não (run_01)' END", "antes"),
    "chuva_d0": ("CASE WHEN chuva_d0 IS NULL THEN 'sem dado' WHEN chuva_d0 = 0 THEN '0 mm' "
                 "WHEN chuva_d0 <= 10 THEN '0-10 mm' WHEN chuva_d0 <= 25 THEN '10-25 mm' ELSE '>25 mm' END", "depois"),
    "chuva_d_1": ("CASE WHEN chuva_d_1 IS NULL THEN 'sem dado' WHEN chuva_d_1 = 0 THEN '0 mm' "
                  "WHEN chuva_d_1 <= 10 THEN '0-10 mm' WHEN chuva_d_1 <= 25 THEN '10-25 mm' ELSE '>25 mm' END",
                  "antes"),
    "chuva_d1": ("CASE WHEN chuva_d1 IS NULL THEN 'sem dado' WHEN chuva_d1 = 0 THEN '0 mm' "
                 "WHEN chuva_d1 <= 10 THEN '0-10 mm' WHEN chuva_d1 <= 25 THEN '10-25 mm' ELSE '>25 mm' END", "depois"),
    "fila_sum": ("CASE WHEN fila_sum IS NULL THEN 'sem dado' WHEN fila_sum = 0 THEN '0' "
                 "WHEN fila_sum <= 2 THEN '0-2' WHEN fila_sum <= 5 THEN '2-5' ELSE '>5' END", "depois"),
    "max_tempo_fila": ("CASE WHEN max_tempo_fila IS NULL THEN 'sem dado' WHEN max_tempo_fila = 0 THEN '0 h' "
                       "WHEN max_tempo_fila <= 8 THEN '0-8 h' WHEN max_tempo_fila <= 20 THEN '8-20 h' ELSE '>20 h' END",
                       "depois"),
}
# Fatores contínuos: faixas por quartil (ntile), rotuladas com mínimo e máximo da faixa.
QUARTIS = {
    "previsto": "antes",
    "unload_count": "antes",
    "horas": "antes",
    "saldo_fiscal_ponderado_descarga": "antes",
    "indice_descarga_d_1": "antes",
    "indice_descarga_d1": "depois",
    "carregando_sum": "depois",
    "avg_idle_time_hours": "depois",
}


def gerar(con: duckdb.DuckDBPyConnection) -> None:
    partes = []
    for fator, (expr, momento) in FAIXAS_FIXAS.items():
        partes.append(f"""
            SELECT '{fator}' AS fator, '{momento}' AS conhecido, {expr} AS faixa, min({fator})::VARCHAR AS ordem,
                   count(*) AS n, sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
                   sum(erro) / nullif(sum(realizado), 0) AS vies_pct, avg(erro_abs) AS mae
            FROM analysis.base_erro GROUP BY 3""")
    for fator, momento in QUARTIS.items():
        partes.append(f"""
            SELECT '{fator}' AS fator, '{momento}' AS conhecido,
                   CASE WHEN q IS NULL THEN 'sem dado'
                        ELSE 'Q' || q || ' (' || round(min({fator}), 2) || ' a ' || round(max({fator}), 2) || ')'
                   END AS faixa,
                   coalesce(q, 99)::VARCHAR AS ordem,
                   count(*) AS n, sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
                   sum(erro) / nullif(sum(realizado), 0) AS vies_pct, avg(erro_abs) AS mae
            FROM (SELECT *, CASE WHEN {fator} IS NOT NULL
                                 THEN ntile(4) OVER (PARTITION BY {fator} IS NULL ORDER BY {fator}) END AS q
                  FROM analysis.base_erro)
            GROUP BY q""")
    con.execute("CREATE OR REPLACE TABLE analysis.erro_por_fator AS " + " UNION ALL ".join(partes))
    # Amplitude: quanto o WAPE varia entre as faixas de cada fator (faixas com >= 100 pares).
    con.execute("""
        CREATE OR REPLACE TABLE analysis.amplitude_por_fator AS
        SELECT fator, any_value(conhecido) AS conhecido,
               min(wape) AS menor_wape, max(wape) AS maior_wape, max(wape) - min(wape) AS amplitude,
               arg_min(faixa, wape) AS faixa_melhor, arg_max(faixa, wape) AS faixa_pior
        FROM analysis.erro_por_fator WHERE n >= 100
        GROUP BY fator ORDER BY amplitude DESC
    """)
