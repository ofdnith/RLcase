# Acurácia da previsão e regra de alerta

Números da execução sobre os dados do case (base consolidada, 13.749 pares válidos). Os arquivos completos
ficam em `output/acuracia/` e `output/alertas/`. O teste `test_alertas_ativos_nos_dados_do_case` trava
estes resultados para detectar mudanças não intencionais.

## Métricas escolhidas

| Métrica | Fórmula | Para que serve |
|---|---|---|
| **WAPE** (principal) | Σ\|previsto − realizado\| / Σ realizado | Erro em % do volume. Fácil de comunicar e, ao contrário do MAPE, não explode com realizado = 0 (378 casos válidos). |
| MAE | média \|erro\| | Erro na unidade de produtividade. |
| Viés e viés % | média do erro; Σ erro / Σ realizado | Direção do erro: > 0 superestima, < 0 subestima. Um modelo pode ter WAPE ok e viés sistemático. |
| RMSE | √ média erro² | Pesa erros grandes (apoio). |

Dados problemáticos: ver `docs/premissas.md`, itens 12 a 18 (negativos fora, zeros com previsão ficam, nulos fora e contados como cobertura).

## Resultado geral

**WAPE 22,5%**, MAE 1,92, viés +0,07 (+0,8% do volume): sem viés relevante no agregado.

## Por horizonte

| Horizonte | Pares | WAPE | MAE | Viés % | RMSE |
|---|---|---|---|---|---|
| 0 | 1.738 | 19,5% | 1,68 | −1,3% | 2,36 |
| 1 | 1.734 | 22,2% | 1,89 | +0,3% | 2,68 |
| 2 | 1.718 | 22,9% | 1,94 | +1,2% | 2,74 |
| 3 | 1.720 | 23,3% | 1,98 | +1,1% | 2,76 |
| 4 | 1.711 | 22,8% | 1,94 | +1,2% | 2,73 |
| 5 | 1.707 | 22,9% | 1,95 | +1,2% | 2,74 |
| 6 | 1.710 | 23,2% | 1,98 | +1,5% | 2,79 |
| 7 | 1.711 | 23,5% | 2,01 | +1,4% | 2,83 |

Leitura: o erro sobe do D0 para o D1 (19,5% → 22,2%) e depois praticamente estabiliza. A partir do D1,
a previsão passa a superestimar levemente. Ganhar antecedência além de 1 dia custa pouco em acurácia.

## Por terminal (só os 23 com ≥ 30 pares)

Piores: **T09 (40,9%, viés +21,4%: superestima muito)**, T15 (33,5%), T13 (29,6%), T01 (27,7%).
Melhores: T12 (10,9%), T11 (14,4%), T17 (17,6%). Os 16 terminais com menos de 30 pares têm métricas
calculadas em `output/acuracia/por_terminal.csv`, mas ficam fora de ranking e alerta.

## Regra de alerta

Para cada terminal e dia D (data-alvo), compara o **WAPE dos últimos 14 dias** com o **WAPE dos 60 dias
anteriores** (todos os horizontes). Alerta quando:

1. há amostra mínima: ≥ 30 pares na janela recente e ≥ 60 na base;
2. o erro recente é **≥ 1,5×** o da base;
3. e piorou **≥ 10 p.p.** em termos absolutos (evita alarme em terminal muito preciso com piora pequena).

"Desde quando" = início da sequência contínua de dias em alerta até a data de referência (13/01/2026).
Com menos de 3 dias seguidos, o alerta é **novo** (pode ser oscilação); a partir de 3, **confirmado**.
Os parâmetros ficam em `alerts.parametros` e são fáceis de calibrar com a operação.

Por que assim: janela por calendário (não por número de linhas), comparação com o próprio histórico do
terminal (cada um tem um nível de erro "normal") e WAPE por volume (dias de baixa produtividade não
dominam). É SQL puro, então roda igual no DuckDB local e no Postgres/Athena.

## Terminais apontados (data de referência 13/01/2026)

| Terminal | Em alerta desde | Situação | WAPE base → recente | Viés % recente | O que os dados mostram |
|---|---|---|---|---|---|
| **T23** | 02/01/2026 | confirmado | 13% → 203% | +195% | Realizado caiu a **zero desde 03/01** e a previsão seguiu em ~6: parada não capturada pelo modelo (ou falha na medição). |
| **T21** | 18/12/2025 | confirmado | 22% → 103% | +103% | Realizado caiu de ~12 para ~5 e a previsão seguiu em ~11–12: **superestimação sistemática** há quase 4 semanas. |
| T03 | 12/01/2026 | novo | 16% → 75% | +62% | Piora nos 2 últimos dias. |
| T05 | 12/01/2026 | novo | 18% → 58% | +5% | Piora nos 2 últimos dias. |
| T17 | 12/01/2026 | novo | 25% → 59% | −2% | Piora nos 2 últimos dias. |

Atenção: a última data-alvo (13/01) tem 53% dos realizados iguais a zero, o que sugere realizado incompleto no
corte dos dados. Isso infla o erro dos dias mais recentes. Os alertas "novos" devem ser confirmados no
próximo lote. Os dois "confirmados" se sustentam mesmo excluindo 13/01 (T23: 13% → 139%; T21: 21% → 92%).
