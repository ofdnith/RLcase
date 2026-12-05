"""API de leitura dos resultados do pipeline.

Rodar localmente (depois de `python -m pipeline --do-zero`):
    uvicorn api.main:app --reload
App web em http://localhost:8000 e documentação interativa da API em http://localhost:8000/docs

A API só lê. Quem escreve no banco é o pipeline; assim uma falha na API nunca corrompe dados.
"""

import os
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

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


api = APIRouter(prefix="/api")
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@app.exception_handler(BancoIndisponivel)
def _banco_indisponivel(_: Request, exc: BancoIndisponivel) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def _um(sql: str, params: dict | None = None) -> dict | None:
    linhas = consultar(sql, params)
    return linhas[0] if linhas else None


def _terminal_existe(terminal: str) -> None:
    if not _um("SELECT 1 AS ok FROM metrics.cobertura_terminal WHERE terminal = :terminal", {"terminal": terminal}):
        raise HTTPException(404, f"Terminal {terminal} não encontrado")


@api.get("/saude", response_model=m.Saude, tags=["operação"])
def saude():
    """Confere se o banco responde e se a carga tem o tamanho esperado."""
    linha = _um("""
        SELECT (SELECT count(*) FROM core.base_reconstruida) AS linhas_base_reconstruida,
               (SELECT count(*) FROM core.base_consolidada) AS linhas_base_consolidada,
               (SELECT max(date) FROM core.base_consolidada) AS ultima_data
    """)
    return {"status": "ok", "backend": backend(), **linha}


@api.get("/acuracia", response_model=m.Acuracia, tags=["acurácia"])
def acuracia():
    """Acurácia geral e por horizonte (D0 a D7), sobre a versão vigente de cada previsão."""
    return {
        "geral": _um("SELECT * FROM metrics.acuracia_geral"),
        "por_horizonte": consultar("SELECT * FROM metrics.acuracia_horizonte ORDER BY horizonte"),
    }


@api.get("/acuracia/mensal", response_model=list[m.MetricasMes], tags=["acurácia"])
def acuracia_mensal():
    """Erro mês a mês: mostra se o modelo está piorando com o tempo (deriva)."""
    return consultar("""
        SELECT CAST(date_trunc('month', date) AS DATE) AS mes, count(*) AS n,
               sum(erro_abs) / nullif(sum(realizado), 0) AS wape,
               sum(erro) / nullif(sum(realizado), 0) AS vies_pct
        FROM metrics.validos
        GROUP BY 1 ORDER BY 1
    """)


@api.get("/acuracia/recente", response_model=m.AcuraciaRecente, tags=["acurácia"])
def acuracia_recente():
    """Erro geral dos últimos 14 dias contra os 60 dias anteriores (a mesma janela da regra de alerta)."""
    return _um("""
        WITH ref AS (SELECT max(date) AS d FROM metrics.validos),
        janelas AS (
            SELECT v.*, CASE WHEN v.date > ref.d - INTERVAL '14 days' THEN 'recente'
                             WHEN v.date > ref.d - INTERVAL '74 days' THEN 'base' END AS janela
            FROM metrics.validos v, ref
        )
        SELECT (SELECT d FROM ref) AS data_referencia,
               sum(erro_abs) FILTER (WHERE janela = 'recente')
                   / nullif(sum(realizado) FILTER (WHERE janela = 'recente'), 0) AS wape_recente,
               sum(erro_abs) FILTER (WHERE janela = 'base')
                   / nullif(sum(realizado) FILTER (WHERE janela = 'base'), 0) AS wape_base,
               sum(erro) FILTER (WHERE janela = 'recente')
                   / nullif(sum(realizado) FILTER (WHERE janela = 'recente'), 0) AS vies_pct_recente,
               count(*) FILTER (WHERE janela = 'recente') AS n_recente
        FROM janelas
    """)


@api.get("/acuracia/terminais", response_model=list[m.MetricasTerminal], tags=["acurácia"])
def acuracia_terminais(
    somente_suficiente: bool = Query(False, description="Só terminais com pelo menos 30 pares"),
):
    """Ranking de terminais do pior para o melhor WAPE."""
    filtro = "WHERE amostra_suficiente" if somente_suficiente else ""
    return consultar(f"""
        SELECT * FROM metrics.acuracia_terminal {filtro}
        ORDER BY amostra_suficiente DESC, wape DESC NULLS LAST, terminal
    """)


@api.get("/acuracia/terminal-horizonte", response_model=list[m.MetricasTerminalHorizonte], tags=["acurácia"])
def acuracia_terminal_horizonte(terminal: str | None = None, horizonte: int | None = Query(None, ge=0, le=7)):
    """Matriz terminal × horizonte, com filtros opcionais."""
    return consultar("""
        SELECT * FROM metrics.acuracia_terminal_horizonte
        WHERE (CAST(:terminal AS VARCHAR) IS NULL OR terminal = :terminal)
          AND (CAST(:horizonte AS INTEGER) IS NULL OR horizonte = :horizonte)
        ORDER BY terminal, horizonte
    """, {"terminal": terminal, "horizonte": horizonte})


