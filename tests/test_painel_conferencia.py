"""Conferência dos números do painel web com consultas independentes feitas com DuckDB.

As consultas são deste arquivo: leem a fato e as dimensões da gold direto, sem passar
pelo exportador nem pela vw_chamados. Os valores esperados vão para um JSON temporário
que tests/painel_web/conferencia.mjs compara com resumir() de site/js/dados.js, rodando
sobre os dados gerados a partir da mesma gold num diretório temporário.

Do exportador só vem o dicionário de nomes de bairro (a grafia é conferida em
test_painel_dados.py); nenhum número sai dele.

Os testes com dados fictícios rodam em qualquer máquina com Node; os demais (marcador
`gold`) pulam se a gold não existir. Sem Node, tudo que depende dele pula com aviso.
"""

from __future__ import annotations

import copy
import json
import shutil
import struct
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import duckdb
import pytest

from recife156.config import RAIZ_PROJETO, caminhos_padrao

GOLD = caminhos_padrao().gold_db
CONFERENCIA = RAIZ_PROJETO / "tests" / "painel_web" / "conferencia.mjs"
ILUMINACAO = "ILUMINACAO PUBLICA"
DRENAGEM = "DRENAGEM"
FAIXAS = ("0 dia", "1 a 3 dias", "4 a 7 dias", "8 a 30 dias", "31 a 90 dias", "91 dias ou mais")
MINIMO_CASOS_COM_FILTRO = 12
AVISO_SEM_NODE = (
    "Node.js não encontrado no PATH; instale o Node 20 ou mais novo "
    "para conferir os números do painel web"
)

# Conferências fixas sem filtro: (caminho no resultado de resumir(), formato, texto).
# Se alguma deixar de bater, investigue a gold antes de pensar em mudar o número.
FIXOS = (
    ("total", "inteiro", "263.411"),
    ("atendidos", "inteiro", "199.229"),
    ("emAberto", "inteiro", "64.182"),
    ("destaques.iluminacao.total", "inteiro", "121.577"),
    ("destaques.iluminacao.pctDoTotal", "percentual", "46,2%"),
    ("destaques.iluminacao.pctAtendidos", "percentual", "97,3%"),
    ("destaques.drenagem.total", "inteiro", "22.834"),
    ("destaques.drenagem.pctEmAberto", "percentual", "78,7%"),
    ("destaques.semIluminacao.pctAtendidos", "percentual", "57,1%"),
    ("tempo.media", "decimal1", "20,1"),
    ("tempo.mediana", "decimal0", "3"),
)

# Uma linha por chamado, com os nomes de exibição já resolvidos.
TABELA_GOLD = """
CREATE TABLE chamados AS
SELECT
    d.ano_mes               AS mes,
    d.ano                   AS ano,
    s.grupo_servico         AS grupo_original,
    ng.exibicao             AS grupo,
    nb.exibicao             AS bairro,
    b.rpa                   AS rpa,
    st.descricao            AS situacao,
    st.atendida             AS atendida,
    f.dias_ate_ult_situacao AS dias
FROM gold.fato_chamado f
JOIN gold.dim_data d      ON d.data_key = f.data_demanda_key
JOIN gold.dim_servico s   ON s.servico_key = f.servico_key
JOIN gold.dim_bairro b    ON b.bairro_key = f.bairro_key
JOIN gold.dim_situacao st ON st.situacao_key = f.situacao_key
LEFT JOIN nomes_grupo ng  ON ng.original = s.grupo_servico
LEFT JOIN nomes_bairro nb ON nb.original = b.bairro_nome
"""

TABELA_VAZIA = """
CREATE TABLE chamados (
    mes VARCHAR,
    ano INTEGER,
    grupo_original VARCHAR,
    grupo VARCHAR,
    bairro VARCHAR,
    rpa INTEGER,
    situacao VARCHAR,
    atendida BOOLEAN,
    dias INTEGER
)
"""

SQL_POUCOS = """
SELECT mes, bairro, grupo_original, count(*) AS qtd
FROM chamados
GROUP BY ALL
HAVING count(*) BETWEEN 2 AND 9
ORDER BY qtd, mes, bairro, grupo_original
LIMIT 1
"""

CONTAGENS = "count(*), count(*) FILTER (WHERE atendida), count(*) FILTER (WHERE NOT atendida)"
ATENDIDOS = "count(*), count(*) FILTER (WHERE atendida)"
COM_DIAS = "AND atendida AND dias IS NOT NULL"

