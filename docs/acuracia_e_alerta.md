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
Os parâmetros ficam em `alerts.parametros`.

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

## Segundo alerta: erro crônico

A regra acima compara o terminal com o próprio histórico, então um terminal que **sempre** erra muito nunca
dispara (o T09 tem WAPE de 41% e viés de +21% desde o início). Para esse caso há uma segunda regra
(`sql/alerts/alerta_cronico.sql`), na mesma janela de 14 dias e com o mesmo mínimo de 30 pares:

* **erro alto**: WAPE dos 14 dias ≥ **1,5×** o WAPE geral do modelo (todos os terminais, pares até o dia D;
  hoje 22,5%, então o corte fica perto de 34%);
* **viés persistente**: |viés %| dos 14 dias ≥ **10%** e a previsão ficou do mesmo lado do realizado em
  **≥ 70%** dos dias com par.

Basta um dos dois. Se o terminal já está em alerta de degradação, vale a degradação (um status por
terminal). No app, o erro crônico tem cor própria (roxo), separada do laranja da degradação.

| Terminal | Erro crônico desde | Motivo | WAPE 14 dias | Viés % 14 dias |
|---|---|---|---|---|
| **T09** | 11/01/2026 | erro alto | 95% | +39% |
| T19 | 07/01/2026 | viés persistente (79% dos dias abaixo) | 25% | −12% |
| T01 | 13/01/2026 | erro alto | 40% | +5% |

## Sensibilidade dos limites da degradação

`alerts.sensibilidade` (SQL em `sql/alerts/sensibilidade.sql`, CSV em `output/alertas/sensibilidade.csv`) roda a
regra de degradação no histórico inteiro com 9 combinações de limites, mantendo as janelas e as amostras mínimas.
No período avaliável (08/08/2025 a 13/01/2026, 12 terminais com amostra suficiente):

| Fator | Piora mínima | Episódios (confirmados) | Terminais que alertaram | Dias em alerta | T21 desde | T23 desde |
|---|---|---|---|---|---|---|
| 1,3× | 5 p.p. | 53 (27) | 12 | 371 | 11/12 | 01/01 |
| 1,3× | 10 p.p. | 42 (24) | 12 | 281 | 18/12 | 02/01 |
| 1,3× | 15 p.p. | 32 (16) | 11 | 172 | 26/12 | 03/01 |
| 1,5× | 5 p.p. | 40 (25) | 12 | 282 | 18/12 | 02/01 |
| **1,5×** | **10 p.p.** | **35 (23)** | **12** | **251** | **18/12** | **02/01** |
| 1,5× | 15 p.p. | 31 (16) | 11 | 170 | 26/12 | 03/01 |
| 2× | 5 p.p. | 22 (14) | 10 | 138 | 26/12 | 03/01 |
| 2× | 10 p.p. | 22 (14) | 10 | 138 | 26/12 | 03/01 |
| 2× | 15 p.p. | 21 (11) | 9 | 125 | 26/12 | 03/01 |

Como ler:

- **1,5× com 10 p.p. (a regra atual) é a combinação com menos alarme que ainda pega os dois casos reais no
  mesmo dia.** O T21 entra em 18/12 e o T23 em 02/01, um dia depois de o realizado começar a cair (3,8 em 01/01
  e zero a partir de 03/01). As outras combinações que pegam nessas datas geram cerca de 12% mais dias em alerta
  (281 e 282 contra 251).
- **Afrouxar para 1,3× e 5 p.p. antecipa o T21 em 7 dias (11/12)**, ao custo de 48% mais dias em alerta (371) e
  53 episódios, muitos de 1 ou 2 dias.
- **Endurecer para 2× atrasa o T21 em 8 dias (26/12)** e corta o volume pela metade.
- Com a regra atual, são 23 episódios confirmados em cerca de 5 meses: perto de **um por semana** para a
  operação olhar.

Essa tabela é o ponto de partida da conversa com o negócio: quanto vale pegar uma degradação uma semana antes,
contra quantos alarmes a mais a operação aceita tratar.

A regra soma os horizontes D0 a D7 na mesma janela. Isso dá mais amostra por terminal (até 8 pares por dia) e o
erro varia pouco entre horizontes depois do D1. Se o negócio usar mais um horizonte específico, a mesma regra
roda filtrando por ele.

## Parâmetros são valores iniciais

**Todos** os parâmetros das duas regras são valores iniciais, escolhidos olhando os dados do case: 14 e 60
dias, 1,5× e 10 p.p., 30 e 60 pares, 3 dias para confirmar, 1,5× o WAPE geral, 10% de viés e 70% dos dias.
Em produção eles precisam passar pela área de negócio, que sabe quanto erro justifica uma ação e quantos
alarmes por semana a operação consegue tratar. Por isso ficam numa tabela (`alerts.parametros`) e não
espalhados no código: calibrar é mudar uma linha e reprocessar.

Atenção: a última data-alvo (13/01) tem 53% dos realizados iguais a zero, o que sugere realizado incompleto no
corte dos dados. Isso infla o erro dos dias mais recentes. Os alertas "novos" devem ser confirmados no
próximo lote. Os dois "confirmados" se sustentam mesmo excluindo 13/01 (T23: 13% → 139%; T21: 21% → 92%).
