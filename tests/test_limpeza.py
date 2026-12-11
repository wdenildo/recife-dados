"""Funções puras de leitura e limpeza."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from recife156.limpeza import (
    ErroFormato,
    ano_do_recurso,
    chave_texto,
    decodificar,
    ler_csv_texto,
    selecionar_recursos,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_decodifica_utf8():
    texto, enc = decodificar("Várzea".encode())
    assert (texto, enc) == ("Várzea", "utf-8")


def test_decodifica_utf8_com_bom():
    texto, enc = decodificar("﻿GRUPO".encode())
    assert (texto, enc) == ("GRUPO", "utf-8")


def test_cai_para_latin1():
    texto, enc = decodificar("Várzea".encode("latin-1"))
    assert (texto, enc) == ("Várzea", "latin-1")


def test_le_arquivo_com_aspas_mantendo_texto_bruto():
    lido = ler_csv_texto((FIXTURES / "chamados_2025_aspas.csv").read_bytes())
    assert lido.colunas[-2:] == ["LATITUDE", "LONGITUDE"]
    assert len(lido.linhas) == 6
    assert lido.malformadas == 0
    # bronze não limpa nada: os espaços à direita do NUMERO continuam lá
    assert lido.linhas[0][5] == "10" + " " * 18
    assert lido.linhas[0][6] == "Várzea"


def test_le_arquivo_sem_aspas_com_crlf():
    lido = ler_csv_texto((FIXTURES / "chamados_2026_crlf.csv").read_bytes())
    assert len(lido.linhas) == 4
    assert all("\r" not in campo for linha in lido.linhas for campo in linha)
    # latitude e longitude vazias chegam como texto vazio
    assert lido.linhas[1][11:] == ["", ""]


def test_le_arquivo_latin1():
    lido = ler_csv_texto((FIXTURES / "chamados_latin1.csv").read_bytes())
    assert lido.encoding == "latin-1"
    assert lido.linhas[0][6] == "Várzea"
    assert lido.linhas[0][4] == "RUA São Exemplo"


def test_conta_linhas_malformadas_e_ignora_vazias():
    conteudo = (FIXTURES / "chamados_2026_crlf.csv").read_bytes() + b"1;2;3\r\n\r\n;;\r\na;b\r\n"
    lido = ler_csv_texto(conteudo)
    assert len(lido.linhas) == 4
    assert lido.malformadas == 2  # "1;2;3" e "a;b"; a linha ";;" é vazia e só é ignorada


def test_cabecalho_errado_falha_com_mensagem_clara():
    with pytest.raises(ErroFormato, match=r"faltando=.*LONGITUDE"):
        ler_csv_texto(
            b"GRUPOSERVICO_CODIGO;OUTRA\n1;2\n",
            colunas_esperadas=["GRUPOSERVICO_CODIGO", "LONGITUDE"],
        )


def test_arquivo_vazio():
    with pytest.raises(ErroFormato, match="vazio"):
        ler_csv_texto(b"")


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("  Várzea ", "VARZEA"),
        ("Casa   Amarela", "CASA AMARELA"),
        ("São José", "SAO JOSE"),
        ("   ", None),
        (None, None),
    ],
)
def test_chave_texto(entrada, esperado):
    assert chave_texto(entrada) == esperado


@pytest.mark.parametrize(
    ("nome", "ano"),
    [
        ("2025 - Central de Atendimento de Serviços da EMLURB - 156", 2025),
        ("Central 156 - 2026", 2026),
        ("Dicionário de dados", None),
        ("156_cco_diario_20261", None),
    ],
)
def test_ano_do_recurso(nome, ano):
    assert ano_do_recurso(nome) == ano


def test_seleciona_um_csv_por_ano_e_prefere_o_mais_recente():
    recursos = json.loads((FIXTURES / "ckan_package.json").read_text())["result"]["resources"]
    escolhidos = selecionar_recursos(recursos, [2024, 2025, 2026])
    assert sorted(escolhidos) == [2024, 2025, 2026]
    assert escolhidos[2025]["id"] == "r-2025-v2"  # a versão antiga é ignorada
    assert all(r["format"] == "CSV" for r in escolhidos.values())


def test_seleciona_ignora_recurso_inativo():
    recursos = [
        {"name": "2025 - a", "format": "CSV", "state": "deleted", "last_modified": "2026"},
        {"name": "2025 - b", "format": "csv", "state": "active", "last_modified": "2025"},
    ]
    assert selecionar_recursos(recursos, [2025])[2025]["name"] == "2025 - b"