COLUNAS_TEMPO = (
    "count(*), avg(dias), median(dias), "
    "quantile_cont(dias, 0.75), quantile_cont(dias, 0.9), max(dias), "
    "count(*) FILTER (WHERE dias <= 3), sum(dias), sum(dias) FILTER (WHERE dias > 90)"
)

COLUNA_FAIXA = """
    CASE
        WHEN dias = 0 THEN '0 dia'
        WHEN dias <= 3 THEN '1 a 3 dias'
        WHEN dias <= 7 THEN '4 a 7 dias'
        WHEN dias <= 30 THEN '8 a 30 dias'
        WHEN dias <= 90 THEN '31 a 90 dias'
        ELSE '91 dias ou mais'
    END AS faixa,
    count(*)
"""

COLUNAS_DESTAQUES = (
    f"count(*) FILTER (WHERE grupo_original = '{ILUMINACAO}'), "
    f"count(*) FILTER (WHERE grupo_original = '{ILUMINACAO}' AND atendida), "
    f"count(*) FILTER (WHERE grupo_original = '{DRENAGEM}'), "
    f"count(*) FILTER (WHERE grupo_original = '{DRENAGEM}' AND atendida), "
    f"count(*) FILTER (WHERE grupo_original IS DISTINCT FROM '{ILUMINACAO}'), "
    f"count(*) FILTER (WHERE grupo_original IS DISTINCT FROM '{ILUMINACAO}' AND atendida)"
)


@dataclass(frozen=True)
class Caso:
    """Filtro do painel descrito por nomes; grupos usam o valor original da gold."""

    nome: str
    mes_inicio: str | None = None
    mes_fim: str | None = None
    rpas: tuple[int, ...] = ()
    bairros: tuple[str, ...] = ()
    grupos: tuple[str, ...] = ()

    @property
    def tem_filtro(self) -> bool:
        return bool(self.mes_inicio or self.mes_fim or self.rpas or self.bairros or self.grupos)


CASOS = (
    Caso("sem filtro"),
    Caso("período: ano de 2025", mes_inicio="2025-01", mes_fim="2025-12"),
    Caso("período: 2026 até o mês parcial", mes_inicio="2026-01"),
    Caso("período: um mês só", mes_inicio="2024-07", mes_fim="2024-07"),
    Caso("uma RPA", rpas=(6,)),
    Caso("várias RPAs", rpas=(1, 3, 5)),
    Caso("um bairro", bairros=("Boa Viagem",)),
    Caso("vários bairros", bairros=("Casa Amarela", "Várzea", "Graças", "Ibura")),
    Caso("um grupo", grupos=(DRENAGEM,)),
    Caso("vários grupos", grupos=("LIMPEZA URBANA", "ARBORIZACAO", "PAVIMENTACAO")),
    Caso("grupo, RPA e período", mes_inicio="2025-01", rpas=(4,), grupos=(ILUMINACAO,)),
    Caso("RPA com bairro de outra RPA", rpas=(6,), bairros=("Boa Viagem", "Casa Amarela")),
    Caso(
        "combinação de tudo",
        mes_inicio="2024-03",
        mes_fim="2025-08",
        rpas=(2, 3),
        bairros=("Casa Amarela", "Água Fria", "Arruda"),
        grupos=(ILUMINACAO, DRENAGEM),
    ),
    Caso("filtro sem nenhum chamado", rpas=(6,), bairros=("Casa Amarela",)),
    Caso("período invertido", mes_inicio="2025-06", mes_fim="2025-01"),
)


# ---------------------------------------------------------------------------
# Valores esperados, calculados só com SQL


@dataclass(frozen=True)
class Consulta:
    """Consultas sobre a tabela chamados, sempre com o filtro do caso aplicado."""

    con: duckdb.DuckDBPyConnection
    onde: str
    parametros: list[Any] = field(default_factory=list)

    def linhas(self, colunas: str, depois: str = "") -> list[tuple[Any, ...]]:
        sql = f"SELECT {colunas} FROM chamados WHERE {self.onde} {depois}"
        return self.con.execute(sql, self.parametros).fetchall()

    def uma(self, colunas: str, depois: str = "") -> tuple[Any, ...]:
        (linha,) = self.linhas(colunas, depois)
        return tuple(linha)


def _pct(parte: int, total: int) -> float | None:
    return 100 * parte / total if total > 0 else None


def _num(valor: Any) -> float | None:
    return None if valor is None else float(valor)


def _totais(total: int, atendidos: int, em_aberto: int) -> dict[str, Any]:
    return {
        "total": total,
        "atendidos": atendidos,
        "emAberto": em_aberto,
        "pctAtendidos": _pct(atendidos, total),
        "pctEmAberto": _pct(em_aberto, total),
    }


