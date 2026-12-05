# Bloco 3: riscos e evoluções

Tudo o que está aqui foi medido nos dados do case: acurácia (`docs/acuracia_e_alerta.md`), análise do erro
(`docs/analise_erro.md`) e relatório de qualidade (`output/qualidade/`). A data de referência é 13/01/2026.

## Riscos da previsão atual

### 1. O modelo não ganha de uma conta simples

Uma previsão ingênua, feita só com a **média do realizado dos 28 dias antes da emissão**, tem WAPE de
22,2%, contra 22,5% do modelo nos mesmos 13.165 pares (`analysis.baseline_comparacao`). O modelo só é
melhor no D0 (19,4% contra 20,0%). Em janeiro, a média dos últimos 7 dias erra menos que o modelo (40%
contra 47%), porque acompanha a queda mais rápido.

**Risco:** hoje o modelo não agrega valor sobre uma média móvel e ainda custa para manter. Além disso, quem
usa a previsão acha que ela sabe algo que uma média não sabe.

### 2. Deriva: o erro dobrou nos últimos dois meses, e para cima

O WAPE passou de 18% em novembro para 27% em dezembro e 49% em janeiro. O viés passou de 0% para +10% e
depois +22%: a previsão passou a **superestimar** a produtividade. Isso aparece em quase todos os terminais
grandes, então é mudança de regime e não um caso isolado.

**Risco:** planejar com produtividade superestimada, ou seja, prometer mais do que o terminal entrega. Se a
previsão alimenta escala de equipe, janela de navio ou contrato, o erro vira custo.

### 3. O modelo não enxerga paradas

O T23 tem realizado **zero desde 03/01**, e a previsão seguiu em torno de 6. O T21 caiu de cerca de 12 para
cerca de 5 em meados de dezembro, e a previsão seguiu em 11 a 12 por quase quatro semanas. Na análise, o
tempo ocioso é o fator que mais explica o erro, mas ele só é conhecido depois do dia.

**Risco:** o erro se concentra justamente nos dias em que a operação mais precisa de uma boa previsão
(parada, manutenção, falta de navio).

### 4. Terminais que erram sempre

O T09 tem WAPE de 41% e viés de +21% desde o início da série, e o T19 errou para baixo em 79% dos dias das últimas duas semanas. A
regra de degradação não pega esses casos, porque eles nunca pioram em relação a si mesmos. Por isso
criamos o alerta de erro crônico.

**Risco:** o WAPE geral de 22,5% esconde terminais em que a previsão não serve para decidir nada.

### 5. Metade dos terminais não pode ser avaliada

16 dos 39 terminais têm menos de 30 previsões comparáveis com o realizado. Nas últimas duas semanas, 14 de
23 não têm amostra suficiente para avaliação recente.

**Risco:** não dá para afirmar se a previsão é boa nesses terminais. A ausência de alerta não significa
"está tudo bem".

### 6. Dados de entrada frágeis

- **892 previsões nulas.** A previsão simplesmente não saiu para aquela chave.
- **15 realizados negativos**, todos no T21. Pode ser sinal trocado ou estorno; ficaram fora da métrica.
- **13/01/2026 com 53% de realizados zerados.** Provavelmente o realizado ainda estava incompleto no corte.
  Isso infla o erro dos dias mais recentes e pode gerar alerta falso.
- **O realizado não traz o run_id.** Ele foi ligado à execução pelo horário de ingestão (13h UTC = run_01,
  15h UTC = run_02). Se o horário das execuções mudar, essa ligação quebra sem dar erro.

**Risco:** decisões de tratamento (excluir, corrigir, esperar) mudam o resultado da acurácia e dos alertas,
e hoje dependem de premissas, não de um acordo com quem produz os dados.

### 7. Parâmetros do alerta ainda não foram validados com o negócio

Janelas, limites e amostra mínima foram escolhidos olhando os dados do case. Com outros valores, o número de
alertas muda bastante.

**Risco:** alarme demais (as pessoas param de olhar) ou de menos (a degradação passa despercebida).

## Evoluções sugeridas

Em ordem de impacto por esforço:

| # | Evolução | Por quê | Esforço |
|---|---|---|---|
| 1 | **Adotar a média móvel como referência mínima** e só manter o modelo em terminais e horizontes onde ele ganhe dela | Resolve o risco 1 já, sem modelo novo. Toda versão futura do modelo passa a ser comparada com essa referência. | baixo |
| 2 | **Retreinar com dados recentes e monitorar o viés**, não só o WAPE | Deriva com viés crescente (risco 2). Um retreino periódico, ou disparado pelo alerta, corrige o nível. | baixo |
| 3 | **Calibrar os alertas com a área de negócio** e fechar o ciclo: alerta → ação → resultado | Risco 7. Simular com o histórico quantos alertas cada configuração geraria, e registrar o que foi feito em cada alerta. | baixo |
| 4 | **Contrato de dados com as fontes**: run_id no realizado, fuso explícito, convenção de sinal, horário de entrega | Riscos 6 e 3. Remove a ligação pelo horário e transforma premissas em regras verificáveis. | médio |
| 5 | **Trazer dados conhecidos antes do dia**: paradas programadas, manutenção, programação de navios (line-up) | Risco 3. Com os fatores atuais, o modelo só com dados "antes" ganha 1%. O ganho real está em dados novos. | médio |
| 6 | **Separar "vai operar?" de "quanto vai produzir?"** (modelo em duas etapas) | 690 zeros e paradas (risco 3). Um modelo para a probabilidade de parada e outro para a produtividade quando opera. | médio |
| 7 | **Previsão com intervalo** (por exemplo, P10, P50 e P90), não só um número | Quem planeja precisa saber a incerteza. Terminal com poucos dados ganha intervalo largo, em vez de um número que parece confiável. | médio |
| 8 | **Métrica de negócio**: custo de superestimar contra custo de subestimar | WAPE trata os dois erros igual, mas para a operação eles podem custar diferente. A métrica certa muda o que é "melhor modelo". | médio |
| 9 | **Cobertura para terminais pequenos**: agrupar terminais parecidos ou usar um modelo hierárquico | Risco 5. Metade dos terminais não tem amostra para avaliar nem para treinar sozinha. | alto |

## Resumo para a apresentação

- A previsão hoje empata com uma média móvel e piorou muito nos últimos dois meses, superestimando a
  produtividade.
- O erro vem principalmente de paradas que o modelo não enxerga, e os dados atuais não permitem prevê-las.
- O próximo passo de maior valor não é ajustar o modelo, mas **trazer dados novos** (paradas programadas,
  line-up) e **acordar com o negócio** como medir e quando alertar.
