"""Dados do painel web (site/dados): exportação a partir da gold e formato do bin.

A primeira parte usa dados fictícios e roda em qualquer máquina. A segunda (marcador
`gold`) gera os arquivos num diretório temporário a partir da gold real, decodifica o
bin aqui mesmo em Python e confere com consultas diretas nas tabelas da gold; pula se
o pipeline ainda não rodou nesta máquina.
"""

from __future__ import annotations

import fnmatch
import json
import struct
import sys
from array import array
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import duckdb
import pytest

from recife156.config import RAIZ_PROJETO, caminhos_padrao

GOLD = caminhos_padrao().gold_db
SITE_DADOS = RAIZ_PROJETO / "site" / "dados"
LINHAS_GOLD = 263_411

# layout próprio do teste, escrito a partir da especificação (não importa o do script)
CABECALHO = struct.Struct("<4sBBI6x")
TAMANHO_CABECALHO = 16
DIAS_NULO = 0xFFFF
BYTES_POR_LINHA = 1 + 1 + 1 + 1 + 2  # mes, bairro, grupo, situacao (uint8) e dias (uint16)

CHAVES_PROIBIDAS = {
    "endereco",
    "logradouro",
    "numero",
    "latitude",
    "longitude",
    "lat",
    "lon",
    "coordenada",
    "coordenadas",
}

TRAVESSOES = ("\u2013", "\u2014")


# ---------------------------------------------------------------------------
# Decodificador do chamados.bin, independente do exportador


@dataclass(frozen=True)
class Binario:
    magic: bytes
    versao: int
    reservado: int
    reservados: bytes
    n: int
    mes: bytes
    bairro: bytes
    grupo: bytes
    situacao: bytes
    dias: list[int]


def decodificar(conteudo: bytes) -> Binario:
    if len(conteudo) < TAMANHO_CABECALHO:
        raise ValueError(f"arquivo com {len(conteudo)} bytes, menor que o cabeçalho")
    magic, versao, reservado, n = CABECALHO.unpack_from(conteudo)
    esperado = TAMANHO_CABECALHO + BYTES_POR_LINHA * n
    if len(conteudo) != esperado:
        raise ValueError(f"N = {n} pede {esperado} bytes; o arquivo tem {len(conteudo)}")
    pos = TAMANHO_CABECALHO
    colunas: list[bytes] = []
    for _ in range(4):
        colunas.append(conteudo[pos : pos + n])
        pos += n
    dias = array("H")
    dias.frombytes(conteudo[pos : pos + 2 * n])
    if sys.byteorder == "big":
        dias.byteswap()
    return Binario(
        magic=magic,
        versao=versao,
        reservado=reservado,
        reservados=conteudo[10:TAMANHO_CABECALHO],
        n=n,
        mes=colunas[0],
        bairro=colunas[1],
        grupo=colunas[2],
        situacao=colunas[3],
        dias=dias.tolist(),
    )


def _chaves(objeto: Any) -> Iterator[str]:
    if isinstance(objeto, dict):
        for chave, valor in objeto.items():
            yield str(chave)
            yield from _chaves(valor)
    elif isinstance(objeto, list):
        for item in objeto:
            yield from _chaves(item)


# ---------------------------------------------------------------------------
# Exportador com dados fictícios (não precisa da gold)


