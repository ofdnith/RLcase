"""Idempotência no cenário real: lotes chegando em dias e horários diferentes, e reprocessamento.

Os dados reais são cortados em lotes (mantendo o formato original de cada arquivo) e carregados um a um.
O resultado precisa ser idêntico ao da carga completa, inclusive com lotes repetidos e fora de ordem.
"""

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pytest
from conftest import DADOS_REAIS, consultar, rodar_pipeline

CORTE = date(2025, 10, 15)


def _filtrar_linhas(origem: Path, destino: Path, manter) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    linhas = origem.read_text(encoding="utf-8").splitlines(keepends=True)
    destino.write_text(linhas[0] + "".join(linha for linha in linhas[1:] if manter(linha)), encoding="utf-8")


PERIODOS = {  # filtro de data-alvo em Python e o equivalente em SQL (para o Parquet)
    "todas": (lambda _: True, "true"),
    "antes": (lambda x: x < CORTE, f"data < DATE '{CORTE}'"),
    "depois": (lambda x: x >= CORTE, f"data >= DATE '{CORTE}'"),
}


def _criar_lote(pasta: Path, run_id: str | None, periodo: str, realizado_run: str | None, controle: bool,
                contexto: bool = True) -> Path:
    """Cria um lote com o mesmo layout das fontes, filtrando linhas por execução e data-alvo."""
    datas, filtro_sql = PERIODOS[periodo]
    pasta.mkdir(parents=True)
    d = DADOS_REAIS
    if controle:
        shutil.copytree(d / "controle", pasta / "controle")
    if run_id and contexto:
        def csv_virgula(linha):
            c = linha.split(",")
            return c[3] == run_id and datas(date.fromisoformat(c[0]))
        _filtrar_linhas(d / "previsao/previsao_produtividade.csv", pasta / "previsao/previsao_produtividade.csv",
                        csv_virgula)
        _filtrar_linhas(d / "fila_porto/fila_porto_long.csv", pasta / "fila_porto/fila_porto_long.csv", csv_virgula)

        def csv_ponto_virgula(linha):
            c = linha.split(";")
            return c[3] == run_id and datas(datetime.strptime(c[0], "%d/%m/%Y").date())
        for arq in d.glob("indicadores_porto/ano=*/mes=*/indicadores_porto.csv"):
            _filtrar_linhas(arq, pasta / arq.relative_to(d), csv_ponto_virgula)

        (pasta / "clima").mkdir()
        duckdb.execute(f"COPY (SELECT * FROM read_parquet('{(d / 'clima/chuva_observada.parquet').as_posix()}') "
                       f"WHERE run_id = '{run_id}' AND {filtro_sql}) "
                       f"TO '{(pasta / 'clima/chuva_observada.parquet').as_posix()}' (FORMAT parquet)")
    if realizado_run:
        hora = {"run_01": "T13:00:00Z", "run_02": "T15:00:00Z"}[realizado_run]

        def json_linha(linha):
            r = json.loads(linha)
            alvo = datetime.fromtimestamp(r["chave"]["data_alvo_epoch_ms"] / 1000, tz=timezone.utc).date()
            return r["ingestion_ts"].endswith(hora) and datas(alvo)
        origem = d / "realizado/realizado_produtividade.jsonl"
        destino = pasta / "realizado/realizado_produtividade.jsonl"
        destino.parent.mkdir(parents=True)
        destino.write_text("".join(x for x in origem.read_text(encoding="utf-8").splitlines(keepends=True)
                                   if json_linha(x)), encoding="utf-8")
    return pasta


@pytest.fixture(scope="module")
def lotes(saida_real, tmp_path_factory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("lotes")
    return {
        "controle": _criar_lote(base / "lote0_controle", None, "todas", None, controle=True),
        "run01_ate_corte": _criar_lote(base / "lote1", "run_01", "antes", None, controle=False),
        "realizado_run01": _criar_lote(base / "lote2", None, "todas", "run_01", controle=False),
        "run01_depois_corte": _criar_lote(base / "lote3", "run_01", "depois", None, controle=False),
        "reprocessamento_run02": _criar_lote(base / "lote4", "run_02", "todas", "run_02", controle=False),
    }


def _bases(saida: Path) -> tuple[bytes, bytes]:
    return ((saida / "base_reconstruida.csv").read_bytes(), (saida / "base_consolidada.csv").read_bytes())


def test_lote_a_lote_igual_a_carga_completa(saida_real, lotes, tmp_path):
    ordem = ["controle", "run01_ate_corte", "realizado_run01", "run01_depois_corte", "reprocessamento_run02"]
    for nome in ordem:
        rodar_pipeline(lotes[nome], tmp_path)
        if nome == "run01_ate_corte":
            # previsão chegou, realizado ainda não: linhas existem com realizado nulo
            assert consultar(tmp_path, "SELECT count(produtividade_real) FROM core.base_reconstruida") == [(0,)]
        if nome == "realizado_run01":
            # realizado chegou depois: as linhas já existentes foram atualizadas pelo MERGE
            assert consultar(tmp_path, "SELECT count(produtividade_real) FROM core.base_reconstruida")[0][0] > 0
    assert _bases(tmp_path) == _bases(saida_real)


def test_lote_repetido_nao_muda_nada(lotes, tmp_path):
    for nome in lotes:
        rodar_pipeline(lotes[nome], tmp_path)
    antes = _bases(tmp_path)
    saida = rodar_pipeline(lotes["reprocessamento_run02"], tmp_path).stdout
    assert "0 arquivo(s) novo(s)" in saida
    assert _bases(tmp_path) == antes


def test_lotes_fora_de_ordem(saida_real, lotes, tmp_path):
    # reprocessamento chega primeiro, realizado antes da previsão e o controle por último
    for nome in ["reprocessamento_run02", "realizado_run01", "run01_depois_corte", "run01_ate_corte", "controle"]:
        rodar_pipeline(lotes[nome], tmp_path)
    assert _bases(tmp_path) == _bases(saida_real)
