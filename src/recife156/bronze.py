"""Camada bronze: download idempotente do CKAN e conversão para Parquet em texto puro."""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import pyarrow as pa
import pyarrow.parquet as pq

from recife156.config import ANOS, PACKAGE_SHOW_URL, Caminhos
from recife156.limpeza import ler_csv_texto, selecionar_recursos, sha256_bytes

log = logging.getLogger(__name__)

TENTATIVAS = 4
TIMEOUT_S = 180
USER_AGENT = "recife156-pipeline/0.1 (+dados abertos)"


def http_get(url: str, timeout: int = TIMEOUT_S) -> bytes:
    """GET simples com repetição. O portal devolve 503 de vez em quando."""
    ultimo_erro: Exception | None = None
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            ultimo_erro = exc
            espera = 2**tentativa
            log.warning("falha em %s (tentativa %d/%d): %s", url, tentativa, TENTATIVAS, exc)
            if tentativa < TENTATIVAS:
                time.sleep(espera)
    raise RuntimeError(f"não consegui baixar {url}: {ultimo_erro}")


def listar_recursos() -> list[dict]:
    corpo = json.loads(http_get(PACKAGE_SHOW_URL, timeout=60))
    if not corpo.get("success"):
        raise RuntimeError(f"CKAN respondeu sem sucesso: {corpo.get('error')}")
    return corpo["result"]["resources"]


def _agora() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _nome_arquivo(url: str, ano: int) -> str:
    nome = Path(unquote(urlparse(url).path)).name
    return nome if nome.lower().endswith(".csv") else f"156_{ano}.csv"


def _gravar_atomico(destino: Path, conteudo: bytes) -> None:
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.write_bytes(conteudo)
    os.replace(tmp, destino)


def ler_manifesto(caminho: Path) -> dict | None:
    if not caminho.exists():
        return None
    return json.loads(caminho.read_text(encoding="utf-8"))


def _arquivo_integro(pasta: Path, manifesto: dict) -> bool:
    bruto = pasta / manifesto["arquivo"]
    return bruto.exists() and sha256_bytes(bruto.read_bytes()) == manifesto["sha256"]


def precisa_baixar(recurso: dict, manifesto: dict | None, pasta: Path) -> bool:
    """Só baixa de novo se o recurso mudou no portal ou se o arquivo local sumiu/corrompeu."""
    if manifesto is None:
        return True
    if manifesto.get("resource_id") != recurso.get("id"):
        return True
    if manifesto.get("last_modified") != recurso.get("last_modified"):
        return True
    hash_portal = (recurso.get("hash") or "").removeprefix("sha256:")
    if hash_portal and hash_portal != manifesto.get("sha256"):
        return True
    return not _arquivo_integro(pasta, manifesto)


def converter_para_parquet(conteudo: bytes, destino: Path, arquivo: str, ano: int) -> dict:
    """Grava o CSV como Parquet com todas as colunas em texto e colunas de linhagem."""
    lido = ler_csv_texto(conteudo)
    ingestao_em = _agora()
    colunas = {
        nome: pa.array([linha[i] for linha in lido.linhas], type=pa.string())
        for i, nome in enumerate(lido.colunas)
    }
    n = len(lido.linhas)
    colunas["_linha"] = pa.array(range(2, n + 2), type=pa.int64())
    colunas["_arquivo"] = pa.array([arquivo] * n, type=pa.string())
    colunas["_ano_recurso"] = pa.array([ano] * n, type=pa.int32())
    colunas["_ingestao_em"] = pa.array([ingestao_em] * n, type=pa.string())
    tmp = destino.with_suffix(".parquet.tmp")
    pq.write_table(pa.table(colunas), tmp, compression="zstd")
    os.replace(tmp, destino)
    return {
        "linhas": n,
        "linhas_malformadas": lido.malformadas,
        "encoding": lido.encoding,
        "convertido_em": ingestao_em,
    }


@dataclass
class ResultadoBronze:
    baixados: list[int] = field(default_factory=list)
    reaproveitados: list[int] = field(default_factory=list)
    falhas: dict[int, str] = field(default_factory=dict)

    @property
    def anos_disponiveis(self) -> list[int]:
        return sorted(self.baixados + self.reaproveitados)


