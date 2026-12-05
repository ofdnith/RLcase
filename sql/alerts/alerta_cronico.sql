-- Segunda regra de alerta: erro crônico.
--
-- A regra de degradação (alerta_degradacao.sql) compara o terminal com ele mesmo: só dispara quando
-- ele PIORA. Um terminal que sempre erra muito (ex.: T09) nunca piora em relação à própria base e
-- por isso nunca entra nela. Esta regra cobre esse caso comparando o terminal com o modelo como um todo.
--
-- Para cada terminal e dia D, na mesma janela recente de 14 dias da degradação, o dia está em
-- "erro crônico" quando há amostra mínima (>= 30 pares) e pelo menos UM dos motivos vale:
--   * erro alto:        WAPE recente >= 1,5 × WAPE geral do modelo (todos os terminais, pares até D);
--   * viés persistente: |viés % recente| >= 10% E a previsão ficou do mesmo lado do realizado
--                       (sempre acima ou sempre abaixo) em >= 70% dos dias com par na janela.
-- Se o terminal já está em alerta de degradação no dia, vale a degradação (um status por terminal).
--
-- Todos os parâmetros (desta regra e da degradação) são valores iniciais, a calibrar com a área de
-- negócio. Ficam em alerts.parametros, criada em alerta_degradacao.sql.
CREATE OR REPLACE TABLE alerts.cronico_diario AS
WITH p AS (SELECT * FROM alerts.parametros),
diario AS (
    SELECT terminal, date, count(*) AS n, sum(erro_abs) AS soma_abs, sum(realizado) AS soma_real,
           sum(erro) AS soma_erro
    FROM metrics.pares WHERE status = 'valido'
    GROUP BY ALL
),
geral AS (  -- WAPE geral acumulado até cada dia (sem olhar o futuro)
    SELECT date,
           sum(sum(erro_abs)) OVER (ORDER BY date) / nullif(sum(sum(realizado)) OVER (ORDER BY date), 0)
               AS wape_geral
    FROM metrics.pares WHERE status = 'valido'
    GROUP BY date
),
lado AS (  -- dias da janela recente em que o erro do dia tem o mesmo sinal do viés da janela
    SELECT w.terminal, w.date,
           count(d.date) AS dias_com_par,
           count(d.date) FILTER (WHERE sign(d.soma_erro) = sign(w.vies_pct_recente)
                                   AND w.vies_pct_recente <> 0) AS dias_mesmo_lado
    FROM alerts.wape_diario w
    LEFT JOIN diario d ON d.terminal = w.terminal AND d.date BETWEEN w.date - 13 AND w.date
    GROUP BY ALL
),
avaliado AS (
    SELECT w.terminal, w.date, w.n_recente, w.wape_recente, w.vies_pct_recente,
           g.wape_geral,
           l.dias_com_par, l.dias_mesmo_lado,
           l.dias_mesmo_lado / nullif(l.dias_com_par, 0) AS pct_dias_mesmo_lado,
           w.em_alerta AS em_degradacao,
           (w.n_recente >= p.min_pares_recente
            AND w.wape_recente >= p.fator_cronico * g.wape_geral) IS TRUE AS erro_alto,
           (w.n_recente >= p.min_pares_recente
            AND abs(w.vies_pct_recente) >= p.vies_cronico_min
            AND l.dias_mesmo_lado / nullif(l.dias_com_par, 0) >= p.pct_dias_mesmo_lado_min) IS TRUE
               AS vies_persistente
    FROM alerts.wape_diario w
    CROSS JOIN p
    JOIN lado l USING (terminal, date)
    LEFT JOIN geral g USING (date)
)
SELECT *,
       ((erro_alto OR vies_persistente) AND NOT em_degradacao) AS em_alerta_cronico,
       CASE WHEN erro_alto AND vies_persistente THEN 'erro alto e viés persistente'
            WHEN erro_alto THEN 'erro alto'
            WHEN vies_persistente THEN 'viés persistente' END AS motivo
FROM avaliado;

CREATE OR REPLACE TABLE alerts.episodios_cronico AS
WITH marcados AS (
    SELECT *, date - CAST(row_number() OVER (PARTITION BY terminal ORDER BY date) AS INTEGER) AS grupo
    FROM alerts.cronico_diario WHERE em_alerta_cronico
)
SELECT terminal, min(date) AS inicio, max(date) AS fim, count(*) AS dias,
       max(wape_recente) AS pior_wape_recente
FROM marcados
GROUP BY terminal, grupo
ORDER BY terminal, inicio;

-- Alertas de erro crônico ativos na data de referência.
CREATE OR REPLACE TABLE alerts.cronicos_ativos AS
WITH ref AS (SELECT max(date) AS data_referencia FROM alerts.wape_diario)
SELECT e.terminal,
       e.inicio AS em_alerta_desde,
       ref.data_referencia,
       e.dias,
       CASE WHEN e.dias >= p.dias_para_confirmar THEN 'confirmado' ELSE 'novo' END AS situacao,
       c.motivo,
       c.wape_recente, c.wape_geral, c.vies_pct_recente, c.pct_dias_mesmo_lado, c.n_recente
FROM alerts.episodios_cronico e
CROSS JOIN alerts.parametros p
JOIN ref ON e.fim = ref.data_referencia
JOIN alerts.cronico_diario c ON c.terminal = e.terminal AND c.date = ref.data_referencia
ORDER BY c.wape_recente DESC;
