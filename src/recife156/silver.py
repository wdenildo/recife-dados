"""Camada silver: roda sql/silver sobre os Parquet da bronze."""

from __future__ import annotations

import logging

import duckdb

from recife156.config import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, SQL_DIR, Caminhos
from recife156.sql_runner import executar_pasta

log = logging.getLogger(__name__)


def executar(caminhos: Caminhos) -> dict:
    arquivos = sorted(caminhos.bronze.glob("ano=*/chamados.parquet"))
    if not arquivos:
        raise FileNotFoundError(
            f"nenhum Parquet na bronze ({caminhos.bronze}). Rode a etapa bronze antes."
        )
    caminhos.silver.mkdir(parents=True, exist_ok=True)
    variaveis = {
        "bronze_glob": caminhos.bronze / "ano=*" / "chamados.parquet",
        "silver_parquet": caminhos.silver_parquet,
        "silver_estatisticas": caminhos.silver / "estatisticas.parquet",
        "lat_min": LAT_MIN,
        "lat_max": LAT_MAX,
        "lon_min": LON_MIN,
        "lon_max": LON_MAX,
    }
    with duckdb.connect() as con:
        executar_pasta(con, SQL_DIR / "silver", variaveis)
        cols = [d[0] for d in con.execute("SELECT * FROM silver_estatisticas").description]
        stats = dict(
            zip(cols, con.execute("SELECT * FROM silver_estatisticas").fetchone(), strict=True)
        )
    log.info(
        "silver: %s linhas na bronze, %s removidas por hash, %s versões antigas, %s na silver",
        stats["linhas_bronze"],
        stats["removidas_hash"],
        stats["removidas_versao_antiga"],
        stats["linhas_silver"],
    )
    return stats
