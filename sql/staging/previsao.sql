-- Previsão: CSV com vírgula. É a "espinha" da base: uma linha por data × terminal × horizonte × execução.
CREATE OR REPLACE TABLE staging.previsao AS
SELECT
    date::DATE                  AS date,
    terminal::VARCHAR           AS terminal,
    horizonte::INTEGER          AS horizonte,
    run_id::VARCHAR             AS run_id,
    produtividade_media::DOUBLE AS produtividade_media,
    horas::DOUBLE               AS horas,
    unload_count::DOUBLE        AS unload_count
FROM read_csv('{data_dir}/previsao/previsao_produtividade.csv',
              header = true, delim = ',', all_varchar = true, nullstr = '');
