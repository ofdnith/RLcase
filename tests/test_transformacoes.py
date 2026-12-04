"""Testes das regras de transformação, com o pacote sintético (rodam no CI, sem os dados do case)."""

from conftest import consultar


def linha(saida, run_id, terminal="T01"):
    cols = [c[0] for c in consultar(saida, "DESCRIBE core.base_reconstruida")]
    valores = consultar(saida, f"SELECT * FROM core.base_reconstruida "
                               f"WHERE terminal = '{terminal}' AND run_id = '{run_id}'")
    assert len(valores) == 1
    return dict(zip(cols, valores[0], strict=True))


def test_previsao_define_as_linhas(saida_mini):
    assert consultar(saida_mini, "SELECT count(*) FROM core.base_reconstruida") == [(3,)]


def test_realizado_casa_execucao_pelo_fuso(saida_mini):
    # 13h UTC -> run_01 (10h Brasília); 15h UTC -> run_02 (12h Brasília)
    assert linha(saida_mini, "run_01")["produtividade_real"] == 9.0
    assert linha(saida_mini, "run_02")["produtividade_real"] == 9.5


def test_decimal_com_virgula_e_data_brasileira(saida_mini):
    r = linha(saida_mini, "run_01")
    assert r["saldo_fiscal_ponderado_descarga"] == 1.5
    assert r["indice_descarga_porto_d-1"] == 2.25


def test_fila_deduplicada_e_pivotada(saida_mini):
    r = linha(saida_mini, "run_01")
    assert (r["fila_sum"], r["carregando_sum"], r["max_tempo_fila"], r["max_tempo_carregando"]) == (3.0, 2.0, 6.0, 4.0)


def test_chuva_pivotada(saida_mini):
    r = linha(saida_mini, "run_01")
    assert (r["chuva observada_mm_d0"], r["chuva observada_mm_d-1"], r["chuva observada_mm_d1"]) == (10.0, 0.0, 5.0)


def test_ausencia_vira_nulo_sem_excluir_linha(saida_mini):
    r = linha(saida_mini, "run_01", terminal="T02")
    assert r["produtividade_media"] is None
    assert r["produtividade_real"] is None
    assert r["fila_sum"] is None
    assert r["chuva observada_mm_d-1"] is None
    assert r["chuva observada_mm_d0"] == 1.0


def test_fim_de_semana(saida_mini):
    assert linha(saida_mini, "run_01")["fim_de_semana"] == 1          # sábado
    assert linha(saida_mini, "run_01", "T02")["fim_de_semana"] == 0   # segunda


def test_consolidacao_fica_com_execucao_mais_recente(saida_mini):
    res = consultar(saida_mini, "SELECT terminal, run_id, produtividade_media "
                                "FROM core.base_consolidada ORDER BY terminal")
    assert res == [("T01", "run_02", 11.0), ("T02", "run_01", None)]


def test_checagens_gravadas_no_banco(saida_mini):
    niveis = dict(consultar(saida_mini, "SELECT nivel, count(*) FROM quality.checagens GROUP BY 1"))
    assert niveis["bloqueia"] > 0 and niveis["avisa"] > 0
    assert consultar(saida_mini, "SELECT sum(violacoes) FROM quality.checagens WHERE nivel = 'bloqueia'") == [(0,)]


def test_relatorio_de_qualidade(saida_mini):
    md = (saida_mini / "qualidade" / "relatorio_qualidade.md").read_text(encoding="utf-8")
    assert "## 3. Consistência entre fontes" in md
    # fila: 5 linhas brutas (1 duplicada) viram 1 chave pivotada
    assert "| fila_porto | 5 | 1 | 0 |" in md
    perfil = dict(consultar(saida_mini, "SELECT coluna, nulos FROM quality.perfil_colunas"))
    assert perfil["produtividade_media"] == 1


def test_reenvio_corrigido_da_mesma_execucao_vale_o_mais_recente(dados_mini, tmp_path):
    from conftest import rodar_pipeline
    out = tmp_path / "saida"
    rodar_pipeline(dados_mini, out)
    lote = tmp_path / "reenvio"
    (lote / "previsao").mkdir(parents=True)
    (lote / "previsao/previsao_produtividade.csv").write_text(
        "date,terminal,horizonte,run_id,produtividade_media,horas,unload_count\n"
        "2025-08-02,T01,0,run_02,12.5,8.0,100.0\n", encoding="utf-8")
    rodar_pipeline(lote, out)
    assert consultar(out, "SELECT produtividade_media FROM core.base_consolidada WHERE terminal = 'T01'") == [(12.5,)]
    assert consultar(out, "SELECT count(*) FROM core.base_reconstruida") == [(3,)]
