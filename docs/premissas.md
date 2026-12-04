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
