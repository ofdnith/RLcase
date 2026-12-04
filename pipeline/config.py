"""Configuração via variáveis de ambiente, com padrões que funcionam a partir da raiz do repositório."""

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Pasta com as 6 fontes (a pasta `dados/` recebida no case, que não é versionada).
DATA_DIR = Path(os.getenv("DATA_DIR", RAIZ / "dados" / "dados")).resolve()
# Amostra oficial de 20 linhas usada para conferência.
AMOSTRA_PATH = Path(
    os.getenv("AMOSTRA_PATH", DATA_DIR.parent / "esperado" / "amostra_base_reconstruida.csv")
).resolve()
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", RAIZ / "output")).resolve()
DB_PATH = OUTPUT_DIR / "rlcase.duckdb"
SQL_DIR = RAIZ / "sql"

# Arquivos esperados, relativos a DATA_DIR. Usados para falhar cedo com mensagem clara.
FONTES = [
    "previsao/previsao_produtividade.csv",
    "realizado/realizado_produtividade.jsonl",
    "fila_porto/fila_porto_long.csv",
    "clima/chuva_observada.parquet",
    "controle/execucoes.csv",
    "controle/terminais.csv",
]
