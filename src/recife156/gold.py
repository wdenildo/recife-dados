"""Camada gold: modelo estrela em DuckDB, com cópia em Parquet."""

from __future__ import annotations

import logging
import os

import duckdb

from recife156.config import DATA_INICIO_ESCOPO, SQL_DIR, Caminhos
from recife156.sql_runner import executar_pasta, literal

log = logging.getLogger(__name__)

TABELAS_EXPORTADAS = (
    "dim_data",
    "dim_servico",
    "dim_bairro",
    "dim_situacao",
    "fato_chamado",
    "agg_chamados_bairro_mes",
    "agg_tempo_servico",
    "agg_situacao_rpa",
    "meta_ingestao",
    "meta_silver",
    "meta_gold",
)


def executar(caminhos: Caminhos) -> dict:
    if not caminhos.silver_parquet.exists():
        raise FileNotFoundError(
            f"silver não encontrada em {caminhos.silver_parquet}. Rode a etapa silver antes."
        )
    caminhos.gold.mkdir(parents=True, exist_ok=True)
    caminhos.gold_parquet.mkdir(parents=True, exist_ok=True)

    # constrói num arquivo temporário e troca no fim: quem estiver lendo a gold
    # (o painel, por exemplo) nunca vê um banco pela metade
    tmp = caminhos.gold_db.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    variaveis = {
        "silver_parquet": caminhos.silver_parquet,
        "silver_estatisticas": caminhos.silver / "estatisticas.parquet",
        "manifestos_glob": caminhos.bronze / "ano=*" / "manifesto.json",
        "data_inicio": DATA_INICIO_ESCOPO.isoformat(),
    }
    with duckdb.connect(str(tmp)) as con:
        executar_pasta(con, SQL_DIR / "gold", variaveis)
        contagens = {}
        for tabela in TABELAS_EXPORTADAS:
            destino = caminhos.gold_parquet / f"{tabela}.parquet"
            con.execute(f"COPY {tabela} TO {literal(destino)} (FORMAT parquet, COMPRESSION zstd)")
            contagens[tabela] = con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]
        con.execute("CHECKPOINT")
    os.replace(tmp, caminhos.gold_db)
    log.info("gold: %s", ", ".join(f"{k}={v}" for k, v in contagens.items()))
    return contagens
