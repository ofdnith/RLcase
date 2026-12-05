"""Testes da acurácia (valores calculados à mão) e da regra de alerta (série sintética controlada)."""

from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest
from conftest import consultar

RAIZ = Path(__file__).resolve().parent.parent


def test_acuracia_calculada_a_mao(saida_mini):
    # Único par válido no pacote sintético: T01 (versão vigente run_02), previsto 11,0 x realizado 9,5.
    # T02 não tem previsão nem realizado: fica fora da conta.
    n, wape, mae, vies, rmse = consultar(saida_mini, "SELECT n, wape, mae, vies, rmse FROM metrics.acuracia_geral")[0]
    assert n == 1
    assert wape == pytest.approx(1.5 / 9.5)
    assert mae == pytest.approx(1.5)
    assert vies == pytest.approx(1.5)
    assert rmse == pytest.approx(1.5)
    status = dict(consultar(saida_mini, "SELECT terminal, status FROM metrics.pares"))
    assert status == {"T01": "valido", "T02": "sem_previsao_e_realizado"}


def _rodar_alerta(pares: list[tuple]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE SCHEMA metrics; CREATE SCHEMA alerts")
    con.execute("CREATE TABLE metrics.pares (date DATE, terminal VARCHAR, horizonte INT, previsto DOUBLE, "
                "realizado DOUBLE, erro DOUBLE, erro_abs DOUBLE, status VARCHAR, realizado_zero BOOLEAN)")
    con.executemany("INSERT INTO metrics.pares VALUES (?, ?, ?, ?, ?, ?, ?, 'valido', false)",
                    [(d, t, h, prev, real, prev - real, abs(prev - real)) for d, t, h, prev, real in pares])
    con.execute((RAIZ / "sql/alerts/alerta_degradacao.sql").read_text(encoding="utf-8"))
    con.execute((RAIZ / "sql/alerts/alerta_cronico.sql").read_text(encoding="utf-8"))
    con.execute((RAIZ / "sql/alerts/sensibilidade.sql").read_text(encoding="utf-8"))
    return con


def _serie(terminal: str, inicio: date, dias: int, erro_rel: float, piora_desde: int | None = None,
           erro_piora: float = 0.0) -> list[tuple]:
    """4 pares por dia (horizontes 0-3), realizado 10 e previsão com erro relativo controlado."""
    pares = []
    for i in range(dias):
        e = erro_piora if piora_desde is not None and i >= piora_desde else erro_rel
        for h in range(4):
            pares.append((inicio + timedelta(days=i), terminal, h, 10 * (1 + e), 10.0))
    return pares


def test_alerta_dispara_para_terminal_que_piorou_e_diz_desde_quando():
    ini = date(2025, 9, 1)
    # TA: erro de 10% por 100 dias e, a partir do dia 90, 40%. TB: estável em 10%.
    con = _rodar_alerta(_serie("TA", ini, 100, 0.10, piora_desde=90, erro_piora=0.40)
                        + _serie("TB", ini, 100, 0.10))
    ativos = con.execute("SELECT terminal, em_alerta_desde, situacao FROM alerts.ativos").fetchall()
    assert [a[0] for a in ativos] == ["TA"]
    # A janela de 14 dias precisa acumular piora suficiente (>= 1,5x e >= 10 p.p.) antes de disparar:
    # dispara depois do início da piora, e não antes.
    desde = ativos[0][1]
    assert ini + timedelta(days=90) <= desde <= ini + timedelta(days=99)
    assert ativos[0][2] == "confirmado"


def test_alerta_nao_dispara_sem_amostra_minima():
    # 2 pares por dia na janela recente (< 30 em 14 dias) não podem gerar alerta, mesmo com erro alto.
    ini = date(2025, 9, 1)
    pares = [p for p in _serie("TC", ini, 100, 0.10, piora_desde=90, erro_piora=0.80) if p[2] < 2]
    con = _rodar_alerta(pares)
    assert con.execute("SELECT count(*) FROM alerts.ativos").fetchone()[0] == 0


def test_alerta_nao_dispara_com_piora_absoluta_pequena():
    # 2% -> 4% dobra o erro (>= 1,5x), mas são só 2 p.p.: abaixo do mínimo de 10 p.p.
    con = _rodar_alerta(_serie("TD", date(2025, 9, 1), 100, 0.02, piora_desde=80, erro_piora=0.04))
    assert con.execute("SELECT count(*) FROM alerts.ativos").fetchone()[0] == 0


def _serie_alternada(terminal: str, inicio: date, dias: int, erro_rel: float) -> list[tuple]:
    """Como _serie, mas o erro troca de sinal a cada dia (viés perto de zero)."""
    return [(d, t, h, 10 * (1 + (erro_rel if (d - inicio).days % 2 == 0 else -erro_rel)), real)
            for d, t, h, _, real in _serie(terminal, inicio, dias, erro_rel)]


def test_erro_cronico_pega_terminal_que_sempre_erra_muito():
    # TA erra 40% o tempo todo: nunca piora contra a própria base, então a degradação não dispara.
    # O WAPE geral fica em 20% (TA 40%, TB e TC 10%) e 40% >= 1,5 × 20%: erro crônico por "erro alto".
    ini = date(2025, 9, 1)
    con = _rodar_alerta(_serie_alternada("TA", ini, 100, 0.40) + _serie_alternada("TB", ini, 100, 0.10)
                        + _serie_alternada("TC", ini, 100, 0.10))
    assert con.execute("SELECT count(*) FROM alerts.ativos").fetchone()[0] == 0
    cronicos = con.execute("SELECT terminal, motivo, situacao FROM alerts.cronicos_ativos").fetchall()
    assert cronicos == [("TA", "erro alto", "confirmado")]


def test_erro_cronico_pega_vies_persistente():
    # TV erra só 15% (abaixo de 1,5 × WAPE geral), mas sempre para cima: viés de +15% em 100% dos dias.
    ini = date(2025, 9, 1)
    con = _rodar_alerta(_serie("TV", ini, 100, 0.15) + _serie_alternada("TB", ini, 100, 0.10)
                        + _serie_alternada("TC", ini, 100, 0.10))
    cronicos = con.execute("SELECT terminal, motivo, pct_dias_mesmo_lado FROM alerts.cronicos_ativos").fetchall()
    assert cronicos == [("TV", "viés persistente", 1.0)]


def test_erro_cronico_nao_repete_terminal_em_degradacao_nem_dispara_sem_amostra():
    ini = date(2025, 9, 1)
    # TA piora de 10% para 40% (degradação); TC erra 80% mas com 2 pares por dia (< 30 em 14 dias).
    pares = (_serie("TA", ini, 100, 0.10, piora_desde=90, erro_piora=0.40)
             + _serie_alternada("TB", ini, 100, 0.10)
             + [p for p in _serie_alternada("TC", ini, 100, 0.80) if p[2] < 2])
    con = _rodar_alerta(pares)
    assert [a[0] for a in con.execute("SELECT terminal FROM alerts.ativos").fetchall()] == ["TA"]
    assert con.execute("SELECT count(*) FROM alerts.cronicos_ativos").fetchone()[0] == 0


def test_sensibilidade_bate_com_a_regra_e_limites_mais_duros_alertam_menos():
    ini = date(2025, 9, 1)
    # TA piora de 10% para 25% (+15 p.p., 2,5×); TB de 10% para 17% (+7 p.p., 1,7×); TC estável.
    con = _rodar_alerta(_serie("TA", ini, 100, 0.10, piora_desde=85, erro_piora=0.25)
                        + _serie("TB", ini, 100, 0.10, piora_desde=85, erro_piora=0.17)
                        + _serie("TC", ini, 100, 0.10))
    linhas = con.execute("SELECT fator_piora, piora_minima_pp, episodios, dias_em_alerta, terminais_ativos, atual "
                         "FROM alerts.sensibilidade ORDER BY 1, 2").fetchall()
    assert len(linhas) == 9 and sum(1 for linha in linhas if linha[5]) == 1
    # A linha com os parâmetros atuais reproduz a regra de verdade.
    atual = next(linha for linha in linhas if linha[5])
    assert atual[2] == con.execute("SELECT count(*) FROM alerts.episodios").fetchone()[0]
    assert atual[4] == con.execute("SELECT count(*) FROM alerts.ativos").fetchone()[0] == 1  # só TA
    # Com o mesmo fator, exigir mais p.p. nunca aumenta o volume de alarme.
    por_fator = {}
    for f, _pp, _, dias, _, _ in linhas:
        por_fator.setdefault(f, []).append(dias)
    for dias in por_fator.values():
        assert dias == sorted(dias, reverse=True)
    # Com 5 p.p. e 1,3×, TB (+7 p.p.) também entra.
    solto = next(linha for linha in linhas if float(linha[0]) == 1.3 and float(linha[1]) == 0.05)
    assert solto[4] == 2


def test_analise_por_fator(saida_mini):
    linhas = consultar(saida_mini, "SELECT fator, faixa, n FROM analysis.erro_por_fator WHERE fator = 'horizonte'")
    assert linhas == [("horizonte", "0", 1)]
    conhecido = dict(consultar(saida_mini, "SELECT DISTINCT fator, conhecido FROM analysis.erro_por_fator"))
    assert conhecido["chuva_d0"] == "depois" and conhecido["horizonte"] == "antes"