def _total_atendidos(total: int, atendidos: int) -> dict[str, Any]:
    return {"total": total, "atendidos": atendidos, "pctAtendidos": _pct(atendidos, total)}


def _rotulo_rpa(rpa: int | None) -> str:
    """Mesmo rótulo que String(rpa) dá no JavaScript."""
    return "null" if rpa is None else str(rpa)


def _consulta(con: duckdb.DuckDBPyConnection, caso: Caso, meses: list[str]) -> Consulta:
    condicoes = ["mes BETWEEN ? AND ?"]
    parametros: list[Any] = [caso.mes_inicio or meses[0], caso.mes_fim or meses[-1]]
    if caso.rpas:
        condicoes.append("list_contains(?::INTEGER[], rpa)")
        parametros.append(list(caso.rpas))
    if caso.bairros:
        condicoes.append("list_contains(?::VARCHAR[], bairro)")
        parametros.append(list(caso.bairros))
    if caso.grupos:
        condicoes.append("list_contains(?::VARCHAR[], grupo_original)")
        parametros.append(list(caso.grupos))
    return Consulta(con, " AND ".join(condicoes), parametros)


def _por_mes(q: Consulta, meses_caso: list[str]) -> dict[str, Any]:
    linhas = q.linhas(f"mes, {CONTAGENS}", "GROUP BY mes")
    contagem = {m: (t, a, ab) for m, t, a, ab in linhas}
    saida: dict[str, Any] = {}
    for mes in meses_caso:
        total, atendidos, em_aberto = contagem.get(mes, (0, 0, 0))
        saida[mes] = {"total": total, "atendidos": atendidos, "emAberto": em_aberto}
    return saida


def _por_ano(q: Consulta, meses_caso: list[str]) -> dict[str, Any]:
    anos = sorted({int(m[:4]) for m in meses_caso})
    linhas_total = q.linhas(f"ano, {CONTAGENS}", "GROUP BY ano")
    contagem = {int(ano): (t, a, ab) for ano, t, a, ab in linhas_total}
    linhas_dias = q.linhas("ano, median(dias), avg(dias)", f"{COM_DIAS} GROUP BY ano")
    dias = {int(ano): (mediana, media) for ano, mediana, media in linhas_dias}
    saida: dict[str, Any] = {}
    for ano in anos:
        total, atendidos, em_aberto = contagem.get(ano, (0, 0, 0))
        mediana, media = dias.get(ano, (None, None))
        saida[str(ano)] = {
            "total": total,
            "atendidos": atendidos,
            "pctAtendidos": _pct(atendidos, total),
            "pctEmAberto": _pct(em_aberto, total),
            "diasMediana": _num(mediana),
            "diasMedia": _num(media),
        }
    return saida


def _tempo(q: Consulta) -> dict[str, Any]:
    n, media, mediana, p75, p90, maximo, ate3, soma, acima90 = q.uma(COLUNAS_TEMPO, COM_DIAS)
    soma = int(soma or 0)
    contagem = dict(q.linhas(COLUNA_FAIXA, f"{COM_DIAS} GROUP BY faixa"))
    faixas: dict[str, Any] = {}
    for faixa in FAIXAS:
        qtd = int(contagem.get(faixa, 0))
        faixas[faixa] = {"total": qtd, "pct": _pct(qtd, n)}
    return {
        "n": n,
        "media": _num(media),
        "mediana": _num(mediana),
        "p75": _num(p75),
        "p90": _num(p90),
        "maximo": None if maximo is None else int(maximo),
        "pctAte3Dias": _pct(ate3, n),
        "pctDiasAcima90": _pct(int(acima90 or 0), soma),
        "faixas": faixas,
    }


def _destaques(q: Consulta, total: int) -> dict[str, Any]:
    il_total, il_atend, dr_total, dr_atend, sem_total, sem_atend = q.uma(COLUNAS_DESTAQUES)

    def destaque(parte: int, atendidos: int) -> dict[str, Any]:
        return {
            "total": parte,
            "pctDoTotal": _pct(parte, total),
            "pctAtendidos": _pct(atendidos, parte),
            "pctEmAberto": _pct(parte - atendidos, parte),
        }

    return {
        "iluminacao": destaque(il_total, il_atend),
        "drenagem": destaque(dr_total, dr_atend),
        "semIluminacao": {"total": sem_total, "pctAtendidos": _pct(sem_atend, sem_total)},
    }


