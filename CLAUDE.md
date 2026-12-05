# CLAUDE.md

Instruções para assistentes de IA (Claude Code) que trabalham neste repositório. O código foi escrito com apoio de
IA sob estas regras: o autor revisa cada mudança, que entra por branch, PR e CI verde.

## O que é

Case técnico "Dev Fullstack Dados (Produtividade Portuária)" de um processo seletivo. O repositório:

- reconstrói uma base analítica a partir de 6 fontes;
- consolida a versão vigente da previsão;
- mede a acurácia da previsão de produtividade dos terminais e aplica duas regras de alerta;
- serve tudo por uma API e um app web;
- documenta a arquitetura ideal de produção na AWS (Bloco 2) e os riscos e evoluções (Bloco 3).

## Regras (não negociáveis)

- **Dados de origem são intocáveis.** Nunca editar, mover ou "consertar" arquivos em `dados/`. Toda transformação
  fica no código.
- **Sem dados e sem enunciado no Git.** O repositório tem só o que construímos. `dados/`, `output/`, `*.docx` e
  `.env` estão no `.gitignore`.
- **Não citar o nome da empresa do processo seletivo** em nenhum arquivo, commit, PR, tela do app ou texto. Usar
  termos neutros, como "case técnico" ou "operação portuária".
- **Nunca commitar segredos** (`.env`, chaves da AWS, `.pem`). Configuração por variáveis de ambiente; modelo em
  `.env.example`.
- **A base reconstruída tem exatamente 15.647 linhas × 23 colunas**, com os nomes e a ordem do enunciado (inclusive
  `chuva observada_mm_d0`, com espaço, e `indice_descarga_porto_d-1`, com hífen). A base consolidada tem 14.857 linhas.
- **Nulo não exclui linha.** A previsão define as linhas; as outras fontes entram por LEFT JOIN, e o que falta vira
  NULL.
- **Pipeline idempotente.**
  - A raw é append-only, deduplicada por hash do arquivo.
  - A staging fica com a versão mais recente.
  - O core é atualizado com MERGE.
  - Reprocessar o mesmo lote não muda nada, e lotes diários parciais funcionam.
- **O Bloco 1 roda sem Docker:** só Python, `pip install -r requirements.txt` e `python -m pipeline`. Docker é para
  o pacote completo (Postgres, API e app).
- **Reprodutível:** outra pessoa roda do zero e chega no mesmo resultado. Versões travadas, sem caminhos absolutos.
- **Parâmetros de alerta são valores iniciais**, a calibrar com a área de negócio. Isso vale para a degradação e
  para o erro crônico, e precisa estar dito nos docs e nas premissas.
- **Ambiguidade:** decidir, registrar a premissa em `docs/premissas.md` (com resumo no README) e seguir.
- **Código explicável:** simples e legível, com SQL comentado com o porquê. O autor precisa defender cada linha.

## Estrutura

```
pipeline/   orquestração do Bloco 1 (python -m pipeline) e publicação no Postgres (pipeline.publicar)
sql/        todo o SQL, por camada: raw, staging, core, metrics, alerts, analysis
api/        FastAPI só leitura (DuckDB local ou Postgres via DATABASE_URL), rotas em /api
web/        app web (HTML, CSS e JS com ECharts, sem build), servido pela API na raiz
analise/    modelo explicativo do erro e gerador do notebook (opcional)
tests/      pacote sintético (roda no CI) e testes com os dados reais (rodam onde eles existem)
docs/       premissas, acurácia e alertas, análise do erro, arquitetura (draw.io), riscos, deploy
deploy/aws/ bootstrap (CloudFormation), Terraform, compose complementar, Caddyfile e scripts da EC2
```

## Comandos

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pipeline --do-zero          # carga completa a partir de DATA_DIR (padrão ./dados/dados)
python -m pipeline --lote <pasta>     # carga incremental de um lote
pytest                                # shape 15.647 × 23, amostra oficial, alertas, sensibilidade
ruff check .
pip install -r requirements-api.txt && uvicorn api.main:app   # app em :8000, API em /docs
docker compose up --build             # Postgres + pipeline + API (Opção B)
```

## Fatos das fontes

- **Previsão** (CSV `,`): é a espinha da base, com 15.647 linhas (run_01 = 14.761; run_02 = 886 reprocessadas).
- **Realizado** (JSONL aninhado):
  - data-alvo em epoch ms;
  - terminal por ID numérico (de-para em `controle/terminais.csv`);
  - sem horizonte: horizonte = data-alvo − data de emissão;
  - sem run_id: casa pelo `ingestion_ts` em UTC com `controle/execucoes.csv`, que está em horário de Brasília.
- **Fila** (CSV longo): 812 linhas duplicadas exatas, removidas com `DISTINCT` antes do pivot.
- **Indicadores:** particionados `ano=/mes=`, separador `;`, decimal com vírgula, data `dd/mm/aaaa`.
- **Clima** (Parquet longo): as referências D-1, D0 e D+1 viram 3 colunas.
- **Problemas conhecidos:**
  - 892 previsões nulas;
  - 690 realizados iguais a 0;
  - 16 realizados negativos (no T21, fora da acurácia);
  - 13/01/2026 provavelmente incompleto, sinalizado e não excluído.

## Métricas e alertas

- **Métricas:** WAPE é a principal; MAE, viés e RMSE são de apoio; sem MAPE. No app, acerto = 1 − WAPE.
- **Amostra mínima:** 30 pares para ranking e alerta.
- **Degradação:** WAPE de 14 dias contra a base de 60 dias, com piora ≥ 1,5× e ≥ 10 p.p. Confirma após 3 dias.
- **Erro crônico:** WAPE de 14 dias ≥ 1,5× o geral, ou |viés| ≥ 10% com ≥ 70% dos dias do mesmo lado. Não marca
  quem já está em degradação.

## Convenções

- Código, nomes e textos em português, alinhados ao enunciado. Comentários explicam o porquê.
- Toda mudança na base mantém verdes os testes de shape e da amostra.
- Trabalho por branch e PR, com commits pequenos e descritivos. CI: testes (3.10 e 3.12), docker e infra.
- O app é ferramenta de acompanhamento: linguagem de negócio, conclusão primeiro, pouco texto na tela.
- O deploy na AWS é contínuo (`.github/workflows/deploy.yml`). Só o `deploy/aws/bootstrap.yml` exige ação manual
  (Update da stack no CloudFormation).
