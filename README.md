# RLcase: produtividade portuária

Case técnico **Dev Fullstack Dados**. Reconstrói uma base analítica a partir de 6 fontes heterogêneas,
consolida a versão vigente das previsões, mede a acurácia, gera alertas e serve os resultados por
uma API e um app web de acompanhamento.

> Status: **etapas 1 a 4 de 6**: reconstrução, consolidação, carga incremental, acurácia, alerta, análise do erro, API e app web. Faltam arquitetura de produção (Bloco 2) e riscos (Bloco 3).

## Pré-requisitos

- Python **3.10+** (o CI testa 3.10 e 3.12)
- A pasta `dados/` recebida com o case. **Ela não é versionada neste repositório.**

## Como executar (Bloco 1, só Python, sem Docker)

```bash
# 1. Coloque a pasta do case na raiz do projeto, ficando assim:
#    dados/dados/previsao/...  e  dados/esperado/amostra_base_reconstruida.csv
#    (ou aponte para outro lugar com: export DATA_DIR=/caminho/para/dados/dados)

# 2. Ambiente isolado + dependências
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 3. Rodar o pipeline (carga completa da pasta de dados)
python -m pipeline --do-zero

# 4. (opcional) Conferir: testes + amostra oficial
pip install -r requirements-dev.txt
pytest -v
```

## App web e API (Opção A, ainda sem Docker)

Depois de rodar o pipeline:

```bash
pip install -r requirements-api.txt
uvicorn api.main:app
```

- **App:** http://localhost:8000 (Monitor de Produtividade: painel, terminal, comparar terminais, dados e qualidade)
- **API:** http://localhost:8000/docs (documentação interativa; todos os endpoints em `/api/...`, só leitura)

