"""Executa os arquivos .sql de uma pasta, em ordem alfabética.

Os arquivos usam variáveis no formato ${nome}. A substituição é estrita: se
faltar variável, o erro aparece antes de qualquer SQL rodar.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from string import Template

import duckdb

log = logging.getLogger(__name__)


class ErroSQL(RuntimeError):
    pass


def literal(valor: object) -> str:
    """Converte um valor Python em literal SQL seguro para entrar no template."""
    if isinstance(valor, Path):
        valor = valor.as_posix()
    if isinstance(valor, str):
        return "'" + valor.replace("'", "''") + "'"
    if isinstance(valor, bool):
        return "TRUE" if valor else "FALSE"
    if isinstance(valor, int | float):
        return repr(valor)
    raise TypeError(f"tipo não suportado no template SQL: {type(valor).__name__}")


def renderizar(sql: str, variaveis: dict[str, object], origem: str = "<sql>") -> str:
    try:
        return Template(sql).substitute({k: literal(v) for k, v in variaveis.items()})
    except KeyError as exc:
        raise ErroSQL(f"{origem}: variável {exc} não informada") from exc


def arquivos_sql(pasta: Path) -> list[Path]:
    arquivos = sorted(pasta.glob("*.sql"))
    if not arquivos:
        raise ErroSQL(f"nenhum arquivo .sql em {pasta}")
    return arquivos


def executar_pasta(
    con: duckdb.DuckDBPyConnection, pasta: Path, variaveis: dict[str, object]
) -> list[str]:
    executados = []
    for arquivo in arquivos_sql(pasta):
        sql = renderizar(arquivo.read_text(encoding="utf-8"), variaveis, arquivo.name)
        inicio = time.perf_counter()
        try:
            con.execute(sql)
        except duckdb.Error as exc:
            raise ErroSQL(f"{arquivo.relative_to(pasta.parent)}: {exc}") from exc
        log.info("  %s (%.2fs)", arquivo.name, time.perf_counter() - inicio)
        executados.append(arquivo.name)
    return executados
