"""Checagens de dados que rodam no fim do pipeline.

Cada regra é uma consulta que conta violações. Qualquer contagem diferente de
zero derruba o pipeline com a lista do que falhou.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import duckdb

from recife156.config import DATA_INICIO_ESCOPO, LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, Caminhos

log = logging.getLogger(__name__)


class ChecagemFalhou(RuntimeError):
    pass


@dataclass(frozen=True)
class Regra:
    nome: str
    sql: str  # devolve uma única contagem de violações


DIMENSOES = {
    "dim_data": "data_key",
    "dim_servico": "servico_key",
    "dim_bairro": "bairro_key",
    "dim_situacao": "situacao_key",
}

FKS = {
    "servico_key": ("dim_servico", "servico_key"),
    "bairro_key": ("dim_bairro", "bairro_key"),
    "situacao_key": ("dim_situacao", "situacao_key"),
    "data_demanda_key": ("dim_data", "data_key"),
    "data_ult_situacao_key": ("dim_data", "data_key"),
}


def regras() -> list[Regra]:
    inicio = DATA_INICIO_ESCOPO.isoformat()
    lista = [Regra("fato_chamado não está vazia", "SELECT (count(*) = 0)::INT FROM fato_chamado")]

    for tabela, chave in DIMENSOES.items():
        lista.append(
            Regra(
                f"{tabela}.{chave} é única e não nula",
                f"SELECT (count(*) - count(DISTINCT {chave})) + count(*) FILTER "
                f"(WHERE {chave} IS NULL) FROM {tabela}",
            )
        )
    lista.append(
        Regra(
            "fato_chamado.chamado_key é única",
            "SELECT count(*) - count(DISTINCT chamado_key) FROM fato_chamado",
        )
    )
    for coluna, (dim, chave_dim) in FKS.items():
        lista.append(
            Regra(
                f"fato_chamado.{coluna} não é nula",
                f"SELECT count(*) FROM fato_chamado WHERE {coluna} IS NULL",
            )
        )
        lista.append(
            Regra(
                f"fato_chamado.{coluna} sem órfãos em {dim}",
                f"SELECT count(*) FROM fato_chamado f "
                f"ANTI JOIN {dim} d ON d.{chave_dim} = f.{coluna}",
            )
        )
    lista += [
        Regra(
            "toda demanda tem data conhecida",
            "SELECT count(*) FROM fato_chamado WHERE data_demanda_key = -1",
        ),
        Regra(
            f"datas de demanda entre {inicio} e hoje",
            f"SELECT count(*) FROM fato_chamado f "
            f"JOIN dim_data d ON d.data_key = f.data_demanda_key "
            f"WHERE d.data < DATE '{inicio}' OR d.data > current_date",
        ),
        Regra(
            f"dim_data só tem datas entre {inicio} e hoje",
            f"SELECT count(*) FROM dim_data WHERE data_key <> -1 "
            f"AND (data < DATE '{inicio}' OR data > current_date)",
        ),
        Regra(
            "dias_ate_ult_situacao >= 0 ou nulo",
            "SELECT count(*) FROM fato_chamado WHERE dias_ate_ult_situacao < 0",
        ),
        Regra(
            "coordenadas dentro da faixa do Recife",
            f"SELECT count(*) FROM fato_chamado WHERE "
            f"latitude NOT BETWEEN {LAT_MIN} AND {LAT_MAX} "
            f"OR longitude NOT BETWEEN {LON_MIN} AND {LON_MAX} "
            f"OR (latitude IS NULL) <> (longitude IS NULL)",
        ),
        Regra(
            "chamado_hash é único na fato",
            "SELECT count(*) - count(DISTINCT chamado_hash) FROM fato_chamado",
        ),
        Regra(
            "fato reconcilia com a silver no escopo",
            f"SELECT abs((SELECT count(*) FROM fato_chamado) - (SELECT count(*) FROM "
            f"read_parquet(getvariable('silver_parquet')) WHERE data_demanda BETWEEN "
            f"DATE '{inicio}' AND current_date))",
        ),
        Regra(
            "agregado por bairro e mês soma o total da fato",
            "SELECT abs((SELECT sum(qtd_chamados) FROM agg_chamados_bairro_mes) - "
            "(SELECT count(*) FROM fato_chamado))",
        ),
        Regra(
            "toda situação da fato é conhecida",
            "SELECT count(*) FROM fato_chamado WHERE situacao_key = -1",
        ),
        Regra(
            "meta_ingestao tem pelo menos um ano",
            "SELECT (count(*) = 0)::INT FROM meta_ingestao",
        ),
    ]
    return lista


def checar(caminhos: Caminhos) -> list[tuple[str, int]]:
    if not caminhos.gold_db.exists():
        raise ChecagemFalhou(f"gold não encontrada em {caminhos.gold_db}. Rode a etapa gold antes.")
    resultados: list[tuple[str, int]] = []
    with duckdb.connect(str(caminhos.gold_db), read_only=True) as con:
        con.execute("SET VARIABLE silver_parquet = ?", [caminhos.silver_parquet.as_posix()])
        for regra in regras():
            try:
                violacoes = int(con.execute(regra.sql).fetchone()[0] or 0)
            except duckdb.Error as exc:
                raise ChecagemFalhou(f"erro ao avaliar '{regra.nome}': {exc}") from exc
            resultados.append((regra.nome, violacoes))
            log.info("  [%s] %s", "ok" if violacoes == 0 else f"FALHOU: {violacoes}", regra.nome)

    falhas = [(nome, n) for nome, n in resultados if n]
    if falhas:
        detalhe = "\n".join(f"  - {nome}: {n} violação(ões)" for nome, n in falhas)
        raise ChecagemFalhou(f"{len(falhas)} checagem(ns) falharam:\n{detalhe}")
    log.info("checagens: %d regras, todas ok", len(resultados))
    return resultados
