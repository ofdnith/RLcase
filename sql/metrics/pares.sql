-- Pares previsão × realizado da base consolidada, com o status de cada linha.
-- Regras de tratamento: docs/premissas.md, itens 12 a 18.
CREATE OR REPLACE TABLE metrics.pares AS
SELECT
    date,
    terminal,
    horizonte,
    produtividade_media                        AS previsto,
    produtividade_real                         AS realizado,
    produtividade_media - produtividade_real   AS erro,          -- > 0: previu acima do realizado
    abs(produtividade_media - produtividade_real) AS erro_abs,
    CASE
        WHEN produtividade_media IS NULL AND produtividade_real IS NULL THEN 'sem_previsao_e_realizado'
        WHEN produtividade_media IS NULL THEN 'sem_previsao'
        WHEN produtividade_real  IS NULL THEN 'sem_realizado'
        WHEN produtividade_real  < 0     THEN 'realizado_negativo'
        ELSE 'valido'
    END                                        AS status,
    produtividade_real = 0                     AS realizado_zero
FROM core.base_consolidada;