def _esperado(
    con: duckdb.DuckDBPyConnection, caso: Caso, meses: list[str], situacoes: list[str]
) -> dict[str, Any]:
    """Mesmo formato que noFormatoEsperado() de conferencia.mjs."""
    q = _consulta(con, caso, meses)
    inicio, fim = q.parametros[0], q.parametros[1]
    meses_caso = [m for m in meses if inicio <= m <= fim]
    total, atendidos, em_aberto = q.uma(CONTAGENS)

    linhas_grupo = q.linhas(f"grupo, {CONTAGENS}", "GROUP BY grupo")
    por_grupo = {str(grupo): _totais(t, a, ab) for grupo, t, a, ab in linhas_grupo}
    linhas_bairro = q.linhas(f"bairro, {ATENDIDOS}", "GROUP BY bairro")
    por_bairro = {str(bairro): _total_atendidos(t, a) for bairro, t, a in linhas_bairro}
    linhas_rpa = q.linhas(f"rpa, {ATENDIDOS}", "GROUP BY rpa")
    por_rpa = {_rotulo_rpa(rpa): _total_atendidos(t, a) for rpa, t, a in linhas_rpa}
    contagem_situacao = dict(q.linhas("situacao, count(*)", "GROUP BY situacao"))
    por_situacao: dict[str, Any] = {}
    for situacao in situacoes:
        qtd = int(contagem_situacao.get(situacao, 0))
        por_situacao[situacao] = {"total": qtd, "pct": _pct(qtd, total)}

    return {
        **_totais(total, atendidos, em_aberto),
        "porGrupo": por_grupo,
        "porMes": _por_mes(q, meses_caso),
        "porBairro": por_bairro,
        "porRpa": por_rpa,
        "porAno": _por_ano(q, meses_caso),
        "tempo": _tempo(q),
        "porSituacao": por_situacao,
        "destaques": _destaques(q, total),
    }


def _indice(lista: list[Any], valor: Any, tipo: str) -> int:
    if valor not in lista:
        raise AssertionError(f"{tipo} {valor!r} não está no dimensoes.json gerado")
    return lista.index(valor)


def _filtro_js(caso: Caso, dimensoes: dict[str, Any]) -> dict[str, Any]:
    """O filtro do caso no formato de filtrar(): índices nas listas do dimensoes.json."""
    meses = dimensoes["meses"]
    bairros = [b["nome"] for b in dimensoes["bairros"]]
    grupos = [g["original"] for g in dimensoes["grupos"]]
    inicio = None if caso.mes_inicio is None else _indice(meses, caso.mes_inicio, "mês")
    fim = None if caso.mes_fim is None else _indice(meses, caso.mes_fim, "mês")
    return {
        "mesInicio": inicio,
        "mesFim": fim,
        "rpas": list(caso.rpas),
        "bairros": [_indice(bairros, b, "bairro") for b in caso.bairros],
        "grupos": [_indice(grupos, g, "grupo") for g in caso.grupos],
    }


def _caso_json(
    con: duckdb.DuckDBPyConnection, caso: Caso, dimensoes: dict[str, Any], situacoes: list[str]
) -> dict[str, Any]:
    return {
        "nome": caso.nome,
        "filtro": _filtro_js(caso, dimensoes),
        "esperado": _esperado(con, caso, dimensoes["meses"], situacoes),
    }


def _montar_json(
    con: duckdb.DuckDBPyConnection,
    casos: list[Caso],
    dimensoes: dict[str, Any],
    situacoes: list[str],
) -> dict[str, Any]:
    """Conteúdo do JSON que conferencia.mjs lê: {"casos": [{nome, filtro, esperado}]}."""
    casos_json = [_caso_json(con, caso, dimensoes, situacoes) for caso in casos]
    return {"casos": casos_json}


def _valor_no_caminho(objeto: dict[str, Any], caminho: str) -> Any:
    atual: Any = objeto
    for parte in caminho.split("."):
        atual = atual[parte]
    return atual


def _formatar(valor: float, formato: str) -> str:
    """Mesmo texto que formato.js produz (milhar com ponto, decimal com vírgula)."""
    casas = {"inteiro": 0, "decimal0": 0, "decimal1": 1, "percentual": 1}[formato]
    texto = f"{valor:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{texto}%" if formato == "percentual" else texto


# ---------------------------------------------------------------------------
# Node


@pytest.fixture(scope="module")
def node() -> str:
    caminho = shutil.which("node")
    if caminho is None:
        pytest.skip(AVISO_SEM_NODE)
    return caminho


def _rodar(node: str, *argumentos: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [node, str(CONFERENCIA), *(str(a) for a in argumentos)],
        capture_output=True,
        text=True,
        timeout=600,
        cwd=RAIZ_PROJETO,
        check=False,
    )


