-- Indicadores do porto: CSV particionado em ano=AAAA/mes=MM, separador ';', decimal com vírgula
-- e data dd/mm/aaaa. Convertidos explicitamente. Reenvio da mesma chave: vale a carga mais recente.
CREATE OR REPLACE TABLE staging.indicadores_porto AS
SELECT
    strptime(date, '%d/%m/%Y')::DATE                                     AS date,
    terminal,
    horizonte::INTEGER                                                   AS horizonte,
    run_id,
    replace(nullif(saldo_fiscal_ponderado_descarga, ''), ',', '.')::DOUBLE AS saldo_fiscal_ponderado_descarga,
    replace(nullif("indice_descarga_porto_d-1", ''), ',', '.')::DOUBLE     AS "indice_descarga_porto_d-1",
    replace(nullif(indice_descarga_porto_d1, ''), ',', '.')::DOUBLE        AS indice_descarga_porto_d1,
    ano::INTEGER                                                         AS particao_ano,
    mes::INTEGER                                                         AS particao_mes,
    _carga
FROM raw.indicadores_porto
QUALIFY row_number() OVER (PARTITION BY strptime(date, '%d/%m/%Y')::DATE, terminal, horizonte::INTEGER, run_id
                           ORDER BY _carga DESC) = 1;
