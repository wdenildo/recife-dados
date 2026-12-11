"""Qualidade da gold real. Pula se o pipeline ainda não rodou nesta máquina."""

from __future__ import annotations

import duckdb
import pytest

from recife156.config import DATA_INICIO_ESCOPO, caminhos_padrao

pytestmark = pytest.mark.gold

GOLD = caminhos_padrao().gold_db

DIMENSOES = {
    "dim_data": "data_key",
    "dim_servico": "servico_key",
    "dim_bairro": "bairro_key",
    "dim_situacao": "situacao_key",
}
FKS = [
    ("servico_key", "dim_servico", "servico_key"),
    ("bairro_key", "dim_bairro", "bairro_key"),
    ("situacao_key", "dim_situacao", "situacao_key"),
    ("data_demanda_key", "dim_data", "data_key"),
    ("data_ult_situacao_key", "dim_data", "data_key"),
]


@pytest.fixture(scope="module")
def con():
    if not GOLD.exists():
        pytest.skip(f"gold não encontrada em {GOLD}; rode `make all` antes")
    conexao = duckdb.connect(str(GOLD), read_only=True)
    yield conexao
    conexao.close()


def _um(con, sql):
    return con.execute(sql).fetchone()[0]


def test_fato_tem_linhas(con):
    assert _um(con, "SELECT count(*) FROM fato_chamado") > 0


@pytest.mark.parametrize(("tabela", "chave"), DIMENSOES.items())
def test_chave_unica_e_nao_nula_nas_dimensoes(con, tabela, chave):
    total, distintos, nulos = con.execute(
        f"SELECT count(*), count(DISTINCT {chave}), count(*) - count({chave}) FROM {tabela}"
    ).fetchone()
    assert nulos == 0
    assert total == distintos


@pytest.mark.parametrize(("coluna", "dim", "chave_dim"), FKS)
def test_sem_fk_orfa_e_sem_nulo_na_fato(con, coluna, dim, chave_dim):
    assert _um(con, f"SELECT count(*) FROM fato_chamado WHERE {coluna} IS NULL") == 0
    orfas = _um(
        con,
        f"SELECT count(*) FROM fato_chamado f "
        f"LEFT JOIN {dim} d ON d.{chave_dim} = f.{coluna} WHERE d.{chave_dim} IS NULL",
    )
    assert orfas == 0


def test_datas_dentro_do_escopo(con):
    minimo, maximo = con.execute(
        "SELECT min(d.data), max(d.data) FROM fato_chamado f "
        "JOIN dim_data d ON d.data_key = f.data_demanda_key"
    ).fetchone()
    hoje = _um(con, "SELECT current_date")
    assert minimo >= DATA_INICIO_ESCOPO
    assert maximo <= hoje
    fora = _um(
        con,
        f"SELECT count(*) FROM dim_data WHERE data_key <> -1 AND "
        f"(data < DATE '{DATA_INICIO_ESCOPO}' OR data > current_date)",
    )
    assert fora == 0


def test_dias_ate_ult_situacao_nao_negativo(con):
    assert _um(con, "SELECT count(*) FROM fato_chamado WHERE dias_ate_ult_situacao < 0") == 0


def test_agregado_reconcilia_com_fato(con):
    assert _um(con, "SELECT sum(qtd_chamados) FROM agg_chamados_bairro_mes") == _um(
        con, "SELECT count(*) FROM fato_chamado"
    )
