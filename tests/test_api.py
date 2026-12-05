"""Testes da API.

* Nos dados mini (roda no CI): todos os endpoints respondem e seguem o contrato.
* Nos dados reais (só onde existem): números conferem com o pipeline.
* Com TEST_DATABASE_URL definido (no CI há um Postgres de serviço): publica no Postgres e confere
  que a API devolve exatamente o mesmo nos dois backends.
"""

import os

import pytest
from fastapi.testclient import TestClient

import api.db as db
from api.main import app

ENDPOINTS = [
    "/api/saude",
    "/api/acuracia",
    "/api/acuracia/mensal",
    "/api/acuracia/recente",
    "/api/acuracia/terminais",
    "/api/acuracia/terminais?somente_suficiente=true",
    "/api/acuracia/terminal-horizonte",
    "/api/alertas",
    "/api/alertas/episodios",
    "/api/terminais",
    "/api/terminais/T01",
    "/api/terminais/T01/serie",
    "/api/terminais/T01/previsto-realizado?horizonte=0",
    "/api/base",
    "/api/base?versao=reconstruida&terminal=T01&horizonte=0",
    "/api/base?data_inicio=2025-08-01&data_fim=2025-08-03",
    "/api/qualidade",
    "/api/analise/fatores",
]


@pytest.fixture
def cliente_duckdb(monkeypatch, request):
    saida = request.getfixturevalue(request.param)
    monkeypatch.setattr(db, "DATABASE_URL", None)
    monkeypatch.setattr(db, "DUCKDB_PATH", saida / "rlcase.duckdb")
    return TestClient(app)


@pytest.mark.parametrize("cliente_duckdb", ["saida_mini"], indirect=True)
@pytest.mark.parametrize("caminho", ENDPOINTS)
def test_endpoints_respondem_nos_dados_mini(cliente_duckdb, caminho):
    r = cliente_duckdb.get(caminho)
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("cliente_duckdb", ["saida_mini"], indirect=True)
def test_erros_previsiveis(cliente_duckdb):
    assert cliente_duckdb.get("/api/terminais/T99").status_code == 404
    assert cliente_duckdb.get("/api/base?horizonte=8").status_code == 422
    assert cliente_duckdb.get("/api/base?versao=outra").status_code == 422
    assert cliente_duckdb.get("/api/base?limite=5000").status_code == 422


@pytest.mark.parametrize("cliente_duckdb", ["saida_mini"], indirect=True)
def test_base_mini(cliente_duckdb):
    consolidada = cliente_duckdb.get("/api/base").json()
    reconstruida = cliente_duckdb.get("/api/base?versao=reconstruida").json()
    assert reconstruida["total"] == 3 and consolidada["total"] == 2
    linha = next(x for x in consolidada["linhas"] if x["terminal"] == "T01")
    assert linha["run_id"] == "run_02" and linha["produtividade_media"] == 11.0
    assert len(linha) == 23


def test_banco_ausente_responde_503(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DATABASE_URL", None)
    monkeypatch.setattr(db, "DUCKDB_PATH", tmp_path / "nao_existe.duckdb")
    r = TestClient(app).get("/api/saude")
    assert r.status_code == 503 and "pipeline" in r.json()["detail"]


@pytest.mark.parametrize("cliente_duckdb", ["saida_real"], indirect=True)
def test_numeros_reais(cliente_duckdb):
    c = cliente_duckdb
    assert c.get("/api/saude").json()["linhas_base_reconstruida"] == 15647
    assert round(c.get("/api/acuracia").json()["geral"]["wape"], 4) == 0.2255
    ativos = {a["terminal"]: a["em_alerta_desde"] for a in c.get("/api/alertas").json()["ativos"]}
    assert ativos["T21"] == "2025-12-18" and ativos["T23"] == "2026-01-02"
    assert c.get("/api/acuracia/terminais?somente_suficiente=true").json()[0]["terminal"] == "T09"


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="defina TEST_DATABASE_URL para testar o Postgres")
def test_postgres_igual_ao_duckdb(monkeypatch, saida_mini):
    from pipeline.publicar import publicar

    arquivo = saida_mini / "rlcase.duckdb"
    contagens = publicar(TEST_DATABASE_URL, arquivo)
    assert contagens["core.base_reconstruida"] == 3
    publicar(TEST_DATABASE_URL, arquivo)  # publicar de novo não duplica nada

    cliente = TestClient(app)
    monkeypatch.setattr(db, "DATABASE_URL", None)
    monkeypatch.setattr(db, "DUCKDB_PATH", arquivo)
    via_duckdb = {e: cliente.get(e).json() for e in ENDPOINTS}
    monkeypatch.setattr(db, "DATABASE_URL", TEST_DATABASE_URL)
    via_postgres = {e: cliente.get(e).json() for e in ENDPOINTS}
    for e in ENDPOINTS:
        if e == "/api/saude":
            assert via_postgres[e]["backend"] == "postgres"
            via_postgres[e]["backend"] = via_duckdb[e]["backend"]
        assert via_postgres[e] == via_duckdb[e], e


def test_app_web_servido_pela_api():
    c = TestClient(app)
    r = c.get("/")
    assert r.status_code == 200 and "Monitor de Produtividade" in r.text
    for arquivo in ["/static/app.js", "/static/styles.css", "/static/vendor/echarts.min.js"]:
        assert c.get(arquivo).status_code == 200, arquivo
