-- Clima: Parquet em formato longo, uma linha por referência (D-1, D0, D+1). Pivotamos em 3 colunas.
CREATE OR REPLACE TABLE staging.chuva AS
SELECT
    data::DATE              AS date,
    cod_terminal::VARCHAR   AS terminal,
    horizonte::INTEGER      AS horizonte,
    run_id::VARCHAR         AS run_id,
    max(chuva_mm) FILTER (WHERE referencia = 'D0')  AS chuva_mm_d0,
    max(chuva_mm) FILTER (WHERE referencia = 'D-1') AS "chuva_mm_d-1",
    max(chuva_mm) FILTER (WHERE referencia = 'D+1') AS chuva_mm_d1
FROM read_parquet('{data_dir}/clima/chuva_observada.parquet')
GROUP BY ALL;
