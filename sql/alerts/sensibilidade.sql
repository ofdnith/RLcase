-- Sensibilidade da regra de degradação: o que mudaria com outros limites, no histórico inteiro.
--
-- Para cada combinação de fator de piora (1,3× / 1,5× / 2×) e piora mínima (5 / 10 / 15 p.p.), mantendo
-- as janelas (14 e 60 dias) e as amostras mínimas de alerts.parametros, conta:
--   * episodios / episodios_confirmados: períodos contínuos em alerta (confirmado = >= 3 dias seguidos);
--   * terminais_com_episodio: quantos terminais entraram em alerta pelo menos uma vez;
--   * dias_em_alerta: soma de terminal × dia em alerta (volume de alarme que a operação teria de olhar);
--   * terminais_ativos: quantos estão em alerta na data de referência;
--   * t21_desde / t23_desde: início do alerta ativo dos dois casos confirmados (mais cedo = pega antes).
-- Serve para mostrar à área de negócio o efeito de cada escolha antes de calibrar.
CREATE OR REPLACE TABLE alerts.sensibilidade AS
WITH grade AS (
    SELECT f.fator_piora, pp.piora_minima_pp
    FROM (VALUES (1.3), (1.5), (2.0)) f(fator_piora), (VALUES (0.05), (0.10), (0.15)) pp(piora_minima_pp)
),
p AS (SELECT min_pares_recente, min_pares_base, dias_para_confirmar,
              fator_piora AS fator_atual, piora_minima_pp AS pp_atual FROM alerts.parametros),
marcado AS (
    SELECT g.fator_piora, g.piora_minima_pp, w.terminal, w.date,
           (w.n_recente >= p.min_pares_recente AND w.n_base >= p.min_pares_base
            AND w.wape_recente >= g.fator_piora * w.wape_base
            AND w.wape_recente - w.wape_base >= g.piora_minima_pp) IS TRUE AS em_alerta
    FROM alerts.wape_diario w CROSS JOIN grade g CROSS JOIN p
),
episodios AS (
    SELECT fator_piora, piora_minima_pp, terminal, min(date) AS inicio, max(date) AS fim, count(*) AS dias
    FROM (SELECT *, date - CAST(row_number() OVER (PARTITION BY fator_piora, piora_minima_pp, terminal
                                                   ORDER BY date) AS INTEGER) AS grupo
          FROM marcado WHERE em_alerta)
    GROUP BY fator_piora, piora_minima_pp, terminal, grupo
),
ref AS (SELECT max(date) AS d FROM alerts.wape_diario)
SELECT g.fator_piora, g.piora_minima_pp,
       count(e.terminal) AS episodios,
       count(e.terminal) FILTER (WHERE e.dias >= p.dias_para_confirmar) AS episodios_confirmados,
       count(DISTINCT e.terminal) AS terminais_com_episodio,
       coalesce(sum(e.dias), 0) AS dias_em_alerta,
       count(e.terminal) FILTER (WHERE e.fim = ref.d) AS terminais_ativos,
       min(e.inicio) FILTER (WHERE e.terminal = 'T21' AND e.fim = ref.d) AS t21_desde,
       min(e.inicio) FILTER (WHERE e.terminal = 'T23' AND e.fim = ref.d) AS t23_desde,
       (g.fator_piora = p.fator_atual AND g.piora_minima_pp = p.pp_atual) AS atual
FROM grade g
CROSS JOIN p CROSS JOIN ref
LEFT JOIN episodios e ON e.fator_piora = g.fator_piora AND e.piora_minima_pp = g.piora_minima_pp
GROUP BY ALL
ORDER BY g.fator_piora, g.piora_minima_pp;
