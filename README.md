# RLcase: produtividade portuária

Case técnico **Dev Fullstack Dados**. Reconstrói uma base analítica a partir de 6 fontes heterogêneas,
consolida a versão vigente das previsões, mede a acurácia, gera alertas e serve os resultados por
uma API e um app web de acompanhamento.

## Onde está cada parte do case

| Bloco | O que pede | Onde está |
|---|---|---|
| 1 | Reconstruir a base (15.647 × 23), consolidar a versão vigente, medir a acurácia e propor a regra de alerta | este README (como rodar), [docs/premissas.md](docs/premissas.md), [docs/acuracia_e_alerta.md](docs/acuracia_e_alerta.md) |
| 1 (opcional) | Análise do que explica o erro | [docs/analise_erro.md](docs/analise_erro.md), `notebooks/analise_erro.ipynb` |
| 2 | Arquitetura de produção (AWS), em HLD e LLD | [docs/arquitetura.md](docs/arquitetura.md), diagramas em draw.io: [docs/arquitetura.drawio](docs/arquitetura.drawio) (PNGs em `docs/img/`) |
| 3 | Riscos da previsão atual e evoluções | [docs/riscos_e_evolucoes.md](docs/riscos_e_evolucoes.md) |
| extra | API, app web de acompanhamento, Docker Compose e CI | seções abaixo |
| extra | Deploy contínuo na AWS (GitHub Actions + OIDC + Terraform, uma EC2 com HTTPS e senha) | [docs/deploy_aws.md](docs/deploy_aws.md), `deploy/aws/` |

## Pré-requisitos e versões

- Python **3.10 ou mais novo** (o CI testa 3.10 e 3.12).
- A pasta `dados/` recebida com o case. **Ela não é versionada neste repositório.**
- Bloco 1: só `duckdb==1.5.6` (`requirements.txt`). Não precisa de Docker nem de banco instalado.
- API e app: `fastapi==0.162.5`, `uvicorn==0.54.0`, `psycopg[binary]==3.3.9` (`requirements-api.txt`).
- Testes: `pytest==9.1.1`, `ruff==0.17.6`, `httpx==0.29.0` (`requirements-dev.txt`).
- Análise do erro (opcional): pandas, scikit-learn, matplotlib e nbclient (`requirements-analise.txt`).
- Opção B: Docker com Compose v2. As imagens são Python 3.12 slim e Postgres 16.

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

## App web e API (Opção A, sem Docker)

Depois de rodar o pipeline:

```bash
pip install -r requirements-api.txt
uvicorn api.main:app
```

- **App:** http://localhost:8000 (Monitor de Produtividade: visão geral, terminais e qualidade dos dados)
- **API:** http://localhost:8000/docs (documentação interativa; todos os endpoints em `/api/...`, só leitura)

