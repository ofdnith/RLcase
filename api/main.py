"""API de leitura dos resultados do pipeline.

Rodar localmente (depois de `python -m pipeline --do-zero`):
    uvicorn api.main:app --reload
Documentação interativa em http://localhost:8000/docs

A API só lê. Quem escreve no banco é o pipeline; assim uma falha na API nunca corrompe dados.
"""

import os
from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api import modelos as m
from api.db import BancoIndisponivel, backend, consultar

app = FastAPI(
    title="RLcase API",
    version="1.0.0",
    description="Acurácia, alertas e base da previsão de produtividade portuária.",
)

# Só leitura (GET), então liberar origens não expõe escrita. Restrinja com CORS_ORIGENS em produção.
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGENS", "*").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.exception_handler(BancoIndisponivel)
def _banco_indisponivel(_: Request, exc: BancoIndisponivel) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def _um(sql: str, params: dict | None = None) -> dict | None:
    linhas = consultar(sql, params)
    return linhas[0] if linhas else None


def _terminal_existe(terminal: str) -> None:
    if not _um("SELECT 1 AS ok FROM metrics.cobertura_terminal WHERE terminal = :terminal", {"terminal": terminal}):
        raise HTTPException(404, f"Terminal {terminal} não encontrado")


@app.get("/saude", response_model=m.Saude, tags=["operação"])
def saude():
    """Confere se o banco responde e se a carga tem o tamanho esperado."""
    linha = _um("""
        SELECT (SELECT count(*) FROM core.base_reconstruida) AS linhas_base_reconstruida,
               (SELECT count(*) FROM core.base_consolidada) AS linhas_base_consolidada,
               (SELECT max(date) FROM core.base_consolidada) AS ultima_data
    """)
    return {"status": "ok", "backend": backend(), **linha}


@app.get("/acuracia", response_model=m.Acuracia, tags=["acurácia"])
def acuracia():
    """Acurácia geral e por horizonte (D0 a D7), sobre a versão vigente de cada previsão."""
    return {
        "geral": _um("SELECT * FROM metrics.acuracia_geral"),
        "por_horizonte": consultar("SELECT * FROM metrics.acuracia_horizonte ORDER BY horizonte"),
    }


@app.get("/acuracia/terminais", response_model=list[m.MetricasTerminal], tags=["acurácia"])
def acuracia_terminais(
    somente_suficiente: bool = Query(False, description="Só terminais com pelo menos 30 pares"),
):
    """Ranking de terminais do pior para o melhor WAPE."""
    filtro = "WHERE amostra_suficiente" if somente_suficiente else ""
    return consultar(f"""
        SELECT * FROM metrics.acuracia_terminal {filtro}
        ORDER BY amostra_suficiente DESC, wape DESC NULLS LAST, terminal
    """)


@app.get("/acuracia/terminal-horizonte", response_model=list[m.MetricasTerminalHorizonte], tags=["acurácia"])
def acuracia_terminal_horizonte(terminal: str | None = None, horizonte: int | None = Query(None, ge=0, le=7)):
    """Matriz terminal × horizonte, com filtros opcionais."""
    return consultar("""
        SELECT * FROM metrics.acuracia_terminal_horizonte
        WHERE (CAST(:terminal AS VARCHAR) IS NULL OR terminal = :terminal)
          AND (CAST(:horizonte AS INTEGER) IS NULL OR horizonte = :horizonte)
        ORDER BY terminal, horizonte
    """, {"terminal": terminal, "horizonte": horizonte})


@app.get("/alertas", response_model=m.Alertas, tags=["alertas"])
def alertas():
    """Terminais em alerta na data mais recente, desde quando e com quais parâmetros."""
    return {
        "data_referencia": _um("SELECT max(date) AS d FROM alerts.wape_diario")["d"],
        "parametros": _um("SELECT * FROM alerts.parametros"),
        "ativos": consultar("SELECT * FROM alerts.ativos ORDER BY em_alerta_desde, terminal"),
    }


@app.get("/alertas/episodios", response_model=list[m.Episodio], tags=["alertas"])
def alertas_episodios(terminal: str | None = None):
    """Histórico de todos os períodos em alerta (inclusive os já encerrados)."""
    return consultar("""
        SELECT * FROM alerts.episodios
        WHERE CAST(:terminal AS VARCHAR) IS NULL OR terminal = :terminal
        ORDER BY inicio DESC, terminal
    """, {"terminal": terminal})


