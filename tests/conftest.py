"""Fixtures de teste.

Há dois níveis:
* `dados_mini`: um pacote minúsculo e sintético, gerado no próprio teste, com as mesmas armadilhas
  das fontes reais (fuso, epoch, decimal com vírgula, duplicatas, reprocessamento). Roda em qualquer
  lugar, inclusive no CI, sem precisar dos dados do case.
* `saida_real`: roda o pipeline nos dados reais do case, se a pasta existir; senão os testes são pulados.
"""

import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

RAIZ = Path(__file__).resolve().parent.parent


def rodar_pipeline(lote: Path, output_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "OUTPUT_DIR": str(output_dir)}
    env.pop("AMOSTRA_PATH", None)
    return subprocess.run([sys.executable, "-m", "pipeline", "--lote", str(lote)], cwd=RAIZ, env=env,
                          capture_output=True, text=True, check=True)


def _escrever(caminho: Path, conteudo: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo.strip() + "\n", encoding="utf-8")


def criar_dados_mini(d: Path) -> Path:
    """Escreve o pacote sintético em `d`. Também usado pelo CI para testar o docker compose."""
    d.mkdir(parents=True, exist_ok=True)
    _escrever(d / "controle/execucoes.csv", """
run_id,ingestion_ts,source
run_01,2026-01-14 10:00:00,raw_base
run_02,2026-01-14 12:00:00,raw_base
""")
    _escrever(d / "controle/terminais.csv", """
terminal_id,codigo_terminal
1,T01
2,T02
""")
    # T01 em 02/08/2025 (sábado) aparece no run_01 e é reprocessado no run_02.
    # T02 em 04/08/2025 (segunda) tem previsão nula e nenhuma outra fonte além de chuva D0.
    _escrever(d / "previsao/previsao_produtividade.csv", """
date,terminal,horizonte,run_id,produtividade_media,horas,unload_count
2025-08-02,T01,0,run_01,10.0,8.0,100.0
2025-08-02,T01,0,run_02,11.0,8.0,100.0
2025-08-04,T02,1,run_01,,5.0,50.0
""")
    # 1754092800000 ms = 2025-08-02 00:00 UTC. 13h UTC = 10h Brasília (run_01); 15h UTC = 12h (run_02).
    _escrever(d / "realizado/realizado_produtividade.jsonl", """
{"chave": {"data_alvo_epoch_ms": 1754092800000, "terminal_id": 1, "data_emissao_previsao": "2025-08-02"}, "metricas": {"produtividade_real": 9.0, "avg_idle_time_hours": 2.0}, "ingestion_ts": "2026-01-14T13:00:00Z"}
{"chave": {"data_alvo_epoch_ms": 1754092800000, "terminal_id": 1, "data_emissao_previsao": "2025-08-02"}, "metricas": {"produtividade_real": 9.5, "avg_idle_time_hours": 1.5}, "ingestion_ts": "2026-01-14T15:00:00Z"}
""")
    # Linha de fila_sum repetida de propósito (reenvio).
    _escrever(d / "fila_porto/fila_porto_long.csv", """
date,terminal,horizonte,run_id,metrica,valor
2025-08-02,T01,0,run_01,fila_sum,3.0
2025-08-02,T01,0,run_01,fila_sum,3.0
2025-08-02,T01,0,run_01,carregando_sum,2.0
2025-08-02,T01,0,run_01,max_tempo_fila,6.0
2025-08-02,T01,0,run_01,max_tempo_carregando,4.0
""")
    _escrever(d / "indicadores_porto/ano=2025/mes=08/indicadores_porto.csv", """
date;terminal;horizonte;run_id;saldo_fiscal_ponderado_descarga;indice_descarga_porto_d-1;indice_descarga_porto_d1
02/08/2025;T01;0;run_01;1,5;2,25;0,75
02/08/2025;T01;0;run_02;1,6;2,35;0,85
""")
    (d / "clima").mkdir()
    duckdb.execute(f"""
        COPY (SELECT * FROM (VALUES
            (DATE '2025-08-02', 'T01', 0, 'run_01', 'D0', 10.0),
            (DATE '2025-08-02', 'T01', 0, 'run_01', 'D-1', 0.0),
            (DATE '2025-08-02', 'T01', 0, 'run_01', 'D+1', 5.0),
            (DATE '2025-08-04', 'T02', 1, 'run_01', 'D0', 1.0)
        ) t(data, cod_terminal, horizonte, run_id, referencia, chuva_mm))
        TO '{(d / "clima/chuva_observada.parquet").as_posix()}' (FORMAT parquet)
    """)
    return d


@pytest.fixture(scope="session")
def dados_mini(tmp_path_factory) -> Path:
    return criar_dados_mini(tmp_path_factory.mktemp("dados_mini"))


@pytest.fixture(scope="session")
def saida_mini(dados_mini, tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("saida_mini")
    rodar_pipeline(dados_mini, out)
    return out


DADOS_REAIS = Path(os.getenv("DATA_DIR", RAIZ / "dados" / "dados"))


@pytest.fixture(scope="session")
def saida_real(tmp_path_factory) -> Path:
    if not (DADOS_REAIS / "previsao/previsao_produtividade.csv").exists():
        pytest.skip(f"Dados do case não encontrados em {DADOS_REAIS}")
    out = tmp_path_factory.mktemp("saida_real")
    rodar_pipeline(DADOS_REAIS, out)
    return out


def consultar(saida: Path, sql: str):
    with duckdb.connect(str(saida / "rlcase.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()
