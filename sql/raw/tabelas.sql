-- Camada raw: cópia fiel das fontes, só com acréscimo (append-only). Tudo como texto, sem interpretar.
-- Cada linha carrega a carga de origem (_carga). Nada é apagado: reprocessamentos e reenvios
-- viram novas linhas, e as camadas seguintes decidem qual versão vale.
CREATE SCHEMA IF NOT EXISTS raw;

-- Registro de cargas: um arquivo (identificado pelo hash do conteúdo) é carregado uma única vez.
CREATE TABLE IF NOT EXISTS raw.cargas (
    carga        INTEGER PRIMARY KEY,   -- ordem de chegada (1, 2, 3...)
    fonte        VARCHAR,
    arquivo      VARCHAR,               -- caminho relativo dentro do lote
    hash_sha256  VARCHAR UNIQUE,
    linhas       BIGINT,
    lote         VARCHAR
);

CREATE TABLE IF NOT EXISTS raw.previsao (
    date VARCHAR, terminal VARCHAR, horizonte VARCHAR, run_id VARCHAR,
    produtividade_media VARCHAR, horas VARCHAR, unload_count VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.realizado (
    data_alvo_epoch_ms VARCHAR, terminal_id VARCHAR, data_emissao_previsao VARCHAR,
    produtividade_real VARCHAR, avg_idle_time_hours VARCHAR, ingestion_ts VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.fila_porto (
    date VARCHAR, terminal VARCHAR, horizonte VARCHAR, run_id VARCHAR,
    metrica VARCHAR, valor VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.indicadores_porto (
    date VARCHAR, terminal VARCHAR, horizonte VARCHAR, run_id VARCHAR,
    saldo_fiscal_ponderado_descarga VARCHAR, "indice_descarga_porto_d-1" VARCHAR,
    indice_descarga_porto_d1 VARCHAR, ano VARCHAR, mes VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.chuva (
    data VARCHAR, cod_terminal VARCHAR, horizonte VARCHAR, run_id VARCHAR,
    referencia VARCHAR, chuva_mm VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.execucoes (
    run_id VARCHAR, ingestion_ts VARCHAR, source VARCHAR, _carga INTEGER);

CREATE TABLE IF NOT EXISTS raw.terminais (
    terminal_id VARCHAR, codigo_terminal VARCHAR, _carga INTEGER);
