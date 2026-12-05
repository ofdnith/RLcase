"""Testes com os dados reais do case (pulados se a pasta `dados/` não estiver presente)."""

import csv
import hashlib
import math
import os
from pathlib import Path

from conftest import DADOS_REAIS, consultar, rodar_pipeline

COLUNAS = [
    "date", "terminal", "produtividade_media", "horizonte", "produtividade_real", "avg_idle_time_hours",
    "fim_de_semana", "unload_count", "horas", "saldo_fiscal_ponderado_descarga",
    "indice_descarga_porto_d-1", "indice_descarga_porto_d1", "fila_sum", "carregando_sum",
    "max_tempo_fila", "max_tempo_carregando", "data_previsao", "chuva observada_mm_d0",
    "chuva observada_mm_d-1", "chuva observada_mm_d1", "run_id", "source", "ingestion_ts",
]


def ler_csv(caminho: Path) -> list[dict]:
    with open(caminho, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def iguais(a: str, b: str) -> bool:
    if a == b:
        return True
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-12, abs_tol=1e-12)
    except ValueError:
        return False


def test_shape_15647_x_23(saida_real):
    linhas = ler_csv(saida_real / "base_reconstruida.csv")
    assert len(linhas) == 15647
    assert list(linhas[0].keys()) == COLUNAS


def test_bate_com_a_amostra_oficial(saida_real):
    amostra_path = Path(os.getenv("AMOSTRA_PATH", DADOS_REAIS.parent / "esperado/amostra_base_reconstruida.csv"))
    amostra = ler_csv(amostra_path)
    chave = lambda r: (r["date"], r["terminal"], r["horizonte"], r["run_id"])  # noqa: E731
    base = {chave(r): r for r in ler_csv(saida_real / "base_reconstruida.csv")}
    assert len(amostra) == 20
    for esperado in amostra:
        obtido = base[chave(esperado)]
        diferencas = [c for c in COLUNAS if not iguais(esperado[c], obtido[c])]
        assert not diferencas, f"{chave(esperado)} difere em {diferencas}"


def test_consolidada_uma_linha_por_chave(saida_real):
    total, distintos = consultar(saida_real, "SELECT count(*), count(DISTINCT (date, terminal, horizonte)) "
                                             "FROM core.base_consolidada")[0]
    assert total == distintos == 14857


def test_idempotente(saida_real, tmp_path):
    rodar_pipeline(DADOS_REAIS, tmp_path)
    for nome in ("base_reconstruida.csv", "base_consolidada.csv"):
        h1 = hashlib.sha256((saida_real / nome).read_bytes()).hexdigest()
        h2 = hashlib.sha256((tmp_path / nome).read_bytes()).hexdigest()
        assert h1 == h2, f"{nome} mudou entre duas execuções"


def test_relatorio_qualidade_numeros_chave(saida_real):
    itens = dict(consultar(saida_real, "SELECT item, valor FROM quality.consistencia"))
    assert itens["chaves reprocessadas (existem no run_01 e no run_02)"] == 790
    assert itens["chaves que só existem no run_02"] == 96
    assert itens["realizado negativo (consolidada)"] == itens["... dos quais no terminal T21"] == 15


def test_relatorio_idempotente(saida_real, tmp_path):
    rodar_pipeline(DADOS_REAIS, tmp_path)
    nome = "qualidade/relatorio_qualidade.md"
    assert (saida_real / nome).read_bytes() == (tmp_path / nome).read_bytes()


def test_alertas_ativos_nos_dados_do_case(saida_real):
    # Resultado de referência (regressão): se mudar, foi uma mudança de regra ou de dados, e precisa ser explicada.
    ativos = dict(consultar(saida_real, "SELECT terminal, em_alerta_desde::VARCHAR FROM alerts.ativos"))
    assert ativos["T21"] == "2025-12-18"
    assert ativos["T23"] == "2026-01-02"
    # Erro crônico: T09 e T01 por erro alto, T19 por viés persistente (sempre abaixo do realizado).
    cronicos = dict(consultar(saida_real, "SELECT terminal, motivo FROM alerts.cronicos_ativos"))
    assert cronicos == {"T09": "erro alto", "T01": "erro alto", "T19": "viés persistente"}
    # Sensibilidade: os limites atuais pegam T21 em 18/12 e T23 em 02/01 com 35 episódios no histórico;
    # afrouxar para 1,3× e 5 p.p. antecipa o T21 em 7 dias, ao custo de 48% mais dias em alerta.
    sens = {(float(f), float(pp)): (ep, dias, t21, t23) for f, pp, ep, dias, t21, t23 in consultar(
        saida_real, "SELECT fator_piora, piora_minima_pp, episodios, dias_em_alerta, t21_desde::VARCHAR, "
                    "t23_desde::VARCHAR FROM alerts.sensibilidade")}
    assert sens[(1.5, 0.10)] == (35, 251, "2025-12-18", "2026-01-02")
    assert sens[(1.3, 0.05)] == (53, 371, "2025-12-11", "2026-01-01")
    geral = consultar(saida_real, "SELECT n, round(wape, 4) FROM metrics.acuracia_geral")[0]
    assert geral == (13749, 0.2255)
    # Referência ingênua (média do realizado dos 28 dias antes da emissão) empata com o modelo.
    modelo, media28 = consultar(saida_real, "SELECT round(wape_modelo, 3), round(wape_media28, 3) "
                                            "FROM analysis.baseline_comparacao WHERE recorte = 'geral'")[0]
    assert (modelo, media28) == (0.225, 0.222)


def test_modelo_explicativo_roda(saida_real):
    import pytest
    pytest.importorskip("sklearn")
    from analise import explica_erro
    df = explica_erro.carregar(saida_real / "rlcase.duckdb")
    r = explica_erro.treinar(df, explica_erro.FATORES_ANTES + explica_erro.FATORES_DEPOIS)
    assert r["mae_modelo"] < r["mae_referencia"]  # o modelo explica parte do erro no período de teste
    assert r["importancia"].iloc[0]["fator"] == "avg_idle_time_hours"
