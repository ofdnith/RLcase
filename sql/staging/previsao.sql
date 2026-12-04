-- Previsão: a "espinha" da base, uma linha por data × terminal × horizonte × execução.
-- Se a mesma chave chegar de novo (reenvio da mesma execução), vale a carga mais recente.
CREATE OR REPLACE TABLE staging.previsao AS
SELECT
    date::DATE                                AS date,
    terminal,
    horizonte::INTEGER                        AS horizonte,
    run_id,
    nullif(produtividade_media, '')::DOUBLE   AS produtividade_media,
    nullif(horas, '')::DOUBLE                 AS horas,
    nullif(unload_count, '')::DOUBLE          AS unload_count,
    _carga
FROM raw.previsao
QUALIFY row_number() OVER (PARTITION BY date::DATE, terminal, horizonte::INTEGER, run_id
                           ORDER BY _carga DESC) = 1;