@api.get("/alertas", response_model=m.Alertas, tags=["alertas"])
def alertas():
    """Terminais em alerta na data mais recente, desde quando e com quais parâmetros."""
    return {
        "data_referencia": _um("SELECT max(date) AS d FROM alerts.wape_diario")["d"],
        "parametros": _um("SELECT * FROM alerts.parametros"),
        "ativos": consultar("SELECT * FROM alerts.ativos ORDER BY em_alerta_desde, terminal"),
        "cronicos": consultar("SELECT * FROM alerts.cronicos_ativos ORDER BY wape_recente DESC, terminal"),
    }


@api.get("/alertas/episodios", response_model=list[m.Episodio], tags=["alertas"])
def alertas_episodios(terminal: str | None = None):
    """Histórico de todos os períodos em alerta (inclusive os já encerrados)."""
    return consultar("""
        SELECT * FROM alerts.episodios
        WHERE CAST(:terminal AS VARCHAR) IS NULL OR terminal = :terminal
        ORDER BY inicio DESC, terminal
    """, {"terminal": terminal})


@api.get("/terminais", response_model=list[m.TerminalResumo], tags=["terminais"])
def terminais():
    """Lista de terminais com WAPE e se estão em alerta (degradação ou erro crônico) hoje."""
    return consultar("""
        SELECT c.terminal, a.wape, a.vies_pct, coalesce(a.n, 0) AS n,
               coalesce(a.amostra_suficiente, false) AS amostra_suficiente,
               (al.terminal IS NOT NULL) AS em_alerta, al.em_alerta_desde,
               w.wape_recente, w.wape_base, w.n_recente,
               (cr.terminal IS NOT NULL) AS em_erro_cronico, cr.em_alerta_desde AS erro_cronico_desde,
               cr.motivo AS motivo_cronico
        FROM metrics.cobertura_terminal c
        LEFT JOIN metrics.acuracia_terminal a USING (terminal)
        LEFT JOIN alerts.ativos al USING (terminal)
        LEFT JOIN alerts.cronicos_ativos cr USING (terminal)
        LEFT JOIN alerts.wape_diario w
               ON w.terminal = c.terminal AND w.date = (SELECT max(date) FROM alerts.wape_diario)
        ORDER BY c.terminal
    """)


@api.get("/terminais/{terminal}", response_model=m.TerminalDetalhe, tags=["terminais"])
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
        "erro_cronico": _um("SELECT * FROM alerts.cronicos_ativos WHERE terminal = :terminal", p),
        "episodios_cronico": consultar(
            "SELECT * FROM alerts.episodios_cronico WHERE terminal = :terminal ORDER BY inicio DESC", p),
    }


@api.get("/terminais/{terminal}/serie", response_model=list[m.PontoSerie], tags=["terminais"])
def terminal_serie(terminal: str, data_inicio: date | None = None, data_fim: date | None = None):
    """WAPE móvel diário (14 dias recentes × 60 de base) usado pela regra de alerta."""
    _terminal_existe(terminal)
    return consultar("""
        SELECT w.date, w.wape_recente, w.wape_base, w.vies_pct_recente, w.n_recente, w.n_base, w.em_alerta,
               c.wape_geral, c.em_alerta_cronico
        FROM alerts.wape_diario w
        LEFT JOIN alerts.cronico_diario c USING (terminal, date)
        WHERE terminal = :terminal
          AND (CAST(:data_inicio AS DATE) IS NULL OR date >= :data_inicio)
          AND (CAST(:data_fim AS DATE) IS NULL OR date <= :data_fim)
        ORDER BY date
    """, {"terminal": terminal, "data_inicio": data_inicio, "data_fim": data_fim})


@api.get("/terminais/{terminal}/previsto-realizado", response_model=list[m.PontoPrevistoRealizado],
         tags=["terminais"])
def terminal_previsto_realizado(terminal: str, horizonte: int = Query(1, ge=0, le=7)):
    """Previsão vigente e produtividade realizada, dia a dia, para um horizonte."""
    _terminal_existe(terminal)
    return consultar("""
        SELECT date, previsto, realizado, status
        FROM metrics.pares
        WHERE terminal = :terminal AND horizonte = :horizonte
        ORDER BY date
    """, {"terminal": terminal, "horizonte": horizonte})


@api.get("/base", response_model=m.PaginaBase, tags=["base"])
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


@api.get("/qualidade", response_model=m.Qualidade, tags=["qualidade"])
def qualidade():
    """Resultado das checagens de qualidade da última carga e números de consistência entre fontes."""
    return {
        "checagens": consultar("SELECT * FROM quality.checagens ORDER BY fase, nivel, nome"),
        "consistencia": consultar("SELECT * FROM quality.consistencia"),
    }


@api.get("/analise/fatores", response_model=m.Analise, tags=["análise"])
def analise_fatores():
    """O que explica o erro: WAPE por faixa de cada fator e a amplitude entre a melhor e a pior faixa."""
    return {
        "amplitude": consultar("SELECT * FROM analysis.amplitude_por_fator ORDER BY amplitude DESC NULLS LAST"),
        "faixas": consultar("SELECT * FROM analysis.erro_por_fator ORDER BY fator, ordem"),
    }


app.include_router(api)

# App web: arquivos estáticos (HTML, CSS, JS) servidos pela própria API, na raiz.
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def pagina_inicial():
        return FileResponse(WEB_DIR / "index.html")
