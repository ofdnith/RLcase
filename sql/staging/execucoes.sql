-- Controle de execuções. ingestion_ts vem em horário de Brasília (sem fuso no texto).
-- Guardamos também a versão em UTC para casar com o realizado, que vem em UTC.
CREATE OR REPLACE TABLE staging.execucoes AS
SELECT
    run_id,
    strptime(ingestion_ts, '%Y-%m-%d %H:%M:%S')                                  AS ingestion_ts_brt,
    timezone('America/Sao_Paulo', strptime(ingestion_ts, '%Y-%m-%d %H:%M:%S'))   AS ingestion_ts_utc,
    source
FROM raw.execucoes
QUALIFY row_number() OVER (PARTITION BY run_id ORDER BY _carga DESC) = 1;
