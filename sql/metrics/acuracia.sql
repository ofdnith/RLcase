-- Métricas de acurácia, só com pares válidos (status = 'valido').
--  * WAPE  = soma |erro| / soma realizado: erro relativo ponderado pelo volume. Métrica principal:
--            é um % fácil de comunicar e, ao contrário do MAPE, não explode com realizado = 0.
--  * MAE   = média |erro|, na unidade da produtividade.
--  * viés  = média do erro (previsto - realizado): > 0 superestima, < 0 subestima.
--  * viés % = soma erro / soma realizado: o viés em proporção do volume.
--  * RMSE  = raiz da média do erro²: pesa mais os erros grandes (apoio).
--  * amostra_suficiente: n >= 30 pares. Abaixo disso a métrica é mostrada, mas não entra em ranking/alerta.

CREATE OR REPLACE VIEW metrics.validos AS
SELECT * FROM metrics.pares WHERE status = 'valido';

CREATE OR REPLACE TABLE metrics.acuracia_geral AS
SELECT count(*) AS n,
       sum(erro_abs) / sum(realizado) AS wape,
       avg(erro_abs) AS mae,
       avg(erro) AS vies,
       sum(erro) / sum(realizado) AS vies_pct,
       sqrt(avg(erro * erro)) AS rmse
FROM metrics.validos;

CREATE OR REPLACE TABLE metrics.acuracia_horizonte AS
SELECT horizonte,
       count(*) AS n,
       sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
       avg(erro_abs) AS mae,
       avg(erro) AS vies,
       sum(erro) / nullif(sum(realizado), 0) AS vies_pct,
       sqrt(avg(erro * erro)) AS rmse
FROM metrics.validos
GROUP BY horizonte
ORDER BY horizonte;

CREATE OR REPLACE TABLE metrics.acuracia_terminal AS
SELECT terminal,
       count(*) AS n,
       sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
       avg(erro_abs) AS mae,
       avg(erro) AS vies,
       sum(erro) / nullif(sum(realizado), 0) AS vies_pct,
       sqrt(avg(erro * erro)) AS rmse,
       count(*) >= 30 AS amostra_suficiente
FROM metrics.validos
GROUP BY terminal
ORDER BY terminal;

CREATE OR REPLACE TABLE metrics.acuracia_terminal_horizonte AS
SELECT terminal,
       horizonte,
       count(*) AS n,
       sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
       avg(erro_abs) AS mae,
       avg(erro) AS vies,
       sum(erro) / nullif(sum(realizado), 0) AS vies_pct,
       sqrt(avg(erro * erro)) AS rmse,
       count(*) >= 30 AS amostra_suficiente
FROM metrics.validos
GROUP BY terminal, horizonte
ORDER BY terminal, horizonte;

-- Cobertura: quanto da base pôde ser avaliado, por terminal.
CREATE OR REPLACE TABLE metrics.cobertura_terminal AS
SELECT terminal,
       count(*) AS linhas,
       count(*) FILTER (WHERE status = 'valido')              AS validos,
       count(*) FILTER (WHERE status = 'sem_previsao')        AS sem_previsao,
       count(*) FILTER (WHERE status = 'sem_realizado')       AS sem_realizado,
       count(*) FILTER (WHERE status = 'realizado_negativo')  AS realizado_negativo,
       count(*) FILTER (WHERE status = 'valido' AND realizado_zero) AS realizado_zero
FROM metrics.pares
GROUP BY terminal
ORDER BY terminal;
