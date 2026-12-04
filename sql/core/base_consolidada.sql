-- Base consolidada: a "versão vigente" de cada previsão.
-- Regra: para cada data-alvo × terminal × horizonte, vale a linha da execução com o maior
-- ingestion_ts (a mais recente). A linha inteira vem da mesma execução: não misturamos
-- campos de execuções diferentes, porque um reprocessamento substitui o registro todo.
-- Desempate determinístico por run_id, caso duas execuções tenham o mesmo ingestion_ts.
CREATE OR REPLACE TABLE core.base_consolidada AS
SELECT *
FROM core.base_reconstruida
QUALIFY row_number() OVER (
    PARTITION BY date, terminal, horizonte
    ORDER BY ingestion_ts DESC, run_id DESC
) = 1
ORDER BY date, terminal, horizonte;