def _gravar(caminho: Path, conteudo: dict[str, Any]) -> Path:
    texto = json.dumps(conteudo, ensure_ascii=False, allow_nan=False, indent=1)
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def _saida(resultado: subprocess.CompletedProcess[str]) -> str:
    return f"código {resultado.returncode}\n{resultado.stdout}\n{resultado.stderr}"


# ---------------------------------------------------------------------------
# Dados fictícios (não precisam da gold)

DIMENSOES_FICTICIAS: dict[str, Any] = {
    "versao": 1,
    "meses": ["2025-11", "2025-12", "2026-01"],
    "mes_parcial": "2026-01",
    "bairros": [
        {"nome": "Bairro Norte", "rpa": 1},
        {"nome": "Bairro Sem RPA", "rpa": None},
        {"nome": "Bairro Sul", "rpa": 2},
    ],
    "rpas": [1, 2],
    "grupos": [
        {"nome": "Iluminação pública", "original": ILUMINACAO},
        {"nome": "Drenagem", "original": DRENAGEM},
        {"nome": "Praças", "original": "PRACAS"},
    ],
    "situacoes": [
        {"nome": "Cadastrada", "atendida": False, "ordem": 1},
        {"nome": "Atendida", "atendida": True, "ordem": 7},
        {"nome": "Não informado", "atendida": False, "ordem": 99},
    ],
}

# (mês, bairro, grupo, situação, dias) como índices; None = sem dias
LINHAS_FICTICIAS = (
    (0, 0, 0, 1, 0),
    (0, 0, 0, 1, 2),
    (0, 2, 1, 0, None),
    (0, 2, 0, 1, 5),
    (1, 1, 2, 1, 100),
    (1, 0, 1, 0, None),
    (2, 2, 0, 1, 10),
    (2, 1, 1, 1, 3),
)

CASOS_FICTICIOS = (
    Caso("sem filtro"),
    Caso("uma RPA", rpas=(1,)),
    Caso("bairro sem RPA", bairros=("Bairro Sem RPA",)),
    Caso("bairro sem RPA com filtro de RPA", rpas=(1, 2), bairros=("Bairro Sem RPA",)),
    Caso("RPA, grupo e período", mes_inicio="2025-12", rpas=(2,), grupos=(ILUMINACAO,)),
    Caso("período até o fim", mes_inicio="2025-12"),
    Caso("período invertido", mes_inicio="2026-01", mes_fim="2025-11"),
)


