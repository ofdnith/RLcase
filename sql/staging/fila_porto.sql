-- Fila do porto: formato longo (metrica, valor). O arquivo tem linhas repetidas idênticas (reenvio):
-- por chave e métrica fica uma linha só (a da carga mais recente). Depois pivotamos em 4 colunas.
CREATE OR REPLACE TABLE staging.fila_porto AS
WITH vigentes AS (
    SELECT date::DATE AS date, terminal, horizonte::INTEGER AS horizonte, run_id,
           metrica, nullif(valor, '')::DOUBLE AS valor, _carga
    FROM raw.fila_porto
    QUALIFY row_number() OVER (PARTITION BY date::DATE, terminal, horizonte::INTEGER, run_id, metrica
                               ORDER BY _carga DESC, valor) = 1
)
SELECT
    date, terminal, horizonte, run_id,
    max(valor) FILTER (WHERE metrica = 'fila_sum')             AS fila_sum,
    max(valor) FILTER (WHERE metrica = 'carregando_sum')       AS carregando_sum,
    max(valor) FILTER (WHERE metrica = 'max_tempo_fila')       AS max_tempo_fila,
    max(valor) FILTER (WHERE metrica = 'max_tempo_carregando') AS max_tempo_carregando,
    max(_carga)                                                AS _carga
FROM vigentes
GROUP BY ALL;
