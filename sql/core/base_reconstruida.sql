-- Base reconstruída: uma linha por data-alvo × terminal × horizonte × execução.
-- A previsão é a espinha (define as linhas); as demais fontes entram por LEFT JOIN na mesma chave,
-- então informação ausente vira nulo e nunca exclui a linha.
--
-- Carga incremental: este SELECT é calculado só para as chaves afetadas pelo lote
-- (tabela temporária chaves_afetadas) e aplicado com MERGE (insere chave nova, atualiza chave existente).
SELECT
    p.date,
    p.terminal,
    p.produtividade_media,
    p.horizonte,
    r.produtividade_real,
    r.avg_idle_time_hours,
    CASE WHEN isodow(p.date) IN (6, 7) THEN 1 ELSE 0 END AS fim_de_semana,
    p.unload_count,
    p.horas,
    i.saldo_fiscal_ponderado_descarga,
    i."indice_descarga_porto_d-1",
    i.indice_descarga_porto_d1,
    f.fila_sum,
    f.carregando_sum,
    f.max_tempo_fila,
    f.max_tempo_carregando,
    p.date                AS data_previsao,
    c.chuva_mm_d0         AS "chuva observada_mm_d0",
    c."chuva_mm_d-1"      AS "chuva observada_mm_d-1",
    c.chuva_mm_d1         AS "chuva observada_mm_d1",
    p.run_id,
    e.source,
    e.ingestion_ts_brt    AS ingestion_ts
FROM staging.previsao p
JOIN chaves_afetadas                 k USING (date, terminal, horizonte, run_id)
LEFT JOIN staging.realizado          r USING (date, terminal, horizonte, run_id)
LEFT JOIN staging.indicadores_porto  i USING (date, terminal, horizonte, run_id)
LEFT JOIN staging.fila_porto         f USING (date, terminal, horizonte, run_id)
LEFT JOIN staging.chuva              c USING (date, terminal, horizonte, run_id)
LEFT JOIN staging.execucoes          e USING (run_id)