def _gravar_dados_ficticios(pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    n = len(LINHAS_FICTICIAS)
    colunas = [bytes(linha[i] for linha in LINHAS_FICTICIAS) for i in range(4)]
    dias = [0xFFFF if linha[4] is None else linha[4] for linha in LINHAS_FICTICIAS]
    cabecalho = struct.pack("<4sBBI6x", b"R156", 1, 0, n)
    conteudo = cabecalho + b"".join(colunas) + struct.pack(f"<{n}H", *dias)
    (pasta / "chamados.bin").write_bytes(conteudo)
    texto = json.dumps(DIMENSOES_FICTICIAS, ensure_ascii=False)
    (pasta / "dimensoes.json").write_text(texto, encoding="utf-8")


def _con_ficticia() -> duckdb.DuckDBPyConnection:
    d = DIMENSOES_FICTICIAS
    con = duckdb.connect()
    con.execute(TABELA_VAZIA)
    linhas = []
    for mes, bairro, grupo, situacao, dias in LINHAS_FICTICIAS:
        nome_mes = d["meses"][mes]
        linha = (
            nome_mes,
            int(nome_mes[:4]),
            d["grupos"][grupo]["original"],
            d["grupos"][grupo]["nome"],
            d["bairros"][bairro]["nome"],
            d["bairros"][bairro]["rpa"],
            d["situacoes"][situacao]["nome"],
            d["situacoes"][situacao]["atendida"],
            dias,
        )
        linhas.append(linha)
    con.executemany("INSERT INTO chamados VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    return con


def test_casos_cobrem_o_pedido() -> None:
    com_filtro = [c for c in CASOS if c.tem_filtro]
    # mais o caso com poucos chamados, escolhido na gold
    assert len(com_filtro) >= MINIMO_CASOS_COM_FILTRO
    assert any(not c.tem_filtro for c in CASOS)
    assert any(c.mes_inicio and not (c.rpas or c.bairros or c.grupos) for c in com_filtro)
    assert any(len(c.rpas) == 1 and not c.bairros for c in com_filtro)
    assert any(len(c.rpas) > 1 for c in com_filtro)
    assert any(len(c.bairros) == 1 and not c.rpas for c in com_filtro)
    assert any(len(c.bairros) > 1 and not c.rpas for c in com_filtro)
    assert any(len(c.grupos) == 1 and not c.rpas for c in com_filtro)
    assert any(len(c.grupos) > 1 for c in com_filtro)
    assert any(c.mes_inicio and c.mes_fim and c.rpas and c.bairros and c.grupos for c in CASOS)
    assert len({c.nome for c in CASOS}) == len(CASOS)


def test_formatar_igual_ao_formato_js() -> None:
    assert _formatar(263411, "inteiro") == "263.411"
    assert _formatar(1234567.891, "decimal1") == "1.234.567,9"
    assert _formatar(46.16, "percentual") == "46,2%"
    assert _formatar(97.34, "percentual") == "97,3%"
    assert _formatar(20.14, "decimal1") == "20,1"
    assert _formatar(3.0, "decimal0") == "3"


def test_esperado_com_dados_ficticios() -> None:
    """Confere o SQL deste arquivo com contas feitas à mão, sem Node e sem gold."""
    con = _con_ficticia()
    try:
        meses = DIMENSOES_FICTICIAS["meses"]
        situacoes = [s["nome"] for s in DIMENSOES_FICTICIAS["situacoes"]]
        tudo = _esperado(con, Caso("sem filtro"), meses, situacoes)
        caso_vazio = Caso("vazio", rpas=(1,), bairros=("Bairro Sul",))
        vazio = _esperado(con, caso_vazio, meses, situacoes)
    finally:
        con.close()
    assert (tudo["total"], tudo["atendidos"], tudo["emAberto"]) == (8, 6, 2)
    assert tudo["pctAtendidos"] == 75.0
    # dias dos atendidos: 0, 2, 3, 5, 10, 100
    tempo = tudo["tempo"]
    assert tempo["n"] == 6
    assert tempo["mediana"] == 4.0
    assert tempo["media"] == pytest.approx(120 / 6)
    assert tempo["p75"] == pytest.approx(8.75)
    assert tempo["maximo"] == 100
    assert tempo["pctAte3Dias"] == 50.0
    assert tempo["pctDiasAcima90"] == pytest.approx(100 * 100 / 120)
    assert tempo["faixas"]["91 dias ou mais"] == {"total": 1, "pct": 100 / 6}
    assert tudo["porRpa"]["null"] == {"total": 2, "atendidos": 2, "pctAtendidos": 100.0}
    assert tudo["porSituacao"]["Não informado"] == {"total": 0, "pct": 0.0}
    assert tudo["destaques"]["iluminacao"]["total"] == 4
    assert tudo["destaques"]["semIluminacao"] == {"total": 4, "pctAtendidos": 50.0}
    assert list(tudo["porMes"]) == meses
    assert tudo["porAno"]["2025"]["diasMediana"] == 3.5
    # filtro que não deixa nada: zeros e percentuais nulos, nada de divisão por zero
    assert vazio["total"] == 0
    assert vazio["pctAtendidos"] is None
    assert vazio["porGrupo"] == {}
    assert vazio["tempo"]["mediana"] is None
    assert vazio["tempo"]["maximo"] is None
    assert vazio["porSituacao"]["Atendida"] == {"total": 0, "pct": None}


def test_conferencia_com_dados_ficticios(node: str, tmp_path: Path) -> None:
    pasta = tmp_path / "dados"
    _gravar_dados_ficticios(pasta)
    con = _con_ficticia()
    try:
        situacoes = [s["nome"] for s in DIMENSOES_FICTICIAS["situacoes"]]
        conteudo = _montar_json(con, list(CASOS_FICTICIOS), DIMENSOES_FICTICIAS, situacoes)
    finally:
        con.close()
    resultado = _rodar(node, _gravar(tmp_path / "esperado.json", conteudo), pasta)
    assert resultado.returncode == 0, _saida(resultado)
    total = len(CASOS_FICTICIOS)
    assert f"{total} de {total} conferências passaram" in resultado.stdout


def test_conferencia_acusa_divergencia_com_dados_ficticios(node: str, tmp_path: Path) -> None:
    pasta = tmp_path / "dados"
    _gravar_dados_ficticios(pasta)
    con = _con_ficticia()
    try:
        situacoes = [s["nome"] for s in DIMENSOES_FICTICIAS["situacoes"]]
        conteudo = _montar_json(con, [Caso("sem filtro")], DIMENSOES_FICTICIAS, situacoes)
    finally:
        con.close()
    conteudo["casos"][0]["esperado"]["tempo"]["mediana"] = 4.5
    resultado = _rodar(node, _gravar(tmp_path / "esperado.json", conteudo), pasta)
    assert resultado.returncode == 1, _saida(resultado)
    assert "FALHOU sem filtro" in resultado.stderr
    assert "tempo.mediana" in resultado.stderr


def test_conferencia_sem_casos(node: str, tmp_path: Path) -> None:
    pasta = tmp_path / "dados"
    _gravar_dados_ficticios(pasta)
    resultado = _rodar(node, _gravar(tmp_path / "vazio.json", {"casos": []}), pasta)
    assert resultado.returncode == 1, _saida(resultado)
    assert "nenhum caso" in resultado.stderr


def test_conferencia_com_arquivo_inexistente(node: str, tmp_path: Path) -> None:
    pasta = tmp_path / "dados"
    _gravar_dados_ficticios(pasta)
    resultado = _rodar(node, tmp_path / "nao_existe.json", pasta)
    assert resultado.returncode == 2, _saida(resultado)
    assert "não consegui carregar" in resultado.stderr
    # pasta de dados inexistente também é erro de carga, não falso positivo
    esperado = _gravar(tmp_path / "esperado.json", {"casos": []})
    resultado = _rodar(node, esperado, tmp_path / "sem_dados")
    assert resultado.returncode == 2, _saida(resultado)


def test_conferencia_com_json_invalido(node: str, tmp_path: Path) -> None:
    pasta = tmp_path / "dados"
    _gravar_dados_ficticios(pasta)
    invalido = tmp_path / "invalido.json"
    invalido.write_text("{isto não é json", encoding="utf-8")
    resultado = _rodar(node, invalido, pasta)
    assert resultado.returncode == 2, _saida(resultado)


def test_conferencia_sem_argumentos(node: str) -> None:
    resultado = _rodar(node)
    assert resultado.returncode == 2, _saida(resultado)
    assert "uso:" in resultado.stderr


# ---------------------------------------------------------------------------
# Gold real


@pytest.fixture(scope="module")
def pasta_gold(exportador: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not GOLD.exists():
        pytest.skip(f"gold não encontrada em {GOLD}; rode o pipeline antes")
    pasta = tmp_path_factory.mktemp("conferencia") / "dados"
    exportador.exportar(GOLD, pasta)
    return pasta


@pytest.fixture(scope="module")
def dimensoes_gold(pasta_gold: Path) -> dict[str, Any]:
    return json.loads((pasta_gold / "dimensoes.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def con_gold(
    pasta_gold: Path, exportador: ModuleType, dimensoes_gold: dict[str, Any]
) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect()
    caminho = str(GOLD).replace("'", "''")
    con.execute(f"ATTACH '{caminho}' AS gold (READ_ONLY)")
    con.execute("CREATE TABLE nomes_grupo (original VARCHAR, exibicao VARCHAR)")
    grupos = [(g["original"], g["nome"]) for g in dimensoes_gold["grupos"]]
    con.executemany("INSERT INTO nomes_grupo VALUES (?, ?)", grupos)
    con.execute("CREATE TABLE nomes_bairro (original VARCHAR, exibicao VARCHAR)")
    sql_bairros = "SELECT DISTINCT bairro_nome FROM gold.dim_bairro"
    originais = [linha[0] for linha in con.execute(sql_bairros).fetchall()]
    bairros = [(b, exportador.nome_bairro(b)) for b in originais if b is not None]
    con.executemany("INSERT INTO nomes_bairro VALUES (?, ?)", bairros)
    con.execute(TABELA_GOLD)
    yield con
    con.close()


@pytest.fixture(scope="module")
def situacoes_gold(con_gold: duckdb.DuckDBPyConnection) -> list[str]:
    sql = "SELECT descricao FROM gold.dim_situacao ORDER BY ordem, situacao_key"
    return [linha[0] for linha in con_gold.execute(sql).fetchall()]


@pytest.fixture(scope="module")
def casos_gold(con_gold: duckdb.DuckDBPyConnection) -> list[Caso]:
    linha = con_gold.execute(SQL_POUCOS).fetchone()
    assert linha is not None, "nenhuma combinação de mês, bairro e grupo com 2 a 9 chamados"
    mes, bairro, grupo, _ = linha
    poucos = Caso(
        f"poucos chamados: {bairro}, {grupo}, {mes}",
        mes_inicio=mes,
        mes_fim=mes,
        bairros=(bairro,),
        grupos=(grupo,),
    )
    return [*CASOS, poucos]


@pytest.fixture(scope="module")
def esperado_gold(
    con_gold: duckdb.DuckDBPyConnection,
    casos_gold: list[Caso],
    dimensoes_gold: dict[str, Any],
    situacoes_gold: list[str],
) -> dict[str, Any]:
    conteudo = _montar_json(con_gold, casos_gold, dimensoes_gold, situacoes_gold)
    conteudo["fixos"] = [{"caminho": c, "formato": f, "valor": v} for c, f, v in FIXOS]
    return conteudo


@pytest.mark.gold
def test_tabela_de_conferencia_completa(con_gold: duckdb.DuckDBPyConnection) -> None:
    sql = "SELECT count(*), count(grupo), count(bairro), count(mes) FROM chamados"
    total, com_grupo, com_bairro, com_mes = con_gold.execute(sql).fetchone() or (0, 0, 0, 0)
    assert total == 263_411
    assert com_grupo == total, "grupo da gold sem nome no dimensoes.json"
    assert com_bairro == total, "bairro da gold sem nome de exibição"
    assert com_mes == total


@pytest.mark.gold
def test_meses_da_gold_iguais_aos_do_painel(
    con_gold: duckdb.DuckDBPyConnection, dimensoes_gold: dict[str, Any]
) -> None:
    sql = "SELECT min(mes), max(mes) FROM chamados"
    inicio, fim = con_gold.execute(sql).fetchone() or ("", "")
    meses = []
    ano, mes = int(inicio[:4]), int(inicio[5:])
    while f"{ano:04d}-{mes:02d}" <= fim:
        meses.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    assert meses == dimensoes_gold["meses"]


@pytest.mark.gold
def test_conferencias_fixas_na_gold(esperado_gold: dict[str, Any]) -> None:
    """Os números fixos do pedido, conferidos só com o SQL (sem depender do Node)."""
    por_nome = {c["nome"]: c["esperado"] for c in esperado_gold["casos"]}
    sem_filtro = por_nome["sem filtro"]
    divergentes = []
    for caminho, formato, valor in FIXOS:
        obtido = _formatar(_valor_no_caminho(sem_filtro, caminho), formato)
        if obtido != valor:
            divergentes.append(f"{caminho}: esperado {valor}, a gold dá {obtido}")
    assert divergentes == [], "conferência fixa divergiu da gold"


@pytest.mark.gold
def test_casos_da_gold_incluem_poucos_e_nenhum_chamado(esperado_gold: dict[str, Any]) -> None:
    casos = esperado_gold["casos"]
    com_filtro = [c for c in casos if c["nome"] != "sem filtro"]
    assert len(com_filtro) >= MINIMO_CASOS_COM_FILTRO
    totais = {c["nome"]: c["esperado"]["total"] for c in casos}
    poucos = [t for nome, t in totais.items() if nome.startswith("poucos chamados")]
    assert len(poucos) == 1
    assert 2 <= poucos[0] <= 9
    assert totais["filtro sem nenhum chamado"] == 0
    assert totais["período invertido"] == 0
    assert totais["RPA com bairro de outra RPA"] == totais["um bairro"]
    assert 0 < totais["combinação de tudo"] < totais["sem filtro"]


@pytest.mark.gold
def test_resumir_bate_com_a_gold(
    node: str, tmp_path: Path, pasta_gold: Path, esperado_gold: dict[str, Any]
) -> None:
    arquivo = _gravar(tmp_path / "esperado.json", esperado_gold)
    resultado = _rodar(node, arquivo, pasta_gold)
    assert resultado.returncode == 0, _saida(resultado)
    total = len(esperado_gold["casos"]) + 1  # mais o bloco das conferências fixas
    assert f"{total} de {total} conferências passaram" in resultado.stdout


@pytest.mark.gold
def test_conferencia_acusa_divergencia_na_gold(
    node: str, tmp_path: Path, pasta_gold: Path, esperado_gold: dict[str, Any]
) -> None:
    alterado = copy.deepcopy(esperado_gold)
    alterado["casos"] = alterado["casos"][:1]
    alterado["casos"][0]["esperado"]["total"] += 1
    alterado["fixos"] = [{"caminho": "total", "formato": "inteiro", "valor": "263.412"}]
    resultado = _rodar(node, _gravar(tmp_path / "alterado.json", alterado), pasta_gold)
    assert resultado.returncode == 1, _saida(resultado)
    assert "FALHOU sem filtro" in resultado.stderr
    assert "FALHOU conferências fixas" in resultado.stderr
