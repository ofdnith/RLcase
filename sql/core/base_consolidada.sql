-- Base consolidada: a "versão vigente" de cada previsão.
-- Regra: para cada data-alvo × terminal × horizonte, vale a linha da execução com o maior
-- ingestion_ts (a mais recente). A linha inteira vem da mesma execução: não misturamos campos de
-- execuções diferentes, porque um reprocessamento substitui o registro todo.
-- Desempate determinístico por run_id. Como a versão vem do ingestion_ts (e não da ordem em que os
-- lotes chegaram), lotes fora de ordem levam ao mesmo resultado.
--
-- Carga incremental: recalculada só para as data × terminal × horizonte afetadas (DELETE + INSERT).
SELECT b.*
FROM core.base_reconstruida b
JOIN (SELECT DISTINCT date, terminal, horizonte FROM chaves_afetadas) k USING (date, terminal, horizonte)
QUALIFY row_number() OVER (
    PARTITION BY b.date, b.terminal, b.horizonte
    ORDER BY b.ingestion_ts DESC NULLS LAST, b.run_id DESC
) = 1
