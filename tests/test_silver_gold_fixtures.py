"""Silver, gold e checagens rodando sobre as fixtures fictícias."""

from __future__ import annotations

from datetime import date

import duckdb
import pytest

from recife156 import checks, gold, silver


@pytest.fixture
def silver_pronta(bronze_pronta):
    stats = silver.executar(bronze_pronta)
    return bronze_pronta, stats


def _linhas(caminho, where="TRUE"):
    with duckdb.connect() as con:
        rel = con.execute(f"SELECT * FROM read_parquet('{caminho}') WHERE {where}")
        cols = [d[0] for d in rel.description]
        return [dict(zip(cols, r, strict=True)) for r in rel.fetchall()]


def test_estatisticas_da_deduplicacao(silver_pronta):
    _, stats = silver_pronta
    assert stats["linhas_bronze"] == 10
    assert stats["removidas_hash"] == 1  # mesma linha com acento/espaços diferentes
    assert stats["removidas_versao_antiga"] == 1  # chamado de 2025 atualizado em 2026
    assert stats["linhas_silver"] == 8


def test_trim_e_padronizacao_de_texto(silver_pronta):
    caminhos, _ = silver_pronta
    varzea = _linhas(caminhos.silver_parquet, "bairro_chave = 'VARZEA'")
    assert len(varzea) == 1
    assert varzea[0]["numero"] == "10"
    assert varzea[0]["logradouro"] == "RUA Exemplo Um"
    assert varzea[0]["bairro_nome"] in {"Várzea", "VARZEA"}
    assert isinstance(varzea[0]["data_demanda"], date)
    assert varzea[0]["grupo_servico_codigo"] == 2


def test_coordenada_fora_do_recife_vira_nulo(silver_pronta):
    caminhos, _ = silver_pronta
    [linha] = _linhas(caminhos.silver_parquet, "bairro_chave = 'BOA VIAGEM' AND servico_codigo = 7")
    assert linha["latitude"] is None and linha["longitude"] is None
    assert linha["coordenada_descartada"] is True


def test_coordenada_com_virgula_decimal(silver_pronta):
    caminhos, _ = silver_pronta
    [linha] = _linhas(caminhos.silver_parquet, "servico_codigo = 9 AND data_demanda = '2025-07-07'")
    assert linha["latitude"] == pytest.approx(-8.07)
    assert linha["longitude"] == pytest.approx(-34.90)
    assert linha["dias_ate_ult_situacao"] == 13


def test_versao_mais_recente_do_chamado_prevalece(silver_pronta):
    caminhos, _ = silver_pronta
    [linha] = _linhas(caminhos.silver_parquet, "bairro_chave = 'CASA AMARELA'")
    assert linha["situacao"] == "ATENDIDA"
    assert linha["_ano_recurso"] == 2026
    assert linha["dias_ate_ult_situacao"] == 45


def test_datas_invertidas_viram_nulo(silver_pronta):
    caminhos, _ = silver_pronta
    [linha] = _linhas(caminhos.silver_parquet, "data_demanda = '2026-03-10'")
    assert linha["dias_ate_ult_situacao"] is None
    assert linha["datas_inconsistentes"] is True


def test_rpa_invalida_vira_nulo(silver_pronta):
    caminhos, _ = silver_pronta
    [linha] = _linhas(caminhos.silver_parquet, "bairro_chave = 'IBURA'")
    assert linha["rpa"] is None


def test_hash_unico_na_silver(silver_pronta):
    caminhos, _ = silver_pronta
    linhas = _linhas(caminhos.silver_parquet)
    assert len({r["hash_linha"] for r in linhas}) == len(linhas)


@pytest.fixture
def gold_pronta(silver_pronta):
    caminhos, _ = silver_pronta
    contagens = gold.executar(caminhos)
    return caminhos, contagens


def test_gold_respeita_escopo_e_passa_nas_checagens(gold_pronta):
    caminhos, contagens = gold_pronta
    assert contagens["fato_chamado"] == 7  # o chamado aberto em 2023 fica fora
    resultados = checks.checar(caminhos)
    assert all(n == 0 for _, n in resultados)
    assert (caminhos.gold_parquet / "fato_chamado.parquet").exists()


def test_dim_data_em_portugues(gold_pronta):
    caminhos, _ = gold_pronta
    with duckdb.connect(str(caminhos.gold_db), read_only=True) as con:
        linha = con.execute(
            "SELECT dia_semana, nome_mes, fim_de_semana FROM dim_data WHERE data = '2025-03-08'"
        ).fetchone()
    assert linha == ("sábado", "março", True)


def test_dimensoes_tem_membro_desconhecido(gold_pronta):
    caminhos, _ = gold_pronta
    with duckdb.connect(str(caminhos.gold_db), read_only=True) as con:
        for tabela, chave in checks.DIMENSOES.items():
            assert (
                con.execute(f"SELECT count(*) FROM {tabela} WHERE {chave} = -1").fetchone()[0] == 1
            )


def test_checagem_falha_com_mensagem_clara(gold_pronta):
    caminhos, _ = gold_pronta
    with duckdb.connect(str(caminhos.gold_db)) as con:
        con.execute("UPDATE fato_chamado SET bairro_key = 9999 WHERE chamado_key = 1")
    with pytest.raises(checks.ChecagemFalhou, match="bairro_key sem órfãos"):
        checks.checar(caminhos)


def test_silver_sem_bronze_falha_com_mensagem(caminhos):
    with pytest.raises(FileNotFoundError, match="Rode a etapa bronze"):
        silver.executar(caminhos)
