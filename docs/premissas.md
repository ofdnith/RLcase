# Premissas e decisões

O enunciado pede: "se algo estiver ambíguo, decida, registre a premissa e siga". Este arquivo registra cada decisão.

## Reconstrução da base

| # | Tema | Decisão | Por quê |
|---|------|---------|---------|
| 1 | Linhas da base | A previsão define as linhas (15.647). As outras 5 fontes entram por `LEFT JOIN` na chave `date × terminal × horizonte × run_id`. | O enunciado diz que a falta de informação vira nulo e não exclui a linha. A previsão tem exatamente as 15.647 linhas esperadas. |
| 2 | Fuso do realizado | `ingestion_ts` do realizado está em UTC e o do controle em Brasília. Convertemos o controle para UTC com `America/Sao_Paulo` (ICU) e casamos os dois. | 13h UTC = 10h Brasília (run_01) e 15h UTC = 12h (run_02). Usar o fuso nomeado em vez de "-3h" fixo continua correto se houver horário de verão no futuro. |
| 3 | Data-alvo do realizado | `epoch_ms` interpretado em UTC e convertido para `DATE`. | Todos os valores caem exatamente à meia-noite UTC. |
| 4 | Horizonte do realizado | `horizonte = data-alvo − data_emissao_previsao`. | O realizado não traz horizonte. A diferença fica sempre entre 0 e 7, como na previsão. |
| 5 | Duplicatas da fila | `SELECT DISTINCT` antes do pivot (812 linhas repetidas idênticas). | São cópias exatas, e não versões conflitantes. Uma checagem bloqueante garante que a chave fica única depois disso. |
| 6 | Indicadores | Lidos como texto, com vírgula decimal trocada por ponto e data `dd/mm/aaaa` convertida explicitamente. | Evita a inferência automática de tipos errar em silêncio. A partição `ano=/mes=` é conferida contra a data (aviso). |
| 7 | Chuva ausente | Referência ausente (por exemplo, 84 linhas sem D-1) vira nulo, e não 0. | Ausência de medição é diferente de "não choveu". |
| 8 | `data_previsao` | Igual a `date`, como diz o enunciado. | Seguimos a especificação, mesmo que o nome sugira a data de emissão. A data de emissão pode ser obtida por `date − horizonte`. |
| 9 | `ingestion_ts` / `source` | Vêm do controle de execuções, pelo `run_id`, em horário de Brasília. | Igual à amostra oficial. |

## Consolidação (versão vigente)

| # | Decisão | Por quê |
|---|---------|---------|
| 10 | Para cada `date × terminal × horizonte`, vale a linha da execução com **maior `ingestion_ts`**. Desempate por `run_id`. | Um reprocessamento substitui a versão anterior. Resultado: 14.857 linhas (as 886 do run_02 substituem as do run_01). |
| 11 | A linha inteira vem da mesma execução, sem completar campos nulos com a execução anterior. | Misturar execuções criaria um registro que nunca existiu. Se o reprocessamento trouxe nulo, esse é o dado vigente. |

## Qualidade de dados no pipeline

- **Bloqueia:** chave duplicada em qualquer fonte, realizado sem terminal no de-para ou sem execução correspondente, horizonte fora de 0..7, base com número de linhas diferente da previsão.
- **Só avisa:** previsões nulas (892), realizados negativos (16), partição de mês divergente da data, linhas de contexto sem previsão correspondente.

## Tratamento de dados problemáticos (decidido a partir do relatório de qualidade)

O pipeline gera `output/qualidade/relatorio_qualidade.md`. Os números abaixo vêm dele (base consolidada).