@app.get("/terminais", response_model=list[m.TerminalResumo], tags=["terminais"])
def terminais():
    """Lista de terminais com WAPE e se estão em alerta hoje."""
    return consultar("""
        SELECT c.terminal, a.wape, coalesce(a.n, 0) AS n,
               coalesce(a.amostra_suficiente, false) AS amostra_suficiente,
               (al.terminal IS NOT NULL) AS em_alerta
        FROM metrics.cobertura_terminal c
        LEFT JOIN metrics.acuracia_terminal a USING (terminal)
        LEFT JOIN alerts.ativos al USING (terminal)
        ORDER BY c.terminal
    """)


@app.get("/terminais/{terminal}", response_model=m.TerminalDetalhe, tags=["terminais"])
def terminal_detalhe(terminal: str):
    """Tudo sobre um terminal: acurácia, por horizonte, cobertura dos dados e alertas."""
    _terminal_existe(terminal)
    p = {"terminal": terminal}
    return {
        "terminal": terminal,
        "acuracia": _um("SELECT * FROM metrics.acuracia_terminal WHERE terminal = :terminal", p),
        "por_horizonte": consultar(
            "SELECT * FROM metrics.acuracia_terminal_horizonte WHERE terminal = :terminal ORDER BY horizonte", p),
        "cobertura": _um("SELECT * FROM metrics.cobertura_terminal WHERE terminal = :terminal", p),
        "alerta": _um("SELECT * FROM alerts.ativos WHERE terminal = :terminal", p),
        "episodios": consultar("SELECT * FROM alerts.episodios WHERE terminal = :terminal ORDER BY inicio DESC", p),
    }


@app.get("/terminais/{terminal}/serie", response_model=list[m.PontoSerie], tags=["terminais"])
def terminal_serie(terminal: str, data_inicio: date | None = None, data_fim: date | None = None):
    """WAPE móvel diário (14 dias recentes × 60 de base) usado pela regra de alerta."""
    _terminal_existe(terminal)
    return consultar("""
        SELECT date, wape_recente, wape_base, vies_pct_recente, n_recente, n_base, em_alerta
        FROM alerts.wape_diario
        WHERE terminal = :terminal
          AND (CAST(:data_inicio AS DATE) IS NULL OR date >= :data_inicio)
          AND (CAST(:data_fim AS DATE) IS NULL OR date <= :data_fim)
        ORDER BY date
    """, {"terminal": terminal, "data_inicio": data_inicio, "data_fim": data_fim})


@app.get("/base", response_model=m.PaginaBase, tags=["base"])
def base(
    versao: Literal["consolidada", "reconstruida"] = Query(
        "consolidada", description="consolidada = versão vigente; reconstruida = todas as versões (15.647)"),
    terminal: str | None = None,
    horizonte: int | None = Query(None, ge=0, le=7),
    data_inicio: date | None = None,
    data_fim: date | None = None,
    limite: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """Linhas da base, paginadas. Para extração completa use os arquivos do pipeline."""
    tabela = {"consolidada": "core.base_consolidada", "reconstruida": "core.base_reconstruida"}[versao]
    filtros = """
        WHERE (CAST(:terminal AS VARCHAR) IS NULL OR terminal = :terminal)
          AND (CAST(:horizonte AS INTEGER) IS NULL OR horizonte = :horizonte)
          AND (CAST(:data_inicio AS DATE) IS NULL OR date >= :data_inicio)
          AND (CAST(:data_fim AS DATE) IS NULL OR date <= :data_fim)
    """
    p = {"terminal": terminal, "horizonte": horizonte, "data_inicio": data_inicio, "data_fim": data_fim}
    total = _um(f"SELECT count(*) AS n FROM {tabela} {filtros}", p)["n"]
    linhas = consultar(
        f"SELECT * FROM {tabela} {filtros} ORDER BY date, terminal, horizonte, run_id LIMIT :limite OFFSET :offset",
        {**p, "limite": limite, "offset": offset},
    )
    return {"versao": versao, "total": total, "limite": limite, "offset": offset, "linhas": linhas}


@app.get("/qualidade", response_model=m.Qualidade, tags=["qualidade"])
def qualidade():
    """Resultado das checagens de qualidade da última carga e números de consistência entre fontes."""
    return {
        "checagens": consultar("SELECT * FROM quality.checagens ORDER BY fase, nivel, nome"),
        "consistencia": consultar("SELECT * FROM quality.consistencia"),
    }


@app.get("/analise/fatores", response_model=m.Analise, tags=["análise"])
def analise_fatores():
    """O que explica o erro: WAPE por faixa de cada fator e a amplitude entre a melhor e a pior faixa."""
    return {
        "amplitude": consultar("SELECT * FROM analysis.amplitude_por_fator ORDER BY amplitude DESC NULLS LAST"),
        "faixas": consultar("SELECT * FROM analysis.erro_por_fator ORDER BY fator, ordem"),
    }