def ingerir_ano(ano: int, recurso: dict, caminhos: Caminhos) -> bool:
    """Processa um ano. Devolve True se baixou, False se reaproveitou o que já tinha."""
    pasta = caminhos.pasta_ano(ano)
    pasta.mkdir(parents=True, exist_ok=True)
    manifesto = ler_manifesto(caminhos.manifesto(ano))

    if not precisa_baixar(recurso, manifesto, pasta):
        assert manifesto is not None
        if not caminhos.parquet_bronze(ano).exists():
            bruto = (pasta / manifesto["arquivo"]).read_bytes()
            manifesto.update(
                converter_para_parquet(
                    bruto, caminhos.parquet_bronze(ano), manifesto["arquivo"], ano
                )
            )
            caminhos.manifesto(ano).write_text(
                json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        log.info(
            "ano %d: recurso sem mudança (sha256 %s...), nada a baixar",
            ano,
            manifesto["sha256"][:12],
        )
        return False

    url = recurso["url"]
    log.info("ano %d: baixando %s", ano, url)
    conteudo = http_get(url)
    sha = sha256_bytes(conteudo)
    arquivo = _nome_arquivo(url, ano)

    for antigo in pasta.glob("*.csv"):
        if antigo.name != arquivo:
            antigo.unlink()
    _gravar_atomico(pasta / arquivo, conteudo)

    info = converter_para_parquet(conteudo, caminhos.parquet_bronze(ano), arquivo, ano)
    novo = {
        "ano": ano,
        "resource_id": recurso.get("id"),
        "resource_name": recurso.get("name"),
        "url": url,
        "last_modified": recurso.get("last_modified"),
        "arquivo": arquivo,
        "sha256": sha,
        "bytes": len(conteudo),
        "baixado_em": _agora(),
        **info,
    }
    if manifesto and manifesto.get("sha256") == sha:
        log.info("ano %d: last_modified mudou mas o conteúdo é o mesmo", ano)
    caminhos.manifesto(ano).write_text(
        json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info(
        "ano %d: %d linhas, %d bytes, encoding %s",
        ano,
        info["linhas"],
        len(conteudo),
        info["encoding"],
    )
    return True


def executar(caminhos: Caminhos, anos: tuple[int, ...] = ANOS) -> ResultadoBronze:
    resultado = ResultadoBronze()
    try:
        recursos = selecionar_recursos(listar_recursos(), anos)
    except Exception as exc:  # sem catálogo, tento seguir com o que já está no disco
        log.error("não consegui consultar o CKAN: %s", exc)
        recursos = {}
        for ano in anos:
            if caminhos.parquet_bronze(ano).exists():
                resultado.reaproveitados.append(ano)
            else:
                resultado.falhas[ano] = f"catálogo indisponível: {exc}"
        _registrar_falhas(caminhos, resultado)
        return resultado

    for ano in anos:
        recurso = recursos.get(ano)
        if recurso is None:
            resultado.falhas[ano] = "nenhum recurso CSV com esse ano no nome"
            log.error("ano %d: nenhum recurso CSV encontrado no CKAN", ano)
            continue
        try:
            if ingerir_ano(ano, recurso, caminhos):
                resultado.baixados.append(ano)
            else:
                resultado.reaproveitados.append(ano)
        except Exception as exc:
            resultado.falhas[ano] = str(exc)
            log.error("ano %d: falhou (%s). sigo com os outros anos", ano, exc)
            if caminhos.parquet_bronze(ano).exists():
                log.warning("ano %d: mantenho a versão anterior que já estava na bronze", ano)
    _registrar_falhas(caminhos, resultado)
    return resultado


def _registrar_falhas(caminhos: Caminhos, resultado: ResultadoBronze) -> None:
    caminhos.bronze.mkdir(parents=True, exist_ok=True)
    destino = caminhos.bronze / "falhas.json"
    if resultado.falhas:
        destino.write_text(
            json.dumps(
                {
                    "registrado_em": _agora(),
                    "falhas": {str(k): v for k, v in resultado.falhas.items()},
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    elif destino.exists():
        destino.unlink()
