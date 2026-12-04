-- Base da análise do erro: pares válidos (mesmos da acurácia) com os fatores de contexto.
-- Cada fator é marcado como conhecido ANTES do dia (pode virar entrada do modelo de previsão)
-- ou só DEPOIS (explica o erro, mas não pode ser usado para prever). Ver docs/analise_erro.md.
CREATE OR REPLACE TABLE analysis.base_erro AS
SELECT
    p.date, p.terminal, p.horizonte, p.previsto, p.realizado, p.erro, p.erro_abs,
    b.fim_de_semana,
    dayname(p.date)                       AS dia_semana,
    strftime(p.date, '%Y-%m')             AS mes,
    b.unload_count, b.horas,
    b.saldo_fiscal_ponderado_descarga,
    b."indice_descarga_porto_d-1"         AS indice_descarga_d_1,
    b.indice_descarga_porto_d1            AS indice_descarga_d1,
    b.fila_sum, b.carregando_sum, b.max_tempo_fila, b.max_tempo_carregando,
    b."chuva observada_mm_d0"             AS chuva_d0,
    b."chuva observada_mm_d-1"            AS chuva_d_1,
    b."chuva observada_mm_d1"             AS chuva_d1,
    b.avg_idle_time_hours,
    b.run_id = 'run_02'                   AS reprocessado
FROM metrics.pares p
JOIN core.base_consolidada b USING (date, terminal, horizonte)
WHERE p.status = 'valido';