| # | Situação | Quantidade | Tratamento na acurácia | Por quê |
|---|----------|-----------|------------------------|---------|
| 12 | Previsão nula | 633 com realizado | Fora da conta; reportado como falta de cobertura | Não há previsão para avaliar. |
| 13 | Realizado nulo | 243 com previsão | Fora da conta; reportado como falta de cobertura | Não há verdade para comparar. |
| 14 | Realizado negativo | 15, todos no T21 | Fora da conta (inválido) e sinalizado | Produtividade não pode ser negativa. O módulo é parecido com a média do T21, o que sugere sinal invertido na origem, mas corrigir o sinal seria inventar dado. Vai como risco no Bloco 3. |
| 15 | Realizado = 0 em dia sem operação | 268 | Já ficam fora, porque a previsão também é nula | Dia sem operação: o modelo não previu, e não há o que avaliar. |
| 16 | Realizado = 0 com previsão | 378 | **Fica na conta** e é sinalizado | Pode ser parada real não prevista, que é exatamente o tipo de erro que a operação quer enxergar. O WAPE não quebra com zero; o MAPE quebraria (por isso não usamos MAPE). |
| 17 | Terminal com poucos pares | 16 terminais com menos de 30 | Métricas calculadas e mostradas, mas sem ranking nem alerta abaixo do mínimo | Com 1 a 30 pontos, o erro é ruído. |
| 18 | Realizado diferente entre horizontes para o mesmo dia × terminal | 1.913 combinações | Cada previsão é comparada com o realizado da sua própria linha | O realizado da fonte vem atrelado à previsão emitida (chave inclui a data de emissão). |

## Carga incremental e reprocessamento

| # | Decisão | Por quê |
|---|---------|---------|
| 19 | A camada raw só acrescenta. Um arquivo é identificado pelo hash do conteúdo e nunca é carregado duas vezes. | Reentrega do mesmo arquivo (comum em integrações) não pode duplicar dados. Guardar todas as versões permite auditoria e reprocessar sem depender da origem. |
| 20 | Mesma chave da mesma execução chegando de novo, em outro arquivo: vale a carga mais recente. | É uma correção da origem. Dentro de um mesmo arquivo, valores conflitantes para a mesma chave bloqueiam o pipeline, porque não há como saber qual vale. |
| 21 | Realizado cuja execução ou terminal ainda não está no controle fica "pendente" (aviso, não bloqueio). | As fontes chegam em horários diferentes. Quando o controle chega, a staging é recalculada e as chaves passam a casar. |
| 22 | Core atualizado por `MERGE` só nas chaves afetadas pelo lote. Se o controle (execuções ou de-para) mudar, recalcula tudo. | Recalcular só o que mudou é o que escala em produção. Uma mudança no controle pode afetar qualquer linha. |
| 23 | Staging recalculada inteira a partir da raw a cada lote. | Com este volume é instantâneo, e garante que pendências antigas sejam resolvidas. Em produção, seria particionada por data (ver arquitetura). |

## Acurácia e alerta

| # | Decisão | Por quê |
|---|---------|---------|
| 24 | WAPE como métrica principal, com MAE, viés e RMSE de apoio. Sem MAPE. | Ver `docs/acuracia_e_alerta.md`. O MAPE é indefinido com realizado = 0. |
| 25 | Acurácia medida na base **consolidada** (versão vigente). | É a previsão que valeu para a operação; versões substituídas não devem pesar. |
| 26 | Alerta: WAPE de 14 dias vs. 60 dias anteriores, ≥ 1,5× e ≥ 10 p.p., com amostra mínima de 30 e 60 pares. | Compara cada terminal com o seu próprio normal. Os limites são parâmetros (`alerts.parametros`) a calibrar com a operação. |
| 28 | Segundo alerta, de **erro crônico**: com ≥ 30 pares em 14 dias, WAPE recente ≥ 1,5× o WAPE geral do modelo, **ou** \|viés\| ≥ 10% com a previsão do mesmo lado do realizado em ≥ 70% dos dias. Não marca quem já está em degradação. | A degradação compara o terminal com ele mesmo e não pega quem sempre erra muito (ex.: T09). O WAPE geral é acumulado até cada dia, sem olhar o futuro. |
| 29 | **Todos** os parâmetros dos dois alertas (14/60 dias, 1,5×, 10 p.p., 30/60 pares, 3 dias para confirmar, 1,5× o WAPE geral, 10% de viés, 70% dos dias) são **valores iniciais**. | Foram escolhidos olhando os dados do case. Em produção precisam ser calibrados com a área de negócio: quanto erro justifica uma ação e quantos alarmes por semana a operação aceita tratar. A tabela `alerts.sensibilidade` mostra o efeito de 9 combinações de limites no histórico, como ponto de partida. |
| 27 | A última data-alvo (13/01/2026, 53% de realizado = 0) **não** é excluída, mas é sinalizada. | Excluir dados por suspeita esconderia uma possível parada real. Os alertas com menos de 3 dias ficam como "novos". |