def _dados_ficticios(exportador: ModuleType, **mudancas: Any) -> Any:
    linha = exportador.LinhaGold
    linhas = mudancas.pop(
        "linhas",
        [
            linha("2025-01", "DRENAGEM", "GRACAS", 3, "ATENDIDA", 4, 2),
            linha("2025-01", "ILUMINACAO PUBLICA", "AGUA FRIA", 2, "CADASTRADA", None, 1),
            linha("2025-02", "ILUMINACAO PUBLICA", "GRACAS", 3, "ATENDIDA", 0, 3),
        ],
    )
    campos: dict[str, Any] = {
        "primeira_demanda": date(2025, 1, 1),
        "ultima_demanda": date(2025, 2, 14),
        "linhas_fato": sum(item.qtd for item in linhas),
        "fora_escopo_antigos": 0,
        "linhas_bronze": 10,
        "versoes_antigas_removidas": 1,
        "linhas_silver": 9,
        "baixado_em": date(2025, 3, 1),
        "situacoes": [
            exportador.Situacao(1, "CADASTRADA", "Cadastrada", False, 1),
            exportador.Situacao(2, "ATENDIDA", "Atendida", True, 7),
            exportador.Situacao(-1, "NAO INFORMADO", "Não informado", False, 99),
        ],
        "linhas": linhas,
    }
    campos.update(mudancas)
    return exportador.DadosGold(**campos)


def test_montar_gera_layout_esperado(exportador: ModuleType) -> None:
    binario, dimensoes = exportador.montar(_dados_ficticios(exportador))
    b = decodificar(binario)
    assert (b.magic, b.versao, b.reservado, b.n) == (b"R156", 1, 0, 6)
    assert b.reservados == bytes(6)
    # grupos do maior para o menor, bairros em ordem alfabética (Água Fria antes de Graças)
    assert [g["original"] for g in dimensoes["grupos"]] == ["ILUMINACAO PUBLICA", "DRENAGEM"]
    assert [x["nome"] for x in dimensoes["bairros"]] == ["Água Fria", "Graças"]
    # linhas ordenadas por (mes, grupo, bairro, situacao, dias)
    assert list(b.mes) == [0, 0, 0, 1, 1, 1]
    assert list(b.grupo) == [0, 1, 1, 0, 0, 0]
    assert list(b.bairro) == [0, 1, 1, 1, 1, 1]
    assert list(b.situacao) == [0, 1, 1, 1, 1, 1]
    assert b.dias == [DIAS_NULO, 4, 4, 0, 0, 0]
    assert dimensoes["meses"] == ["2025-01", "2025-02"]
    assert dimensoes["mes_parcial"] == "2025-02"
    assert dimensoes["rpas"] == [2, 3]


def test_montar_mantem_todas_as_situacoes_da_dimensao(exportador: ModuleType) -> None:
    _, dimensoes = exportador.montar(_dados_ficticios(exportador))
    assert dimensoes["situacoes"] == [
        {"nome": "Cadastrada", "atendida": False, "ordem": 1},
        {"nome": "Atendida", "atendida": True, "ordem": 7},
        # o membro desconhecido entra mesmo sem nenhum chamado
        {"nome": "Não informado", "atendida": False, "ordem": 99},
    ]


def test_montar_e_deterministico(exportador: ModuleType) -> None:
    dados = _dados_ficticios(exportador)
    invertido = _dados_ficticios(exportador, linhas=list(reversed(dados.linhas)))
    assert exportador.montar(dados) == exportador.montar(invertido)


def test_montar_recusa_entrada_vazia(exportador: ModuleType) -> None:
    with pytest.raises(exportador.ErroExportacao, match="sem nenhuma linha"):
        exportador.montar(_dados_ficticios(exportador, linhas=[]))


@pytest.mark.parametrize(
    ("campo", "valor"),
    [("grupo", "GRUPO QUE NAO EXISTE"), ("grupo", None), ("bairro", "BAIRRO INVENTADO")],
)
def test_montar_recusa_valor_sem_nome_de_exibicao(
    exportador: ModuleType, campo: str, valor: str | None
) -> None:
    base = {
        "ano_mes": "2025-01",
        "grupo": "DRENAGEM",
        "bairro": "GRACAS",
        "rpa": 3,
        "situacao": "ATENDIDA",
        "dias": 1,
        "qtd": 1,
    }
    base[campo] = valor
    dados = _dados_ficticios(exportador, linhas=[exportador.LinhaGold(**base)])
    with pytest.raises(exportador.NomeSemExibicao, match="sem nome de exibição"):
        exportador.montar(dados)


