from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from recife156.sql_runner import ErroSQL, executar_pasta, literal, renderizar


def test_literal_escapa_aspas_e_caminhos():
    assert literal("d'água") == "'d''água'"
    assert literal(Path("/tmp/a b/x.parquet")) == "'/tmp/a b/x.parquet'"
    assert literal(-8.2) == "-8.2"
    assert literal(True) == "TRUE"


def test_variavel_faltando_falha_antes_de_executar():
    with pytest.raises(ErroSQL, match="variável 'tabela'"):
        renderizar("SELECT * FROM ${tabela}", {}, "teste.sql")


def test_executa_arquivos_em_ordem(tmp_path: Path):
    (tmp_path / "02_b.sql").write_text("INSERT INTO t VALUES (${valor});")
    (tmp_path / "01_a.sql").write_text("CREATE TABLE t (x INTEGER);")
    with duckdb.connect() as con:
        assert executar_pasta(con, tmp_path, {"valor": 7}) == ["01_a.sql", "02_b.sql"]
        assert con.execute("SELECT x FROM t").fetchall() == [(7,)]


def test_erro_de_sql_indica_o_arquivo(tmp_path: Path):
    (tmp_path / "01_quebrado.sql").write_text("SELEC 1;")
    with duckdb.connect() as con, pytest.raises(ErroSQL, match=r"01_quebrado\.sql"):
        executar_pasta(con, tmp_path, {})
