"""Configuração central: caminhos, anos, faixa geográfica e endereço da fonte."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
SQL_DIR = RAIZ_PROJETO / "sql"

CKAN_BASE = "https://dados.recife.pe.gov.br"
DATASET_ID = "central-de-atendimento-de-servicos-da-emlurb-156"
PACKAGE_SHOW_URL = f"{CKAN_BASE}/api/3/action/package_show?id={DATASET_ID}"

ANOS = (2024, 2025, 2026)

# Escopo analítico da gold: chamados abertos a partir desta data.
DATA_INICIO_ESCOPO = date(2024, 1, 1)

# Caixa aproximada do município do Recife. Fora disso a coordenada vira nulo.
LAT_MIN, LAT_MAX = -8.20, -7.90
LON_MIN, LON_MAX = -35.05, -34.80

COLUNAS_FONTE = (
    "GRUPOSERVICO_CODIGO",
    "GRUPOSERVICO_DESCRICAO",
    "SERVICO_CODIGO",
    "SERVICO_DESCRICAO",
    "LOGRADOURO",
    "NUMERO",
    "BAIRRO",
    "RPA",
    "DATA_DEMANDA",
    "SITUACAO",
    "DATA_ULT_SITUACAO",
    "LATITUDE",
    "LONGITUDE",
)


@dataclass(frozen=True)
class Caminhos:
    """Pastas de cada camada. Os testes usam uma raiz temporária."""

    dados: Path

    @property
    def bronze(self) -> Path:
        return self.dados / "bronze"

    @property
    def silver(self) -> Path:
        return self.dados / "silver"

    @property
    def gold(self) -> Path:
        return self.dados / "gold"

    @property
    def gold_db(self) -> Path:
        return self.gold / "recife156.duckdb"

    @property
    def gold_parquet(self) -> Path:
        return self.gold / "parquet"

    @property
    def silver_parquet(self) -> Path:
        return self.silver / "chamados.parquet"

    def pasta_ano(self, ano: int) -> Path:
        return self.bronze / f"ano={ano}"

    def manifesto(self, ano: int) -> Path:
        return self.pasta_ano(ano) / "manifesto.json"

    def parquet_bronze(self, ano: int) -> Path:
        return self.pasta_ano(ano) / "chamados.parquet"


def caminhos_padrao() -> Caminhos:
    base = os.environ.get("RECIFE156_DADOS")
    return Caminhos(Path(base) if base else RAIZ_PROJETO / "data")
