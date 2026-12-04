-- Clima: formato longo, uma linha por referência (D-1, D0, D+1). Pivotamos em 3 colunas.
-- Reenvio da mesma chave e referência: vale a carga mais recente.
CREATE OR REPLACE TABLE staging.chuva AS
WITH vigentes AS (
    SELECT data::DATE AS date, cod_terminal AS terminal, horizonte::INTEGER AS horizonte, run_id,
           referencia, nullif(chuva_mm, '')::DOUBLE AS chuva_mm, _carga
    FROM raw.chuva
    QUALIFY row_number() OVER (PARTITION BY data::DATE, cod_terminal, horizonte::INTEGER, run_id, referencia
                               ORDER BY _carga DESC) = 1
)
SELECT
    date, terminal, horizonte, run_id,
    max(chuva_mm) FILTER (WHERE referencia = 'D0')  AS chuva_mm_d0,
    max(chuva_mm) FILTER (WHERE referencia = 'D-1') AS "chuva_mm_d-1",
    max(chuva_mm) FILTER (WHERE referencia = 'D+1') AS chuva_mm_d1,
    max(_carga)                                     AS _carga
FROM vigentes
GROUP BY ALL;
