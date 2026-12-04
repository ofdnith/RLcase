-- Realizado: JSON Lines aninhado.
--  * data-alvo em epoch (ms, UTC)              -> DATE
--  * terminal por ID numérico                  -> código via controle/terminais.csv
--  * não traz horizonte                        -> data-alvo - data de emissão da previsão
--  * não traz run_id; ingestion_ts está em UTC -> casa com controle/execucoes.csv convertido para UTC
-- Linhas cujo terminal ou execução ainda não chegaram no controle ficam com NULL ("pendentes")
-- e são resolvidas automaticamente quando o controle chegar (a staging é recalculada a partir da raw).
CREATE OR REPLACE TABLE staging.realizado AS
WITH bruto AS (
    SELECT
        epoch_ms(data_alvo_epoch_ms::BIGINT)::DATE                       AS date,
        terminal_id::INTEGER                                             AS terminal_id,
        data_emissao_previsao::DATE                                      AS data_emissao_previsao,
        nullif(produtividade_real, '')::DOUBLE                           AS produtividade_real,
        nullif(avg_idle_time_hours, '')::DOUBLE                          AS avg_idle_time_hours,
        strptime(ingestion_ts, '%Y-%m-%dT%H:%M:%SZ') AT TIME ZONE 'UTC'  AS ingestion_ts_utc,
        _carga
    FROM raw.realizado
)
SELECT
    b.date,
    t.terminal,
    (b.date - b.data_emissao_previsao)::INTEGER AS horizonte,
    e.run_id,
    b.produtividade_real,
    b.avg_idle_time_hours,
    b._carga
FROM bruto b
LEFT JOIN staging.terminais t ON t.terminal_id = b.terminal_id
LEFT JOIN staging.execucoes e ON e.ingestion_ts_utc = b.ingestion_ts_utc
QUALIFY row_number() OVER (PARTITION BY b.date, b.terminal_id, b.data_emissao_previsao, b.ingestion_ts_utc
                           ORDER BY b._carga DESC) = 1;
