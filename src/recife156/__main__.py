"""CLI do pipeline: python -m recife156 bronze|silver|gold|checks|all."""

from __future__ import annotations

import argparse
import logging
import sys

from recife156 import bronze, checks, gold, silver
from recife156.config import caminhos_padrao

log = logging.getLogger("recife156")


def _bronze(caminhos) -> None:
    resultado = bronze.executar(caminhos)
    log.info(
        "bronze: baixados=%s reaproveitados=%s falhas=%s",
        resultado.baixados,
        resultado.reaproveitados,
        list(resultado.falhas) or "nenhuma",
    )
    if not list(caminhos.bronze.glob("ano=*/chamados.parquet")):
        raise SystemExit("bronze: nenhum ano disponível, não há o que processar")


ETAPAS = {
    "bronze": _bronze,
    "silver": silver.executar,
    "gold": gold.executar,
    "checks": checks.checar,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="recife156", description=__doc__)
    parser.add_argument("etapa", choices=[*ETAPAS, "all"])
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    caminhos = caminhos_padrao()
    etapas = list(ETAPAS) if args.etapa == "all" else [args.etapa]
    for nome in etapas:
        log.info("== %s", nome)
        try:
            ETAPAS[nome](caminhos)
        except checks.ChecagemFalhou as exc:
            log.error("%s", exc)
            return 2
        except (FileNotFoundError, RuntimeError) as exc:
            log.error("%s: %s", nome, exc)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
