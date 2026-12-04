-- Fila do porto: formato longo (metrica, valor). O arquivo tem linhas repetidas idênticas
-- (reenvio), então removemos duplicatas exatas antes de pivotar para uma coluna por métrica.
CREATE OR REPLACE TABLE staging.fila_porto AS
WITH distintas AS (
    SELECT DISTINCT
        date::DATE AS date, terminal::VARCHAR AS terminal, horizonte::INTEGER AS horizonte,
        run_id::VARCHAR AS run_id, metrica::VARCHAR AS metrica, valor::DOUBLE AS valor
    FROM read_csv('{data_dir}/fila_porto/fila_porto_long.csv',
                  header = true, all_varchar = true, nullstr = '')
)
SELECT
    date, terminal, horizonte, run_id,
    max(valor) FILTER (WHERE metrica = 'fila_sum')             AS fila_sum,
    max(valor) FILTER (WHERE metrica = 'carregando_sum')       AS carregando_sum,
    max(valor) FILTER (WHERE metrica = 'max_tempo_fila')       AS max_tempo_fila,
    max(valor) FILTER (WHERE metrica = 'max_tempo_carregando') AS max_tempo_carregando
FROM distintas
GROUP BY ALL;