O app é uma página própria (HTML, CSS e JavaScript com [ECharts](https://echarts.apache.org/), sem etapa de build) servida pela própria API, e só conversa com a API, nunca com o banco.

![Painel do app](docs/img/app_painel.png)

## Opção B: tudo com Docker

```bash
cp .env.example .env          # ajuste a senha do Postgres
docker compose up --build     # Postgres + pipeline (roda uma vez) + API com o app
```

O pipeline processa no DuckDB e publica as tabelas de consumo no Postgres numa única transação (`python -m pipeline.publicar`); a API passa a ler do Postgres quando `DATABASE_URL` existe. Os dados do case são montados só para leitura e nunca entram na imagem. O CI sobe esse compose com dados sintéticos e confere a API.

## Da raw à base final

![Da camada raw à base final](docs/img/raw_para_base_final.png)

## Carga incremental (cenário real: lotes chegando todo dia)

```bash
python -m pipeline --lote /caminho/do/lote_de_hoje   # mesma estrutura de pastas das fontes, só com o que chegou
python -m pipeline                                    # sem --lote: usa DATA_DIR; arquivos já carregados são ignorados
python -m pipeline --do-zero                          # apaga o banco local e recomeça
```

Um lote pode trazer qualquer subconjunto das fontes (por exemplo, só o realizado de ontem, ou um reprocessamento do run_02).

| Camada | Como fica idempotente |
|---|---|
| `raw` | Só acrescenta. Cada arquivo é identificado pelo hash SHA-256 do conteúdo, e um arquivo já carregado é ignorado (`raw.cargas`). |
| `staging` | Recalculada a partir da raw: tipa, remove duplicatas e, se a mesma chave chegar de novo, fica a carga mais recente. |
| `core` | Só as chaves tocadas pelo lote são recalculadas, via `MERGE` (insere ou atualiza). A consolidada é refeita para as data × terminal × horizonte afetadas. |
| consolidação | A versão vigente vem do `ingestion_ts` da execução, não da ordem de chegada, então lotes fora de ordem dão o mesmo resultado. |

`tests/test_incremental.py` corta os dados reais em 5 lotes (controle; run_01 até 15/10; realizado do run_01; run_01 depois de 15/10; reprocessamento run_02) e prova que **lote a lote = carga completa**, que **lote repetido não muda nada** e que **lotes fora de ordem** (inclusive o realizado antes da previsão e o controle por último) **dão o mesmo resultado**.

## Ordem das etapas e saídas

| Etapa | O que faz | Código | Saída |
|---|---|---|---|
| 0. Raw | Lê os arquivos do lote como estão (texto) e acrescenta, com registro de cargas por hash | `pipeline/raw.py`, `sql/raw/tabelas.sql` | schema `raw` |
| 1. Staging | Padroniza tipos, fuso, terminal, pivots, duplicatas e reenvios | `sql/staging/*.sql` | `output/rlcase.duckdb`, schema `staging` |
| 2. Base reconstruída | Junta tudo: 15.647 linhas × 23 colunas | `sql/core/base_reconstruida.sql` | `output/base_reconstruida.csv` / `.parquet` |
| 3. Base consolidada | Versão vigente de cada previsão: 14.857 linhas | `sql/core/base_consolidada.sql` | `output/base_consolidada.csv` / `.parquet` |
| 4. Acurácia | WAPE, MAE, viés e RMSE por terminal, horizonte e terminal × horizonte | `sql/metrics/*.sql` | `output/acuracia/*.csv`, schema `metrics` |
| 5. Alertas | Degradação (a previsão piorou nos últimos 14 dias) e erro crônico (erra muito ou sempre para o mesmo lado), com desde quando | `sql/alerts/alerta_degradacao.sql`, `sql/alerts/alerta_cronico.sql` | `output/alertas/*.csv`, schema `alerts` |
| 6. Análise do erro | WAPE e viés por faixa de cada fator (horizonte, mês, volume, chuva, fila, ociosidade...) | `sql/analysis/`, `pipeline/analise.py` | `output/analise/*.csv`, schema `analysis` |
| Qualidade | Checagens que bloqueiam ou só avisam | `pipeline/qualidade.py` | log no terminal + tabela `quality.checagens` |
| Relatório de qualidade | Perfil das fontes e colunas, consistência entre fontes, cobertura por terminal | `pipeline/relatorio_qualidade.py` | `output/qualidade/relatorio_qualidade.md` e `perfil_colunas.csv` |

O pipeline é **idempotente** também no cenário real, com lotes novos e reprocessamentos (ver seção acima).

## Como sabemos que a base está certa

- `tests/test_base_real.py`: 15.647 linhas, as 23 colunas na ordem do enunciado, **as 20 linhas da amostra oficial batendo campo a campo**, consolidação com uma linha por chave, e idempotência.
- `tests/test_incremental.py`: carga lote a lote, lote repetido e lotes fora de ordem dão a mesma base da carga completa.
- `tests/test_transformacoes.py`: um pacote de dados sintético, gerado no teste, com as mesmas armadilhas (fuso, epoch, vírgula decimal, duplicatas, reprocessamento). Roda no CI, onde os dados reais não estão.

## Resultados principais

- **Acurácia geral: WAPE 22,5%**, sem viés relevante no agregado. O erro sobe de 19,5% (D0) para 22,2% (D1) e depois estabiliza perto de 23%.
- Pior terminal com amostra suficiente: **T09 (WAPE 40,9%, superestima 21%)**.
- **Alertas ativos em 13/01/2026: T23 (desde 02/01) e T21 (desde 18/12), confirmados**, mais T03, T05 e T17 como novos.
- **Erro crônico em 13/01/2026: T09 e T01 (erro alto) e T19 (viés persistente).** Todos os parâmetros dos alertas são valores iniciais, a calibrar com a área de negócio.

- **O que explica o erro:** deriva temporal (WAPE de 18% em novembro para 49% em janeiro, com a previsão passando a superestimar) e paradas/anomalias operacionais (tempo ocioso é o fator mais importante). Com o que se sabe antes do dia, o erro é quase imprevisível: melhorar pede dados novos.

Detalhes em [docs/acuracia_e_alerta.md](docs/acuracia_e_alerta.md) e [docs/analise_erro.md](docs/analise_erro.md).

## Análise do erro (opcional)

```bash
pip install -r requirements-analise.txt   # pandas, scikit-learn, matplotlib, nbclient
python -m analise.explica_erro            # modelo explicativo e gráficos em output/analise/
python -m analise.gerar_notebook          # executa e salva notebooks/analise_erro.ipynb
```

## Premissas e decisões

Ver [docs/premissas.md](docs/premissas.md), que inclui o tratamento de dados problemáticos derivado do relatório de qualidade. Resumo da regra de versão vigente: **para cada data × terminal × horizonte, vale a execução com maior `ingestion_ts`, com a linha inteira vindo dessa execução.**
