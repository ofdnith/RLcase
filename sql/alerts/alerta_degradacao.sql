-- Regra de alerta: terminais cuja previsão piorou de forma relevante numa janela recente.
--
-- Para cada terminal e cada dia D (por data-alvo), comparamos:
--   * janela recente:  pares válidos com data-alvo em [D-13, D]   (14 dias)
--   * linha de base:   pares válidos com data-alvo em [D-73, D-14] (60 dias anteriores)
-- usando o WAPE (soma |erro| / soma realizado) de cada janela, com todos os horizontes juntos.
--
-- O dia D está "em alerta" quando TODAS as condições valem:
--   1. amostra mínima: >= 30 pares na janela recente e >= 60 na linha de base (evita alerta por ruído);
--   2. piora relativa: WAPE recente >= 1,5 × WAPE da linha de base;
--   3. piora absoluta: WAPE recente - WAPE base >= 10 pontos percentuais
--      (sem isso, um terminal muito preciso dispararia com uma piora pequena em termos absolutos).
--
-- "Desde quando": início da sequência contínua de dias em alerta que chega à data de referência
-- (a última data-alvo com realizado). Um alerta com menos de 3 dias seguidos é marcado como "novo"
-- (pode ser oscilação); a partir de 3 dias, "confirmado". Os parâmetros ficam em alerts.parametros.
--
-- Todos os parâmetros abaixo (desta regra e da de erro crônico, em alerta_cronico.sql) são VALORES
-- INICIAIS, escolhidos para os dados do case. Em produção eles precisam ser calibrados com a área de
-- negócio (quanto de piora justifica uma ação, quantos alarmes por semana a operação aceita).
-- As janelas (14 e 60 dias) estão fixas nos frames das janelas SQL; os demais são lidos daqui.
CREATE OR REPLACE TABLE alerts.parametros AS
SELECT 14 AS janela_recente_dias, 60 AS janela_base_dias, 30 AS min_pares_recente, 60 AS min_pares_base,
       1.5 AS fator_piora, 0.10 AS piora_minima_pp, 3 AS dias_para_confirmar,
       -- erro crônico
       1.5 AS fator_cronico, 0.10 AS vies_cronico_min, 0.70 AS pct_dias_mesmo_lado_min;

CREATE OR REPLACE TABLE alerts.wape_diario AS
WITH p AS (SELECT * FROM alerts.parametros),
diario AS (  -- agregados por terminal e data-alvo
    SELECT terminal, date, count(*) AS n, sum(erro_abs) AS soma_abs, sum(realizado) AS soma_real,
           sum(erro) AS soma_erro
    FROM metrics.pares WHERE status = 'valido'
    GROUP BY ALL
),
calendario AS (  -- todos os dias de cada terminal, para as janelas serem por calendário e não por linhas
    SELECT t.terminal, d.date
    FROM (SELECT terminal, min(date) AS ini FROM diario GROUP BY 1) t,
         (SELECT min(date) AS ini, max(date) AS fim FROM diario) lim,
         generate_series(lim.ini, lim.fim, INTERVAL 1 DAY) AS d(date)
    WHERE d.date >= t.ini
),
denso AS (
    SELECT c.terminal, c.date::DATE AS date,
           coalesce(d.n, 0) AS n, coalesce(d.soma_abs, 0) AS soma_abs, coalesce(d.soma_real, 0) AS soma_real,
           coalesce(d.soma_erro, 0) AS soma_erro
    FROM calendario c LEFT JOIN diario d ON d.terminal = c.terminal AND d.date = c.date::DATE
),
janelas AS (
    SELECT terminal, date,
        sum(n)         OVER w_rec  AS n_recente,
        sum(soma_abs)  OVER w_rec  AS abs_recente,
        sum(soma_real) OVER w_rec  AS real_recente,
        sum(soma_erro) OVER w_rec  AS erro_recente,
        sum(n)         OVER w_base AS n_base,
        sum(soma_abs)  OVER w_base AS abs_base,
        sum(soma_real) OVER w_base AS real_base
    FROM denso
    WINDOW w_rec  AS (PARTITION BY terminal ORDER BY date ROWS BETWEEN 13 PRECEDING AND CURRENT ROW),
           w_base AS (PARTITION BY terminal ORDER BY date ROWS BETWEEN 73 PRECEDING AND 14 PRECEDING)
)
SELECT
    j.terminal, j.date,
    j.n_recente, j.abs_recente / nullif(j.real_recente, 0) AS wape_recente,
    j.erro_recente / nullif(j.real_recente, 0) AS vies_pct_recente,
    coalesce(j.n_base, 0) AS n_base, j.abs_base / nullif(j.real_base, 0) AS wape_base,
    (j.n_recente >= p.min_pares_recente AND coalesce(j.n_base, 0) >= p.min_pares_base
     AND j.abs_recente / nullif(j.real_recente, 0) >= p.fator_piora * (j.abs_base / nullif(j.real_base, 0))
     AND j.abs_recente / nullif(j.real_recente, 0) - j.abs_base / nullif(j.real_base, 0) >= p.piora_minima_pp
    ) IS TRUE AS em_alerta
FROM janelas j, p;

-- Episódios de alerta: sequências contínuas de dias em alerta (para histórico e "desde quando").
CREATE OR REPLACE TABLE alerts.episodios AS
WITH marcados AS (
    SELECT *, date - CAST(row_number() OVER (PARTITION BY terminal ORDER BY date) AS INTEGER) AS grupo
    FROM alerts.wape_diario WHERE em_alerta
)
SELECT terminal,
       min(date) AS inicio,
       max(date) AS fim,
       count(*)  AS dias,
       arg_min(wape_base, date)    AS wape_base_no_inicio,
       max(wape_recente)           AS pior_wape_recente
FROM marcados
GROUP BY terminal, grupo
ORDER BY terminal, inicio;

-- Alertas ativos na data de referência (última data-alvo com par válido).
CREATE OR REPLACE TABLE alerts.ativos AS
WITH ref AS (SELECT max(date) AS data_referencia FROM alerts.wape_diario)
SELECT e.terminal,
       e.inicio AS em_alerta_desde,
       ref.data_referencia,
       e.dias,
       CASE WHEN e.dias >= p.dias_para_confirmar THEN 'confirmado' ELSE 'novo' END AS situacao,
       w.wape_base, w.wape_recente,
       w.wape_recente - w.wape_base AS piora_pp,
       w.vies_pct_recente,  -- > 0: previsão acima do realizado (superestimando)
       w.n_recente, w.n_base
FROM alerts.episodios e
CROSS JOIN alerts.parametros p
JOIN ref ON e.fim = ref.data_referencia
JOIN alerts.wape_diario w ON w.terminal = e.terminal AND w.date = ref.data_referencia
ORDER BY piora_pp DESC;
