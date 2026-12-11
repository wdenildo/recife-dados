"""Funções puras de leitura e limpeza usadas na bronze.

A tipagem e a padronização da silver ficam em SQL (sql/silver). Aqui fica o que
precisa acontecer antes do SQL: decodificar bytes, ler o CSV como texto e
escolher os recursos certos no CKAN.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from recife156.config import COLUNAS_FONTE

ENCODINGS = ("utf-8-sig", "latin-1")


class ErroFormato(ValueError):
    """O arquivo não tem o formato esperado do 156."""


def decodificar(conteudo: bytes) -> tuple[str, str]:
    """Tenta UTF-8 (com ou sem BOM) e cai para latin-1. Devolve (texto, encoding)."""
    for enc in ENCODINGS:
        try:
            texto = conteudo.decode(enc)
        except UnicodeDecodeError:
            continue
        return texto, ("utf-8" if enc == "utf-8-sig" else enc)
    raise ErroFormato("não foi possível decodificar o arquivo")  # pragma: no cover


def normalizar_cabecalho(nome: str) -> str:
    return nome.strip().strip('"').strip().upper()


@dataclass
class CsvLido:
    colunas: list[str]
    linhas: list[list[str]]
    malformadas: int
    encoding: str


def ler_csv_texto(conteudo: bytes, colunas_esperadas: Iterable[str] = COLUNAS_FONTE) -> CsvLido:
    """Lê o CSV separado por ';' mantendo todos os valores como texto bruto.

    Funciona com e sem aspas, com CRLF ou LF. Linhas com número de campos
    diferente do cabeçalho são contadas e descartadas. Linhas totalmente vazias
    são ignoradas.
    """
    texto, encoding = decodificar(conteudo)
    leitor = csv.reader(io.StringIO(texto, newline=""), delimiter=";", quotechar='"')
    try:
        cabecalho = [normalizar_cabecalho(c) for c in next(leitor)]
    except StopIteration as exc:
        raise ErroFormato("arquivo vazio") from exc

    esperadas = list(colunas_esperadas)
    if cabecalho != esperadas:
        faltando = sorted(set(esperadas) - set(cabecalho))
        sobrando = sorted(set(cabecalho) - set(esperadas))
        raise ErroFormato(
            f"cabeçalho inesperado. faltando={faltando} sobrando={sobrando} lido={cabecalho}"
        )

    linhas: list[list[str]] = []
    malformadas = 0
    for registro in leitor:
        if not registro or all(not campo.strip() for campo in registro):
            continue
        if len(registro) != len(cabecalho):
            malformadas += 1
            continue
        linhas.append(registro)
    return CsvLido(cabecalho, linhas, malformadas, encoding)


def sha256_bytes(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def chave_texto(valor: str | None) -> str | None:
    """Mesma regra do macro SQL chave_texto: trim, espaços colapsados, maiúsculas, sem acento."""
    if valor is None:
        return None
    limpo = re.sub(r"\s+", " ", valor).strip()
    if not limpo:
        return None
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", limpo) if unicodedata.category(c) != "Mn"
    )
    return sem_acento.upper()


_ANO_NO_NOME = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


def ano_do_recurso(nome: str) -> int | None:
    """Extrai o ano do nome do recurso ('2025 - Central de ...' -> 2025)."""
    achado = _ANO_NO_NOME.search(nome or "")
    return int(achado.group(1)) if achado else None


def selecionar_recursos(recursos: list[dict], anos: Iterable[int]) -> dict[int, dict]:
    """Escolhe um recurso CSV por ano.

    O portal às vezes publica o mesmo ano duas vezes. Fico com o de
    last_modified mais recente (cai para metadata_modified e created).
    """
    anos = set(anos)
    escolhidos: dict[int, dict] = {}
    for recurso in recursos:
        if (recurso.get("format") or "").strip().upper() != "CSV":
            continue
        if recurso.get("state", "active") != "active":
            continue
        ano = ano_do_recurso(recurso.get("name", ""))
        if ano not in anos:
            continue
        atual = escolhidos.get(ano)
        if atual is None or _data_ref(recurso) > _data_ref(atual):
            escolhidos[ano] = recurso
    return escolhidos


def _data_ref(recurso: dict) -> str:
    return (
        recurso.get("last_modified")
        or recurso.get("metadata_modified")
        or recurso.get("created")
        or ""
    )
