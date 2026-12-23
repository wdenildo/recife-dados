"""Fixtures compartilhadas. Nada aqui acessa a internet."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from recife156 import bronze
from recife156.config import PACKAGE_SHOW_URL, RAIZ_PROJETO, Caminhos

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def exportador() -> ModuleType:
    """scripts/exportar_painel.py carregado como módulo (scripts/ não é pacote)."""
    nome = "exportar_painel"
    if nome in sys.modules:
        return sys.modules[nome]
    spec = importlib.util.spec_from_file_location(
        nome, RAIZ_PROJETO / "scripts" / "exportar_painel.py"
    )
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo  # as dataclasses do script procuram o módulo aqui
    spec.loader.exec_module(modulo)
    return modulo


class PortalFalso:
    """Substitui bronze.http_get: responde catálogo e CSVs a partir das fixtures."""

    def __init__(self) -> None:
        self.catalogo = json.loads((FIXTURES / "ckan_package.json").read_text(encoding="utf-8"))
        self.arquivos: dict[str, bytes | Exception] = {
            "https://ckan.exemplo.test/download/156_teste_2026.csv": (
                FIXTURES / "chamados_2026_crlf.csv"
            ).read_bytes(),
            "https://ckan.exemplo.test/download/2025-chamados-teste.csv": (
                FIXTURES / "chamados_2025_aspas.csv"
            ).read_bytes(),
            "https://ckan.exemplo.test/download/2024-fora-do-ar.csv": RuntimeError(
                "HTTP 503 no upstream"
            ),
        }
        self.chamadas: list[str] = []

    def recurso(self, recurso_id: str) -> dict:
        return next(r for r in self.catalogo["result"]["resources"] if r["id"] == recurso_id)

    def downloads(self) -> list[str]:
        return [u for u in self.chamadas if u != PACKAGE_SHOW_URL]

    def __call__(self, url: str, timeout: int = 0) -> bytes:
        self.chamadas.append(url)
        if url == PACKAGE_SHOW_URL:
            return json.dumps(self.catalogo).encode()
        resposta = self.arquivos.get(url)
        if resposta is None:
            raise AssertionError(f"URL inesperada no teste: {url}")
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


@pytest.fixture
def portal(monkeypatch: pytest.MonkeyPatch) -> PortalFalso:
    falso = PortalFalso()
    monkeypatch.setattr(bronze, "http_get", falso)
    return falso


@pytest.fixture
def caminhos(tmp_path: Path) -> Caminhos:
    return Caminhos(tmp_path / "data")


@pytest.fixture
def bronze_pronta(portal: PortalFalso, caminhos: Caminhos) -> Caminhos:
    bronze.executar(caminhos, anos=(2024, 2025, 2026))
    return caminhos