@pytest.mark.parametrize(
    ("mudanca", "mensagem"),
    [
        ({"dias": 70_000}, "fora da faixa"),
        ({"dias": -1}, "fora da faixa"),
        ({"ano_mes": "2024-12"}, "fora do período"),
        ({"situacao": "INVENTADA"}, "sem registro na dim_situacao"),
    ],
)
def test_montar_recusa_dado_invalido(
    exportador: ModuleType, mudanca: dict[str, Any], mensagem: str
) -> None:
    base: dict[str, Any] = {
        "ano_mes": "2025-01",
        "grupo": "DRENAGEM",
        "bairro": "GRACAS",
        "rpa": 3,
        "situacao": "ATENDIDA",
        "dias": 1,
        "qtd": 1,
    }
    base.update(mudanca)
    dados = _dados_ficticios(exportador, linhas=[exportador.LinhaGold(**base)])
    with pytest.raises(exportador.ErroExportacao, match=mensagem):
        exportador.montar(dados)


def test_montar_recusa_total_diferente_da_meta(exportador: ModuleType) -> None:
    with pytest.raises(exportador.ErroExportacao, match="inconsistente"):
        exportador.montar(_dados_ficticios(exportador, linhas_fato=999))


def test_gold_inexistente(exportador: ModuleType, tmp_path: Path) -> None:
    saida = tmp_path / "saida"
    with pytest.raises(FileNotFoundError, match="gold não encontrada"):
        exportador.exportar(tmp_path / "nao_existe.duckdb", saida)
    assert not saida.exists()


