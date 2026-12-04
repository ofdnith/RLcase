# RLcase: produtividade portuária

Case técnico **Dev Fullstack Dados**. Reconstrói uma base analítica a partir de 6 fontes heterogêneas,
consolida a versão vigente das previsões e (próximas etapas) mede a acurácia, gera alertas e serve
os resultados por API e app web.

> Status: **etapa 1 de 6**, reconstrução e consolidação. Este README será completado nas próximas etapas.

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

# 3. Rodar o pipeline
python -m pipeline

# 4. (opcional) Conferir: testes + amostra oficial
pip install -r requirements-dev.txt
pytest -v
```

## Ordem das etapas e saídas

| Etapa | O que faz | Código | Saída |
|---|---|---|---|
| 1. Staging | Lê as 6 fontes como estão e padroniza tipos, fuso, terminal, pivots e duplicatas | `sql/staging/*.sql` | `output/rlcase.duckdb`, schema `staging` |
| 2. Base reconstruída | Junta tudo: 15.647 linhas × 23 colunas | `sql/core/base_reconstruida.sql` | `output/base_reconstruida.csv` / `.parquet` |
| 3. Base consolidada | Versão vigente de cada previsão: 14.857 linhas | `sql/core/base_consolidada.sql` | `output/base_consolidada.csv` / `.parquet` |
| Qualidade | Checagens que bloqueiam ou só avisam | `pipeline/qualidade.py` | log no terminal + tabela `quality.checagens` |
| Relatório de qualidade | Perfil das fontes e colunas, consistência entre fontes, cobertura por terminal | `pipeline/relatorio_qualidade.py` | `output/qualidade/relatorio_qualidade.md` e `perfil_colunas.csv` |

O pipeline é **idempotente**: o banco local é recriado a cada execução, então rodar de novo gera arquivos idênticos (há um teste para isso).

## Como sabemos que a base está certa

- `tests/test_base_real.py`: 15.647 linhas, as 23 colunas na ordem do enunciado, **as 20 linhas da amostra oficial batendo campo a campo**, consolidação com uma linha por chave, e idempotência.
- `tests/test_transformacoes.py`: um pacote de dados sintético, gerado no teste, com as mesmas armadilhas (fuso, epoch, vírgula decimal, duplicatas, reprocessamento). Roda no CI, onde os dados reais não estão.

## Premissas e decisões

Ver [docs/premissas.md](docs/premissas.md), que inclui o tratamento de dados problemáticos derivado do relatório de qualidade. Resumo da regra de versão vigente: **para cada data × terminal × horizonte, vale a execução com maior `ingestion_ts`, com a linha inteira vindo dessa execução.**