O app é uma página própria (HTML, CSS e JavaScript com [ECharts](https://echarts.apache.org/), sem etapa de build) servida pela própria API, e só conversa com a API, nunca com o banco.

![Painel do app](docs/img/app_painel.png)

## Opção B: tudo com Docker

```bash
cp .env.example .env          # ajuste a senha do Postgres
docker compose up --build     # Postgres + pipeline (roda uma vez) + API com o app
```

O pipeline processa no DuckDB e publica as tabelas de consumo no Postgres numa única transação (`python -m pipeline.publicar`); a API passa a ler do Postgres quando `DATABASE_URL` existe. Os dados do case são montados só para leitura e nunca entram na imagem. O CI sobe esse compose com dados sintéticos e confere a API.

## Deploy na AWS (bônus)

O deploy é contínuo: a cada merge na `main`, um workflow do GitHub Actions entra na AWS por OIDC, sem nenhuma chave guardada.

1. O Terraform garante a infraestrutura: uma EC2 t3.micro em us-east-2, IP fixo, security group só com 80 e 443, e estado num bucket S3.
2. O SSM atualiza a aplicação na máquina, sem SSH e sem porta 22.
3. O Caddy fica na frente, com HTTPS automático e usuário e senha.

O custo fica em torno de US$ 13 por mês. Os dados do case vão para um bucket S3 privado, nunca para o repositório. A preparação única (uma stack de CloudFormation, o envio dos dados e um secret) e o workflow que destrói tudo estão em [docs/deploy_aws.md](docs/deploy_aws.md).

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
| 6. Análise do erro | WAPE e viés por faixa de cada fator (horizonte, mês, volume, chuva, fila, ociosidade...) e comparação com previsões ingênuas | `sql/analysis/`, `pipeline/analise.py` | `output/analise/*.csv`, schema `analysis` |
| Qualidade | Checagens que bloqueiam ou só avisam | `pipeline/qualidade.py` | log no terminal + tabela `quality.checagens` |
| Relatório de qualidade | Perfil das fontes e colunas, consistência entre fontes, cobertura por terminal | `pipeline/relatorio_qualidade.py` | `output/qualidade/relatorio_qualidade.md` e `perfil_colunas.csv` |

O pipeline é **idempotente** também no cenário real, com lotes novos e reprocessamentos (ver seção acima).

## Como sabemos que a base está certa

- `tests/test_base_real.py`: 15.647 linhas, as 23 colunas na ordem do enunciado, **as 20 linhas da amostra oficial batendo campo a campo**, consolidação com uma linha por chave, e idempotência.
- `tests/test_incremental.py`: carga lote a lote, lote repetido e lotes fora de ordem dão a mesma base da carga completa.
- `tests/test_transformacoes.py`: um pacote de dados sintético, gerado no teste, com as mesmas armadilhas (fuso, epoch, vírgula decimal, duplicatas, reprocessamento). Roda no CI, onde os dados reais não estão.

## Resultados principais (data de referência 13/01/2026)

- **Acurácia geral: WAPE 22,5%**, sem viés relevante no agregado. O erro sobe de 19,5% (D0) para 22,2% (D1) e depois estabiliza perto de 23%.
- Pior terminal com amostra suficiente: **T09 (WAPE 40,9%, superestima 21%)**.
- **Alertas ativos em 13/01/2026: T23 (desde 02/01) e T21 (desde 18/12), confirmados**, mais T03, T05 e T17 como novos.
- **Erro crônico em 13/01/2026: T09 e T01 (erro alto) e T19 (viés persistente).** Todos os parâmetros dos alertas são valores iniciais, a calibrar com a área de negócio.
- **Sensibilidade da regra** (`alerts.sensibilidade`): 1,5× com 10 p.p. é a combinação com menos alarme que ainda pega T21 em 18/12 e T23 em 02/01. Afrouxar para 1,3× e 5 p.p. antecipa o T21 em 7 dias, com 48% mais dias em alerta.

- **O modelo empata com uma previsão ingênua:** a média do realizado dos 28 dias antes da emissão tem WAPE de 22,2%, contra 22,5% do modelo.
- **O que explica o erro:** deriva temporal (WAPE de 18% em novembro para 49% em janeiro, com a previsão passando a superestimar) e paradas/anomalias operacionais (tempo ocioso é o fator mais importante). Com o que se sabe antes do dia, o erro é quase imprevisível: melhorar pede dados novos.

Detalhes em [docs/acuracia_e_alerta.md](docs/acuracia_e_alerta.md) e [docs/analise_erro.md](docs/analise_erro.md).

## Análise do erro (opcional)

```bash
pip install -r requirements-analise.txt   # pandas, scikit-learn, matplotlib, nbclient
python -m analise.explica_erro            # modelo explicativo e gráficos em output/analise/
python -m analise.gerar_notebook          # executa e salva notebooks/analise_erro.ipynb
```

## Bloco 2: arquitetura de produção

> É a arquitetura **ideal** de produção na AWS, não a do que foi construído aqui. O texto completo, com as
> alternativas descartadas e a comparação com o case, está em [docs/arquitetura.md](docs/arquitetura.md).

**HLD (visão geral):** cada arquivo que chega dispara uma execução do pipeline (S3 → EventBridge → SQS FIFO → Step Functions). A execução acrescenta na raw, recalcula com o mesmo SQL do case só o que aquele arquivo afetou (Athena sobre Iceberg), checa a qualidade antes de publicar e atualiza a API, o app e os alertas (RDS, ECS Fargate, CloudFront e SNS).

![Arquitetura de produção: HLD](docs/img/arquitetura_hld.png)

**LLD (detalhe):** registro de cargas, passos da máquina de estados, tabelas por camada, qualidade (bloqueia × avisa), serving, segurança e esteira de entrega.

![Arquitetura de produção: LLD](docs/img/arquitetura_lld.png)

## Bloco 3: riscos e evoluções

Resumo de [docs/riscos_e_evolucoes.md](docs/riscos_e_evolucoes.md):

- **Riscos:**
  - o modelo não ganha de uma média móvel;
  - deriva recente, com a previsão superestimando (+22% em janeiro);
  - paradas que o modelo não enxerga (T23 zerado desde 03/01, T21 com a previsão alta por quatro semanas);
  - terminais que erram sempre (T09);
  - 16 de 39 terminais sem amostra para avaliar;
  - dados de entrada frágeis (realizado sem run_id, negativos, 13/01 incompleto);
  - parâmetros de alerta ainda não validados com o negócio.
- **Evoluções, por impacto e esforço:**
  1. adotar a média móvel como referência mínima;
  2. retreinar e monitorar o viés;
  3. calibrar os alertas com o negócio;
  4. firmar um contrato de dados com as fontes;
  5. trazer dados conhecidos antes do dia (paradas programadas, line-up);
  6. separar "vai operar?" de "quanto vai produzir?";
  7. prever com intervalo;
  8. medir pelo custo para o negócio;
  9. dar cobertura aos terminais pequenos.

## Premissas e decisões

Ver [docs/premissas.md](docs/premissas.md), que inclui o tratamento de dados problemáticos derivado do relatório de qualidade. Resumo da regra de versão vigente: **para cada data × terminal × horizonte, vale a execução com maior `ingestion_ts`, com a linha inteira vindo dessa execução.**

## Estrutura do repositório

```
pipeline/   orquestração do Bloco 1 (raw, qualidade, relatório, análise, publicação no Postgres)
sql/        todo o SQL, por camada: raw, staging, core, metrics, alerts, quality, analysis
api/        API FastAPI (só leitura; DuckDB local ou Postgres)
web/        app web (HTML, CSS, JS, ECharts e fontes versionados)
analise/    modelo explicativo e gerador do notebook (opcional)
tests/      testes com dados sintéticos (rodam no CI) e com os dados reais (rodam onde eles existem)
deploy/aws/ deploy contínuo numa EC2: bootstrap (CloudFormation), Terraform, compose complementar, Caddyfile e scripts
docs/       premissas, acurácia e alerta, análise do erro, arquitetura (Bloco 2), riscos (Bloco 3), diagramas
```

## O que ficou de fora

- **A arquitetura de produção não foi implantada.** O Bloco 2 é o desenho ideal; o que roda aqui é a versão local (DuckDB), a versão em contêineres (Docker Compose) e essa mesma versão numa única EC2 ([docs/deploy_aws.md](docs/deploy_aws.md)).
- **O modelo de previsão não foi refeito.** O case pede medir e alertar; as melhorias estão no Bloco 3.
- **O dia 13/01/2026, provavelmente incompleto, não foi excluído.** Ele fica sinalizado, porque excluir mudaria o resultado sem confirmação de quem produz o dado.
