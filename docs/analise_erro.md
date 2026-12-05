# O que explica o erro da previsão

Três camadas, da mais simples à mais sofisticada:

1. **Cortes em SQL** (rodam no pipeline, sem dependências extras): `analysis.erro_por_fator` traz WAPE, viés e MAE por faixa de cada fator, `analysis.amplitude_por_fator` mostra quanto o WAPE varia entre as faixas e `analysis.baseline_comparacao` compara o modelo com duas previsões ingênuas (média do realizado dos 7 e dos 28 dias antes da emissão). CSVs em `output/analise/`.
2. **Modelo explicativo** (`python -m analise.explica_erro`): HistGradientBoosting prevendo o erro relativo de cada previsão (limitado a 200%), com **validação temporal** (treina até 30/11/2025, testa em dez/jan) e importância por permutação no teste.
3. **Notebook** (`notebooks/analise_erro.ipynb`, gerado e executado por `python -m analise.gerar_notebook`) com gráficos e conclusões.

Cada fator é marcado como conhecido **antes** do dia (poderia entrar no modelo de previsão) ou só **depois** (explica o erro, mas não pode ser usado para prever): chuva observada D0/D+1, fila, carregamento, índice de descarga D+1 e tempo ocioso são "depois".

```bash
pip install -r requirements-analise.txt
python -m pipeline              # gera o banco e analysis.*
python -m analise.explica_erro  # modelo e gráficos em output/analise/
python -m analise.gerar_notebook
```

## Principais achados

| # | Achado | Evidência |
|---|--------|-----------|
| 1 | **Deriva temporal: o erro disparou em dez/jan, com a previsão passando a superestimar.** | WAPE por mês: 18% em nov → 27% em dez → 49% em jan. Viés: 0% → +10% → +22%. A piora aparece em quase todos os terminais grandes (T21 +45% de viés, T15, T17, T23, T13, T03), então é mudança de regime e não um terminal isolado. Parte de janeiro é inflada pelo realizado provavelmente incompleto de 13/01. |
| 2 | **Paradas e anomalias operacionais explicam a maior parte do erro.** | Tempo ocioso é, de longe, o fator mais importante do modelo com todos os fatores, que reduz o erro em 20% sobre a referência. Nos extremos de ociosidade o erro explode: < 3 h (WAPE 46%, viés +34%) e > 21 h (realizado médio 1,7 contra previsão 5,9). |
| 3 | **Com o que se sabe antes do dia, o erro é quase imprevisível.** | O modelo só com fatores "antes" ganha 1% sobre a referência. Melhorar a previsão pede **dados novos** (paradas programadas, manutenção, programação de navios), não só ajuste do modelo atual. |
| 4 | **Volume baixo erra mais em %.** | WAPE de 33% no quartil de menor produtividade prevista contra 19% no maior; 32% contra 18% por número de descargas. Para terminais pequenos, olhar também o MAE. |
| 5 | **Horizonte importa pouco depois do D1.** | 19,5% no D0, 22,2% no D1 e ~23% do D2 ao D7. |
| 6 | **Chuva, fim de semana e reprocessamento têm efeito pequeno.** | Amplitude de WAPE de 1 a 3 p.p. entre as faixas. |
| 7 | **O modelo não ganha de uma previsão ingênua.** | `analysis.baseline_comparacao`: a média do realizado dos últimos 28 dias antes da emissão tem WAPE de 22,2%, contra 22,5% do modelo (mesmos 13.165 pares). A média de 7 dias fica em 22,6%. O modelo só é melhor no D0 (19,4% contra 20,0%). Em janeiro, a média de 7 dias erra menos (40% contra 47%), porque acompanha a queda mais rápido. |

Esses achados alimentam os riscos e evoluções do Bloco 3.
