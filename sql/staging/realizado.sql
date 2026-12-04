-- Realizado: JSON Lines aninhado.
--  * data-alvo em epoch (ms, UTC)             -> DATE
--  * terminal por ID numérico                 -> código via controle/terminais.csv
--  * não traz horizonte                       -> data-alvo - data de emissão da previsão
--  * não traz run_id; ingestion_ts está em UTC -> casa com controle/execucoes.csv convertido para UTC
CREATE OR REPLACE TABLE staging.realizado AS
WITH bruto AS (
    SELECT
        epoch_ms(chave.data_alvo_epoch_ms)::DATE                         AS date,
        chave.terminal_id::INTEGER                                       AS terminal_id,
        chave.data_emissao_previsao::DATE                                AS data_emissao_previsao,
        metricas.produtividade_real::DOUBLE                              AS produtividade_real,
        metricas.avg_idle_time_hours::DOUBLE                             AS avg_idle_time_hours,
        strptime(ingestion_ts, '%Y-%m-%dT%H:%M:%SZ') AT TIME ZONE 'UTC'  AS ingestion_ts_utc
    FROM read_json('{data_dir}/realizado/realizado_produtividade.jsonl',
                   format = 'newline_delimited',
                   columns = {{
                       chave: 'STRUCT(data_alvo_epoch_ms BIGINT, terminal_id BIGINT, data_emissao_previsao VARCHAR)',
                       metricas: 'STRUCT(produtividade_real DOUBLE, avg_idle_time_hours DOUBLE)',
                       ingestion_ts: 'VARCHAR'
                   }})
)
SELECT
    b.date,
    t.terminal,
    (b.date - b.data_emissao_previsao)::INTEGER AS horizonte,
    e.run_id,
    b.produtividade_real,
    b.avg_idle_time_hours
FROM bruto b
LEFT JOIN staging.terminais t ON t.terminal_id = b.terminal_id
LEFT JOIN staging.execucoes e ON e.ingestion_ts_utc = b.ingestion_ts_utc;
