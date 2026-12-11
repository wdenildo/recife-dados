"""Ingestão bronze com o portal simulado: idempotência, falhas parciais e linhagem."""

from __future__ import annotations

import json

import pyarrow.parquet as pq

from recife156 import bronze
from recife156.config import COLUNAS_FONTE


def test_primeira_execucao_baixa_e_registra_falha_sem_parar(portal, caminhos):
    resultado = bronze.executar(caminhos, anos=(2024, 2025, 2026))

    assert sorted(resultado.baixados) == [2025, 2026]
    assert list(resultado.falhas) == [2024]
    assert "503" in resultado.falhas[2024]
    falhas = json.loads((caminhos.bronze / "falhas.json").read_text())
    assert "2024" in falhas["falhas"]
    # a versão antiga de 2025 nunca é pedida
    assert not any("versao-antiga" in u for u in portal.chamadas)


def test_manifesto_tem_campos_de_linhagem(bronze_pronta):
    manifesto = json.loads(bronze_pronta.manifesto(2025).read_text())
    for campo in ("url", "sha256", "bytes", "linhas", "baixado_em", "last_modified"):
        assert manifesto[campo] not in (None, "")
    assert manifesto["linhas"] == 6
    assert manifesto["resource_id"] == "r-2025-v2"
    assert (bronze_pronta.pasta_ano(2025) / manifesto["arquivo"]).exists()


def test_segunda_execucao_nao_baixa_de_novo(bronze_pronta, portal):
    antes = bronze_pronta.manifesto(2026).read_text()
    portal.chamadas.clear()

    resultado = bronze.executar(bronze_pronta, anos=(2025, 2026))

    assert resultado.baixados == []
    assert sorted(resultado.reaproveitados) == [2025, 2026]
    assert portal.downloads() == []
    assert bronze_pronta.manifesto(2026).read_text() == antes


def test_baixa_de_novo_quando_last_modified_muda(bronze_pronta, portal):
    portal.recurso("r-2026")["last_modified"] = "2026-04-01T00:00:00.000000"
    portal.chamadas.clear()

    resultado = bronze.executar(bronze_pronta, anos=(2025, 2026))

    assert resultado.baixados == [2026]
    assert portal.downloads() == ["https://ckan.exemplo.test/download/156_teste_2026.csv"]
    manifesto = json.loads(bronze_pronta.manifesto(2026).read_text())
    assert manifesto["last_modified"] == "2026-04-01T00:00:00.000000"


def test_baixa_de_novo_quando_arquivo_local_corrompe(bronze_pronta, portal):
    manifesto = json.loads(bronze_pronta.manifesto(2025).read_text())
    (bronze_pronta.pasta_ano(2025) / manifesto["arquivo"]).write_bytes(b"corrompido")
    portal.chamadas.clear()

    resultado = bronze.executar(bronze_pronta, anos=(2025,))

    assert resultado.baixados == [2025]
    assert len(portal.downloads()) == 1


def test_reconverte_parquet_apagado_sem_baixar(bronze_pronta, portal):
    bronze_pronta.parquet_bronze(2026).unlink()
    portal.chamadas.clear()

    bronze.executar(bronze_pronta, anos=(2026,))

    assert portal.downloads() == []
    assert bronze_pronta.parquet_bronze(2026).exists()


def test_parquet_bronze_e_texto_puro_com_linhagem(bronze_pronta):
    tabela = pq.read_table(bronze_pronta.parquet_bronze(2025))
    for coluna in COLUNAS_FONTE:
        assert str(tabela.schema.field(coluna).type) == "string"
    assert {"_arquivo", "_ano_recurso", "_ingestao_em", "_linha"} <= set(tabela.column_names)
    linhas = tabela.to_pylist()
    assert linhas[0]["NUMERO"].endswith(" ")  # bruto, sem trim
    assert {r["_ano_recurso"] for r in linhas} == {2025}
    assert linhas[0]["_linha"] == 2


def test_catalogo_fora_do_ar_reaproveita_bronze_existente(bronze_pronta, monkeypatch):
    def fora_do_ar(url, timeout=0):
        raise RuntimeError("sem rede")

    monkeypatch.setattr(bronze, "http_get", fora_do_ar)
    resultado = bronze.executar(bronze_pronta, anos=(2024, 2025, 2026))

    assert sorted(resultado.reaproveitados) == [2025, 2026]
    assert list(resultado.falhas) == [2024]
