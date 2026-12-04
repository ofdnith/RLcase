"""Ingestão na camada raw: lê os arquivos de um lote e acrescenta em raw.<fonte>.

Idempotência na entrada: cada arquivo é identificado pelo hash SHA-256 do conteúdo. Um arquivo que
já foi carregado (mesmo conteúdo, qualquer nome ou lote) é ignorado.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import duckdb

# fonte -> (padrão de arquivo dentro do lote, SELECT que lê o arquivo como texto)
LEITURAS = {
    "terminais": ("controle/terminais.csv", "SELECT terminal_id, codigo_terminal FROM read_csv('{f}', "
                  "header = true, all_varchar = true)"),
    "execucoes": ("controle/execucoes.csv", "SELECT run_id, ingestion_ts, source FROM read_csv('{f}', "
                  "header = true, all_varchar = true)"),
    "previsao": ("previsao/*.csv", "SELECT date, terminal, horizonte, run_id, produtividade_media, horas, "
                 "unload_count FROM read_csv('{f}', header = true, delim = ',', all_varchar = true)"),
    "realizado": ("realizado/*.jsonl", """
        SELECT chave.data_alvo_epoch_ms, chave.terminal_id, chave.data_emissao_previsao,
               metricas.produtividade_real, metricas.avg_idle_time_hours, ingestion_ts
        FROM read_json('{f}', format = 'newline_delimited', columns = {{
            chave: 'STRUCT(data_alvo_epoch_ms VARCHAR, terminal_id VARCHAR, data_emissao_previsao VARCHAR)',
            metricas: 'STRUCT(produtividade_real VARCHAR, avg_idle_time_hours VARCHAR)',
            ingestion_ts: 'VARCHAR'}})"""),
    "fila_porto": ("fila_porto/*.csv", "SELECT date, terminal, horizonte, run_id, metrica, valor "
                   "FROM read_csv('{f}', header = true, all_varchar = true)"),
    "indicadores_porto": ("indicadores_porto/ano=*/mes=*/*.csv", """
        SELECT date, terminal, horizonte, run_id, saldo_fiscal_ponderado_descarga,
               "indice_descarga_porto_d-1", indice_descarga_porto_d1, ano, mes
        FROM read_csv('{f}', header = true, delim = ';', all_varchar = true, hive_partitioning = true)"""),
    "chuva": ("clima/*.parquet", "SELECT data::VARCHAR, cod_terminal::VARCHAR, horizonte::VARCHAR, "
              "run_id::VARCHAR, referencia::VARCHAR, chuva_mm::VARCHAR FROM read_parquet('{f}')"),
}


@dataclass
class Carga:
    carga: int
    fonte: str
    arquivo: str
    linhas: int


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def carregar_lote(con: duckdb.DuckDBPyConnection, pasta: Path) -> tuple[list[Carga], int]:
    """Carrega os arquivos novos de `pasta`. Retorna (cargas novas, arquivos ignorados por já existirem)."""
    novas, ignorados = [], 0
    for fonte, (padrao, leitura) in LEITURAS.items():
        for arquivo in sorted(pasta.glob(padrao)):
            hash_ = _sha256(arquivo)
            if con.execute("SELECT 1 FROM raw.cargas WHERE hash_sha256 = ?", [hash_]).fetchone():
                ignorados += 1
                continue
            carga = con.execute("SELECT coalesce(max(carga), 0) + 1 FROM raw.cargas").fetchone()[0]
            con.execute(f"INSERT INTO raw.{fonte} SELECT *, {carga} FROM ({leitura.format(f=arquivo.as_posix())})")
            linhas = con.execute(f"SELECT count(*) FROM raw.{fonte} WHERE _carga = ?", [carga]).fetchone()[0]
            relativo = arquivo.relative_to(pasta).as_posix()
            con.execute("INSERT INTO raw.cargas VALUES (?, ?, ?, ?, ?, ?)",
                        [carga, fonte, relativo, hash_, linhas, pasta.name])
            novas.append(Carga(carga, fonte, relativo, linhas))
    return novas, ignorados
