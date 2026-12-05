-- O modelo ganha de uma previsão ingênua? Compara o WAPE do modelo com duas referências simples,
-- calculadas só com o que já se sabia no dia da emissão (data-alvo − horizonte):
--   * media7:  média do realizado do terminal nos 7 dias anteriores à emissão;
--   * media28: média do realizado do terminal nos 28 dias anteriores à emissão.
-- Premissa: o realizado de D-1 já está disponível no dia da emissão. Realizados negativos ficam fora,
-- como na acurácia. A comparação usa só os pares em que as duas referências existem.
CREATE OR REPLACE TABLE analysis.baseline_pares AS
WITH real AS (
    SELECT terminal, date, avg(realizado) AS realizado
    FROM metrics.pares WHERE realizado IS NOT NULL AND realizado >= 0
    GROUP BY ALL
)
SELECT p.date, p.terminal, p.horizonte, p.realizado, p.erro_abs,
       (SELECT avg(r.realizado) FROM real r WHERE r.terminal = p.terminal
          AND r.date BETWEEN p.date - p.horizonte - 7 AND p.date - p.horizonte - 1) AS media7,
       (SELECT avg(r.realizado) FROM real r WHERE r.terminal = p.terminal
          AND r.date BETWEEN p.date - p.horizonte - 28 AND p.date - p.horizonte - 1) AS media28
FROM metrics.pares p
WHERE p.status = 'valido';

CREATE OR REPLACE TABLE analysis.baseline_comparacao AS
WITH b AS (SELECT * FROM analysis.baseline_pares WHERE media7 IS NOT NULL AND media28 IS NOT NULL),
agrupado AS (
    SELECT 'geral' AS recorte, 'geral' AS faixa, 0 AS ordem, * EXCLUDE (date, terminal, horizonte) FROM b
    UNION ALL
    SELECT 'mes', strftime(date, '%Y-%m'), CAST(strftime(date, '%Y%m') AS INTEGER),
           * EXCLUDE (date, terminal, horizonte) FROM b
    UNION ALL
    SELECT 'horizonte', 'D' || horizonte, horizonte, * EXCLUDE (date, terminal, horizonte) FROM b
)
SELECT recorte, faixa, ordem, count(*) AS n,
       sum(erro_abs) / nullif(sum(realizado), 0) AS wape_modelo,
       sum(abs(media7 - realizado)) / nullif(sum(realizado), 0) AS wape_media7,
       sum(abs(media28 - realizado)) / nullif(sum(realizado), 0) AS wape_media28
FROM agrupado
GROUP BY ALL
ORDER BY recorte, ordem;
