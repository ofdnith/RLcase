-- Indicadores do porto: CSV particionado em ano=AAAA/mes=MM, separador ';', decimal com vírgula
-- e data dd/mm/aaaa. Lemos tudo como texto e convertemos explicitamente.
CREATE OR REPLACE TABLE staging.indicadores_porto AS
SELECT
    strptime(date, '%d/%m/%Y')::DATE                                   AS date,
    terminal::VARCHAR                                                  AS terminal,
    horizonte::INTEGER                                                 AS horizonte,
    run_id::VARCHAR                                                    AS run_id,
    replace(saldo_fiscal_ponderado_descarga, ',', '.')::DOUBLE         AS saldo_fiscal_ponderado_descarga,
    replace("indice_descarga_porto_d-1", ',', '.')::DOUBLE             AS "indice_descarga_porto_d-1",
    replace(indice_descarga_porto_d1, ',', '.')::DOUBLE                AS indice_descarga_porto_d1,
    ano::INTEGER                                                       AS particao_ano,
    mes::INTEGER                                                       AS particao_mes
FROM read_csv('{data_dir}/indicadores_porto/ano=*/mes=*/indicadores_porto.csv',
              header = true, delim = ';', all_varchar = true, nullstr = '',
              hive_partitioning = true);