def test_main_com_gold_inexistente_sai_com_erro(
    exportador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saida = tmp_path / "saida"
    argumentos = ["--gold", str(tmp_path / "nao_existe.duckdb"), "--saida", str(saida)]
    codigo = exportador.main(argumentos)
    assert codigo == 1
    assert "gold não encontrada" in capsys.readouterr().err
    assert not saida.exists()


def test_meses_e_mes_parcial(exportador: ModuleType) -> None:
    meses = exportador.lista_meses(date(2025, 11, 5), date(2026, 2, 1))
    assert meses == ["2025-11", "2025-12", "2026-01", "2026-02"]
    with pytest.raises(ValueError, match="antes do início"):
        exportador.lista_meses(date(2026, 2, 1), date(2025, 1, 1))
    assert exportador.mes_parcial(date(2026, 6, 19)) == "2026-06"
    assert exportador.mes_parcial(date(2026, 6, 30)) is None


def test_nomes_de_bairro_batem_com_a_chave(exportador: ModuleType) -> None:
    """Cada nome de exibição, sem acento e em maiúsculas, volta à chave (pega erro de digitação).

    Exceções conhecidas: a fonte escreve "PAU FERRO" sem hífen e abrevia Poço da Panela.
    """
    excecoes = {"PAU FERRO", "POCO"}
    divergentes = [
        (original, nome)
        for original, nome in exportador.BAIRROS_EXIBICAO.items()
        if original not in excecoes and exportador.chave(nome.replace(" / ", " ")) != original
    ]
    assert divergentes == []
    nomes = set(exportador.BAIRROS_EXIBICAO.values()) | set(exportador.GRUPOS_EXIBICAO.values())
    assert not [n for n in nomes if n.isupper()]


def test_decodificador_do_teste_recusa_arquivo_truncado() -> None:
    with pytest.raises(ValueError, match="menor que o cabeçalho"):
        decodificar(b"R156")
    with pytest.raises(ValueError, match="pede"):
        decodificar(CABECALHO.pack(b"R156", 1, 0, 2) + bytes(5))


def _arquivos_do_painel() -> list[Path]:
    arquivos = [
        p
        for p in sorted((RAIZ_PROJETO / "site").rglob("*"))
        if p.is_file() and p.suffix in {".js", ".mjs", ".json", ".html", ".css", ".md"}
    ]
    arquivos.extend(sorted((RAIZ_PROJETO / "tests" / "painel_web").glob("*.mjs")))
    arquivos.extend(sorted((RAIZ_PROJETO / "tests").glob("test_painel_*.py")))
    arquivos.append(RAIZ_PROJETO / "scripts" / "exportar_painel.py")
    arquivos.append(RAIZ_PROJETO / "package.json")
    return arquivos


def test_arquivos_do_painel_sem_travessao() -> None:
    arquivos = _arquivos_do_painel()
    assert len(arquivos) >= 8
    com_travessao = [
        str(p.relative_to(RAIZ_PROJETO))
        for p in arquivos
        if any(t in p.read_text(encoding="utf-8") for t in TRAVESSOES)
    ]
    assert com_travessao == []


def _ignorado(caminho: str, padroes: list[str]) -> bool:
    """Aproximação das regras do .gitignore, suficiente para os padrões deste projeto."""
    partes = caminho.split("/")
    candidatos = ["/".join(partes[: i + 1]) for i in range(len(partes))] + partes
    return any(fnmatch.fnmatch(c, p.strip("/")) for p in padroes for c in candidatos)


def test_gitignore_nao_ignora_site_dados() -> None:
    linhas = (RAIZ_PROJETO / ".gitignore").read_text(encoding="utf-8").splitlines()
    padroes = [x.strip() for x in linhas if x.strip() and not x.lstrip().startswith(("#", "!"))]
    assert "data/*" in padroes
    assert _ignorado("data/gold/recife156.duckdb", padroes)
    for caminho in ("site/dados/chamados.bin", "site/dados/dimensoes.json", "site/js/dados.js"):
        assert not _ignorado(caminho, padroes), caminho


# ---------------------------------------------------------------------------
# Gold real


@pytest.fixture(scope="module")
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    if not GOLD.exists():
        pytest.skip(f"gold não encontrada em {GOLD}; rode o pipeline antes")
    conexao = duckdb.connect(str(GOLD), read_only=True)
    yield conexao
    conexao.close()


@pytest.fixture(scope="module")
def pasta(
    con: duckdb.DuckDBPyConnection,
    exportador: ModuleType,
    tmp_path_factory: pytest.TempPathFactory,
) -> Path:
    destino = tmp_path_factory.mktemp("painel") / "dados"
    exportador.exportar(GOLD, destino)
    return destino


@pytest.fixture(scope="module")
def binario(pasta: Path) -> Binario:
    return decodificar((pasta / "chamados.bin").read_bytes())


@pytest.fixture(scope="module")
def dimensoes(pasta: Path) -> dict[str, Any]:
    return json.loads((pasta / "dimensoes.json").read_text(encoding="utf-8"))


def _contagem(con: duckdb.DuckDBPyConnection, sql: str) -> Counter[Any]:
    return Counter({chave: int(qtd) for chave, qtd in con.execute(sql).fetchall()})


def _uma(con: duckdb.DuckDBPyConnection, sql: str) -> tuple[Any, ...]:
    linha = con.execute(sql).fetchone()
    assert linha is not None, sql
    return tuple(linha)


def _valores(con: duckdb.DuckDBPyConnection, sql: str) -> set[Any]:
    return {linha[0] for linha in con.execute(sql).fetchall()}


FATO = """
FROM fato_chamado f
JOIN dim_data d      ON d.data_key = f.data_demanda_key
JOIN dim_servico s   ON s.servico_key = f.servico_key
JOIN dim_bairro b    ON b.bairro_key = f.bairro_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key
"""


@pytest.mark.gold
def test_cabecalho(binario: Binario, pasta: Path) -> None:
    assert binario.magic == b"R156"
    assert binario.versao == 1
    assert binario.reservado == 0
    assert binario.reservados == bytes(6)
    assert binario.n == LINHAS_GOLD
    tamanho = (pasta / "chamados.bin").stat().st_size
    assert tamanho == TAMANHO_CABECALHO + BYTES_POR_LINHA * LINHAS_GOLD


@pytest.mark.gold
def test_contagem_de_linhas(binario: Binario, con: duckdb.DuckDBPyConnection) -> None:
    (na_fato,) = _uma(con, "SELECT count(*) FROM fato_chamado")
    assert na_fato == LINHAS_GOLD
    assert binario.n == na_fato
    for coluna in (binario.mes, binario.bairro, binario.grupo, binario.situacao, binario.dias):
        assert len(coluna) == LINHAS_GOLD


@pytest.mark.gold
def test_so_colunas_de_mes_bairro_grupo_situacao_e_dias(
    binario: Binario, dimensoes: dict[str, Any], pasta: Path
) -> None:
    # o tamanho do arquivo só comporta as cinco colunas do layout
    tamanho = (pasta / "chamados.bin").stat().st_size
    assert tamanho - TAMANHO_CABECALHO == BYTES_POR_LINHA * binario.n
    assert max(binario.mes) < len(dimensoes["meses"])
    assert max(binario.bairro) < len(dimensoes["bairros"])
    assert max(binario.grupo) < len(dimensoes["grupos"])
    assert max(binario.situacao) < len(dimensoes["situacoes"])
    # nenhuma chave de endereço ou coordenada no json, em nível nenhum
    chaves = {c.lower() for c in _chaves(dimensoes)}
    assert chaves & CHAVES_PROIBIDAS == set()
    assert set(dimensoes["bairros"][0]) == {"nome", "rpa"}
    texto = (pasta / "dimensoes.json").read_text(encoding="utf-8").lower()
    for termo in ("logradouro", "latitude", "longitude", "endereço", "endereco"):
        assert termo not in texto


@pytest.mark.gold
def test_colunas_batem_com_a_gold(
    binario: Binario,
    dimensoes: dict[str, Any],
    con: duckdb.DuckDBPyConnection,
    exportador: ModuleType,
) -> None:
    meses = dimensoes["meses"]
    por_mes = Counter({meses[i]: q for i, q in Counter(binario.mes).items()})
    assert por_mes == _contagem(con, f"SELECT d.ano_mes, count(*) {FATO} GROUP BY 1")

    grupos = [g["original"] for g in dimensoes["grupos"]]
    por_grupo = Counter({grupos[i]: q for i, q in Counter(binario.grupo).items()})
    assert por_grupo == _contagem(con, f"SELECT s.grupo_servico, count(*) {FATO} GROUP BY 1")

    situacoes = [s["nome"] for s in dimensoes["situacoes"]]
    por_situacao = Counter({situacoes[i]: q for i, q in Counter(binario.situacao).items()})
    assert por_situacao == _contagem(con, f"SELECT st.descricao, count(*) {FATO} GROUP BY 1")

    bairros = [b["nome"] for b in dimensoes["bairros"]]
    por_bairro = Counter({bairros[i]: q for i, q in Counter(binario.bairro).items()})
    na_gold: Counter[str] = Counter()
    contagem_bairro = _contagem(con, f"SELECT b.bairro_nome, count(*) {FATO} GROUP BY 1")
    for nome, qtd in contagem_bairro.items():
        na_gold[exportador.nome_bairro(nome)] += qtd
    assert por_bairro == na_gold

    dias = [d for d in binario.dias if d != DIAS_NULO]
    sql_dias = (
        "SELECT sum(f.dias_ate_ult_situacao), max(f.dias_ate_ult_situacao), "
        f"count(*) FILTER (WHERE f.dias_ate_ult_situacao IS NULL) {FATO}"
    )
    soma, maximo, nulos = _uma(con, sql_dias)
    assert sum(dias) == soma
    assert max(dias) == maximo
    assert binario.n - len(dias) == nulos


@pytest.mark.gold
def test_idempotente(exportador: ModuleType, pasta: Path, tmp_path: Path) -> None:
    antes = {nome: (pasta / nome).read_bytes() for nome in ("chamados.bin", "dimensoes.json")}
    exportador.exportar(GOLD, pasta)  # de novo, por cima
    outra = tmp_path / "outra"
    exportador.exportar(GOLD, outra)
    for nome, conteudo in antes.items():
        assert (pasta / nome).read_bytes() == conteudo, nome
        assert (outra / nome).read_bytes() == conteudo, nome


@pytest.mark.gold
def test_site_dados_publicado_esta_atualizado(pasta: Path) -> None:
    """Os arquivos versionados em site/dados são os que a gold atual gera."""
    for nome in ("chamados.bin", "dimensoes.json"):
        publicado = SITE_DADOS / nome
        assert publicado.exists(), f"{publicado} não existe; rode scripts/exportar_painel.py"
        mensagem = f"site/dados/{nome} desatualizado; rode scripts/exportar_painel.py"
        assert publicado.read_bytes() == (pasta / nome).read_bytes(), mensagem


@pytest.mark.gold
def test_todos_os_valores_da_gold_tem_nome_de_exibicao(
    con: duckdb.DuckDBPyConnection, exportador: ModuleType, dimensoes: dict[str, Any]
) -> None:
    grupos = _valores(con, "SELECT DISTINCT grupo_servico FROM dim_servico")
    bairros = _valores(con, "SELECT DISTINCT bairro_nome FROM dim_bairro")
    assert None not in grupos
    assert None not in bairros
    chave = exportador.chave
    sem_grupo = sorted(g for g in grupos if chave(g) not in exportador.GRUPOS_EXIBICAO)
    sem_bairro = sorted(b for b in bairros if chave(b) not in exportador.BAIRROS_EXIBICAO)
    assert sem_grupo == []
    assert sem_bairro == []
    # cada grupo exportado tem nome próprio, diferente do valor cru da gold
    assert all(g["nome"] and g["nome"] != g["original"] for g in dimensoes["grupos"])


@pytest.mark.gold
def test_situacoes_sao_as_da_dim_situacao(
    con: duckdb.DuckDBPyConnection, dimensoes: dict[str, Any]
) -> None:
    sql = "SELECT descricao, atendida, ordem FROM dim_situacao ORDER BY ordem, situacao_key"
    linhas = con.execute(sql).fetchall()
    na_gold = [{"nome": d, "atendida": bool(a), "ordem": int(o)} for d, a, o in linhas]
    assert dimensoes["situacoes"] == na_gold
    nomes = [s["nome"] for s in dimensoes["situacoes"]]
    assert "Não informado" in nomes
    assert [s["nome"] for s in dimensoes["situacoes"] if s["atendida"]] == ["Atendida"]


@pytest.mark.gold
def test_grafia_dos_bairros(dimensoes: dict[str, Any]) -> None:
    nomes = [b["nome"] for b in dimensoes["bairros"]]
    assert len(nomes) == len(set(nomes))
    for oficial in (
        "Água Fria",
        "Boa Viagem",
        "Brasília Teimosa",
        "Caxangá",
        "Córrego do Jenipapo",
        "Dois Irmãos",
        "Graças",
        "Hipódromo",
        "Jiquiá",
        "Poço da Panela",
        "Santo Antônio",
        "São José",
        "Tejipió",
        "Torrões",
        "Várzea",
    ):
        assert oficial in nomes, oficial
    for errado in ("Poço", "Agua Fria", "Gracas", "Varzea", "Pau Ferro"):
        assert errado not in nomes, errado
    assert not [n for n in nomes if n.isupper()]


@pytest.mark.gold
def test_dimensoes_do_periodo(dimensoes: dict[str, Any]) -> None:
    assert dimensoes["versao"] == 1
    assert dimensoes["meses"][0] == "2024-01"
    assert dimensoes["meses"][-1] == "2026-06"
    assert len(dimensoes["meses"]) == 30
    assert dimensoes["mes_parcial"] == "2026-06"
    assert dimensoes["periodo"] == {"inicio": "2024-01-01", "fim": "2026-06-19"}
    assert dimensoes["rpas"] == [1, 2, 3, 4, 5, 6]
    assert dimensoes["tratamento"]["linhas_gold"] == LINHAS_GOLD
