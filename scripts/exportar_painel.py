"""Exporta os dados do painel web estático a partir da gold.

Lê só a gold, em modo somente leitura, e grava em site/dados/:

- chamados.bin: arquivo binário colunar, little-endian, uma posição por chamado;
- dimensoes.json: meses, bairros, grupos e situações, números do tratamento e fonte.

Layout do chamados.bin (versão 1)

    cabeçalho de 16 bytes
      0..3    b"R156"
      4       versão (1)
      5       reservado (0)
      6..9    uint32 com o número de linhas N
      10..15  reservados (0)
    colunas, uma depois da outra
      mes       uint8  x N   índice em dimensoes.meses (mês de abertura)
      bairro    uint8  x N   índice em dimensoes.bairros
      grupo     uint8  x N   índice em dimensoes.grupos
      situacao  uint8  x N   índice em dimensoes.situacoes
      dias      uint16 x N   dias até a última situação; 65535 quando não há

As linhas saem ordenadas por (mes, grupo, bairro, situacao, dias), o que deixa as
colunas cheias de repetição e comprime bem na transferência. Nenhuma coluna de
endereço, logradouro, número ou coordenada é exportada.

Uso: uv run python scripts/exportar_painel.py [--gold ARQUIVO] [--saida PASTA]
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
import unicodedata
from array import array
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from recife156.config import RAIZ_PROJETO, caminhos_padrao

MAGIC = b"R156"
VERSAO = 1
CABECALHO = struct.Struct("<4sBBI6x")  # 16 bytes
DIAS_NULO = 0xFFFF
MAX_CATEGORIAS = 256  # índices cabem em uint8

ARQUIVO_BIN = "chamados.bin"
ARQUIVO_JSON = "dimensoes.json"
SAIDA_PADRAO = RAIZ_PROJETO / "site" / "dados"

FONTE = {
    "nome": (
        "Portal de Dados Abertos da Prefeitura do Recife, "
        "Central de Atendimento de Serviços da Emlurb 156"
    ),
    "url": (
        "https://dados.recife.pe.gov.br/dataset/central-de-atendimento-de-servicos-da-emlurb-156"
    ),
    "licenca": "ODbL",
    "licenca_url": "https://opendatacommons.org/licenses/odbl/1-0/",
}

# Nomes de exibição. A gold guarda os textos em maiúsculas e sem acento; as chaves
# daqui estão nesse formato (ver chave()). Valor novo na fonte sem entrada aqui faz a
# exportação parar, para não publicar nome errado sem perceber.
GRUPOS_EXIBICAO: dict[str, str] = {
    "ILUMINACAO PUBLICA": "Iluminação pública",
    "LIMPEZA URBANA": "Limpeza urbana",
    "ARBORIZACAO": "Arborização",
    "DRENAGEM": "Drenagem",
    "PAVIMENTACAO": "Pavimentação",
    "DENUNCIAS": "Denúncias",
    "MANUT. URBANA": "Manutenção urbana",
    "FISCALIZACAO URBANA": "Fiscalização urbana",
    "COLETA URBANA": "Coleta urbana",
    "PRACAS": "Praças",
    "ESCADARIA": "Escadaria",
    "MACRODRENAGEM": "Macrodrenagem",
    "PROJETOS": "Projetos",
    "POSTE": "Poste",
    "ACAO EDUCATIVA": "Ação educativa",
    "SEMENTEIRA": "Sementeira",
    "PLANEJAMENTO DE LIMPEZA URBANA": "Planejamento de limpeza urbana",
    "COLETA SELETIVA": "Coleta seletiva",
    "ILUMINACAO PROVISORIA": "Iluminação provisória",
    "DENUNCIA VEICULO": "Denúncia de veículo",
    "REPOSICAO DE PLACAS": "Reposição de placas",
    "SEMAFOROS": "Semáforos",
    "CALCADAS ARVORES": "Calçadas e árvores",
    "CONSERVACAO": "Conservação",
    "LUMINARIAS": "Luminárias",
    "NAO INFORMADO": "Não informado",
}

# Grafia oficial dos bairros do Recife. Três valores da fonte juntam dois nomes
# ("Alto do Mandu Sitio Grande", "Cohab Ibura de Cima", "Sitio dos Pintos Sao Bras");
# eles aparecem com barra para não sugerir um bairro que não existe.
BAIRROS_EXIBICAO: dict[str, str] = {
    "AFLITOS": "Aflitos",
    "AFOGADOS": "Afogados",
    "AGUA FRIA": "Água Fria",
    "ALTO DO MANDU": "Alto do Mandu",
    "ALTO DO MANDU SITIO GRANDE": "Alto do Mandu / Sítio Grande",
    "ALTO JOSE BONIFACIO": "Alto José Bonifácio",
    "ALTO JOSE DO PINHO": "Alto José do Pinho",
    "ALTO SANTA TEREZINHA": "Alto Santa Terezinha",
    "APIPUCOS": "Apipucos",
    "AREIAS": "Areias",
    "ARRUDA": "Arruda",
    "BARRO": "Barro",
    "BEBERIBE": "Beberibe",
    "BOA VIAGEM": "Boa Viagem",
    "BOA VISTA": "Boa Vista",
    "BOMBA DO HEMETERIO": "Bomba do Hemetério",
    "BONGI": "Bongi",
    "BRASILIA TEIMOSA": "Brasília Teimosa",
    "BREJO DA GUABIRABA": "Brejo da Guabiraba",
    "BREJO DE BEBERIBE": "Brejo de Beberibe",
    "CABANGA": "Cabanga",
    "CACOTE": "Caçote",
    "CAJUEIRO": "Cajueiro",
    "CAMPINA DO BARRETO": "Campina do Barreto",
    "CAMPO GRANDE": "Campo Grande",
    "CASA AMARELA": "Casa Amarela",
    "CASA FORTE": "Casa Forte",
    "CAXANGA": "Caxangá",
    "CIDADE UNIVERSITARIA": "Cidade Universitária",
    "COELHOS": "Coelhos",
    "COHAB": "Cohab",
    "COHAB IBURA DE CIMA": "Cohab / Ibura de Cima",
    "COQUEIRAL": "Coqueiral",
    "CORDEIRO": "Cordeiro",
    "CORREGO DO JENIPAPO": "Córrego do Jenipapo",
    "CURADO": "Curado",
    "DERBY": "Derby",
    "DOIS IRMAOS": "Dois Irmãos",
    "DOIS UNIDOS": "Dois Unidos",
    "ENCRUZILHADA": "Encruzilhada",
    "ENGENHO DO MEIO": "Engenho do Meio",
    "ESPINHEIRO": "Espinheiro",
    "ESTANCIA": "Estância",
    "FUNDAO": "Fundão",
    "GRACAS": "Graças",
    "GUABIRABA": "Guabiraba",
    "HIPODROMO": "Hipódromo",
    "IBURA": "Ibura",
    "ILHA DO LEITE": "Ilha do Leite",
    "ILHA DO RETIRO": "Ilha do Retiro",
    "ILHA JOANA BEZERRA": "Ilha Joana Bezerra",
    "IMBIRIBEIRA": "Imbiribeira",
    "IPSEP": "Ipsep",
    "IPUTINGA": "Iputinga",
    "JAQUEIRA": "Jaqueira",
    "JARDIM SAO PAULO": "Jardim São Paulo",
    "JIQUIA": "Jiquiá",
    "JORDAO": "Jordão",
    "LINHA DO TIRO": "Linha do Tiro",
    "MACAXEIRA": "Macaxeira",
    "MADALENA": "Madalena",
    "MANGABEIRA": "Mangabeira",
    "MANGUEIRA": "Mangueira",
    "MONTEIRO": "Monteiro",
    "MORRO DA CONCEICAO": "Morro da Conceição",
    "MUSTARDINHA": "Mustardinha",
    "NOVA DESCOBERTA": "Nova Descoberta",
    "PAISSANDU": "Paissandu",
    "PARNAMIRIM": "Parnamirim",
    "PASSARINHO": "Passarinho",
    "PAU FERRO": "Pau-Ferro",
    "PAU-FERRO": "Pau-Ferro",
    "PEIXINHOS": "Peixinhos",
    "PINA": "Pina",
    # a fonte abrevia; o bairro oficial é Poço da Panela
    "POCO": "Poço da Panela",
    "POCO DA PANELA": "Poço da Panela",
    "PONTO DE PARADA": "Ponto de Parada",
    "PORTO DA MADEIRA": "Porto da Madeira",
    "PRADO": "Prado",
    "RECIFE": "Recife",
    "ROSARINHO": "Rosarinho",
    "SAN MARTIN": "San Martin",
    "SANCHO": "Sancho",
    "SANTANA": "Santana",
    "SANTO AMARO": "Santo Amaro",
    "SANTO ANTONIO": "Santo Antônio",
    "SAO JOSE": "São José",
    "SITIO DOS PINTOS": "Sítio dos Pintos",
    "SITIO DOS PINTOS SAO BRAS": "Sítio dos Pintos / São Brás",
    "SOLEDADE": "Soledade",
    "TAMARINEIRA": "Tamarineira",
    "TEJIPIO": "Tejipió",
    "TORRE": "Torre",
    "TORREAO": "Torreão",
    "TORROES": "Torrões",
    "TOTO": "Totó",
    "VARZEA": "Várzea",
    "VASCO DA GAMA": "Vasco da Gama",
    "ZUMBI": "Zumbi",
    # valores especiais da fonte e da gold
    "BAIRRO NAO INFORMADO": "Bairro não informado",
    "INDEFINIDO": "Indefinido",
    "NAO INFORMADO": "Não informado",
}


class ErroExportacao(RuntimeError):
    """A gold não tem o que o painel precisa, ou tem algo inconsistente."""


class NomeSemExibicao(ErroExportacao):
    """Valor da gold sem nome de exibição no dicionário do script."""


@dataclass(frozen=True)
class LinhaGold:
    """Contagem de chamados por combinação das colunas exportadas."""

    ano_mes: str | None
    grupo: str | None
    bairro: str | None
    rpa: int | None
    situacao: str | None
    dias: int | None
    qtd: int


@dataclass(frozen=True)
class Situacao:
    chave: int
    codigo: str
    descricao: str
    atendida: bool
    ordem: int


@dataclass(frozen=True)
class DadosGold:
    primeira_demanda: date
    ultima_demanda: date
    linhas_fato: int
    fora_escopo_antigos: int
    linhas_bronze: int
    versoes_antigas_removidas: int
    linhas_silver: int
    baixado_em: date
    situacoes: list[Situacao]
    linhas: list[LinhaGold]


@dataclass(frozen=True)
class Exportacao:
    pasta: Path
    linhas: int
    bytes_bin: int
    bytes_json: int


def chave(texto: str) -> str:
    """Maiúsculas, sem acento e com espaços colapsados (mesma regra da silver)."""
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return " ".join(sem_acento.upper().split())


def _nome(valor: str | None, dicionario: dict[str, str], tipo: str) -> str:
    if valor is None:
        raise NomeSemExibicao(f"{tipo} nulo na gold; não há como dar nome de exibição")
    nome = dicionario.get(chave(valor))
    if nome is None:
        raise NomeSemExibicao(
            f"{tipo} sem nome de exibição: {valor!r}. "
            "Inclua no dicionário em scripts/exportar_painel.py."
        )
    return nome


def nome_grupo(valor: str | None) -> str:
    return _nome(valor, GRUPOS_EXIBICAO, "grupo de serviço")


def nome_bairro(valor: str | None) -> str:
    return _nome(valor, BAIRROS_EXIBICAO, "bairro")


def conferir_nomes(
    valores: set[str | None], funcao: Callable[[str | None], str], tipo: str
) -> None:
    """Junta todos os valores sem nome numa mensagem só."""
    faltando = []
    for valor in valores:
        try:
            funcao(valor)
        except NomeSemExibicao:
            faltando.append(repr(valor))
    if faltando:
        raise NomeSemExibicao(
            f"{len(faltando)} {tipo} sem nome de exibição: {', '.join(sorted(faltando))}. "
            "Inclua no dicionário em scripts/exportar_painel.py."
        )


def lista_meses(inicio: date, fim: date) -> list[str]:
    """Meses "AAAA-MM" de inicio até fim, inclusive."""
    if fim < inicio:
        raise ValueError(f"fim ({fim}) antes do início ({inicio})")
    meses = []
    ano, mes = inicio.year, inicio.month
    while (ano, mes) <= (fim.year, fim.month):
        meses.append(f"{ano:04d}-{mes:02d}")
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return meses


def mes_parcial(fim: date) -> str | None:
    """O mês da última data, se ela não for o último dia do mês."""
    return None if (fim + timedelta(days=1)).month != fim.month else f"{fim:%Y-%m}"


def _ordem_alfabetica(nome: str) -> tuple[str, str]:
    return (chave(nome), nome)


def _como_data(valor: date | datetime) -> date:
    return valor.date() if isinstance(valor, datetime) else valor


def _uma_linha(con: duckdb.DuckDBPyConnection, sql: str, tabela: str) -> tuple[Any, ...]:
    linha = con.execute(sql).fetchone()
    if linha is None or any(v is None for v in linha):
        raise ErroExportacao(f"{tabela} vazia ou incompleta na gold")
    return linha


def ler_gold(gold: Path) -> DadosGold:
    if not gold.exists():
        raise FileNotFoundError(f"gold não encontrada em {gold}. Rode `make all` antes.")
    con = duckdb.connect(str(gold), read_only=True)
    try:
        primeira, ultima, linhas_fato, fora_escopo = _uma_linha(
            con,
            "SELECT primeira_demanda, ultima_demanda, linhas_fato, fora_escopo_antigos "
            "FROM meta_gold",
            "meta_gold",
        )
        bronze, versoes, silver = _uma_linha(
            con,
            "SELECT linhas_bronze, removidas_versao_antiga, linhas_silver FROM meta_silver",
            "meta_silver",
        )
        (baixado_em,) = _uma_linha(
            con, "SELECT max(baixado_em) FROM meta_ingestao", "meta_ingestao"
        )
        situacoes = [
            Situacao(int(k), str(c), str(d), bool(a), int(o))
            for k, c, d, a, o in con.execute(
                "SELECT situacao_key, situacao, descricao, atendida, ordem "
                "FROM dim_situacao ORDER BY ordem, situacao_key"
            ).fetchall()
        ]
        linhas = [
            LinhaGold(*linha)
            for linha in con.execute(
                "SELECT ano_mes, grupo_servico, bairro_nome, rpa, situacao, "
                "dias_ate_ult_situacao, count(*) "
                "FROM vw_chamados GROUP BY ALL"
            ).fetchall()
        ]
    finally:
        con.close()
    return DadosGold(
        primeira_demanda=_como_data(primeira),
        ultima_demanda=_como_data(ultima),
        linhas_fato=int(linhas_fato),
        fora_escopo_antigos=int(fora_escopo),
        linhas_bronze=int(bronze),
        versoes_antigas_removidas=int(versoes),
        linhas_silver=int(silver),
        baixado_em=_como_data(baixado_em),
        situacoes=situacoes,
        linhas=linhas,
    )


def _indices_unicos(nomes: list[str], tipo: str) -> None:
    repetidos = [n for n, q in Counter(nomes).items() if q > 1]
    if repetidos:
        raise ErroExportacao(f"nome de exibição repetido em {tipo}: {', '.join(repetidos)}")
    if len(nomes) > MAX_CATEGORIAS:
        raise ErroExportacao(f"{len(nomes)} {tipo}; o formato aceita no máximo {MAX_CATEGORIAS}")


def montar(dados: DadosGold) -> tuple[bytes, dict[str, Any]]:
    """Monta o conteúdo do chamados.bin e do dimensoes.json. Não grava nada."""
    if not dados.linhas:
        raise ErroExportacao("vw_chamados sem nenhuma linha na gold")
    total = sum(linha.qtd for linha in dados.linhas)
    if total != dados.linhas_fato:
        raise ErroExportacao(
            f"vw_chamados tem {total} linhas e meta_gold diz {dados.linhas_fato}; "
            "a gold está inconsistente, rode o pipeline de novo"
        )

    conferir_nomes({linha.grupo for linha in dados.linhas}, nome_grupo, "grupos de serviço")
    conferir_nomes({linha.bairro for linha in dados.linhas}, nome_bairro, "bairros")

    # meses
    meses = lista_meses(dados.primeira_demanda, dados.ultima_demanda)
    idx_mes = {m: i for i, m in enumerate(meses)}
    fora = sorted({str(linha.ano_mes) for linha in dados.linhas if linha.ano_mes not in idx_mes})
    if fora:
        raise ErroExportacao(f"mês de abertura fora do período da gold: {', '.join(fora)}")

    # grupos, do maior para o menor
    total_grupo: Counter[str] = Counter()
    for linha in dados.linhas:
        total_grupo[str(linha.grupo)] += linha.qtd
    grupos = sorted(total_grupo, key=lambda g: (-total_grupo[g], g))
    nomes_grupo = [nome_grupo(g) for g in grupos]
    _indices_unicos(nomes_grupo, "grupos")
    idx_grupo = {g: i for i, g in enumerate(grupos)}

    # bairros, pela chave normalizada; a RPA tem de ser uma só por bairro
    rpas_bairro: dict[str, set[int | None]] = {}
    for linha in dados.linhas:
        nome = nome_bairro(linha.bairro)
        rpas_bairro.setdefault(nome, set()).add(linha.rpa)
    divergentes = sorted(n for n, r in rpas_bairro.items() if len(r) > 1)
    if divergentes:
        raise ErroExportacao(f"bairro com mais de uma RPA na gold: {', '.join(divergentes)}")
    nomes_bairro = sorted(rpas_bairro, key=_ordem_alfabetica)
    _indices_unicos(nomes_bairro, "bairros")
    idx_bairro = {n: i for i, n in enumerate(nomes_bairro)}

    # todas as situações da dim_situacao, na ordem dela, inclusive o membro
    # "Não informado" (chave -1), mesmo quando não tem chamado
    presentes = {linha.situacao for linha in dados.linhas}
    situacoes = list(dados.situacoes)
    if not situacoes:
        raise ErroExportacao("dim_situacao vazia na gold")
    idx_situacao = {s.codigo: i for i, s in enumerate(situacoes)}
    sem_dim = sorted(str(s) for s in presentes if s not in idx_situacao)
    if sem_dim:
        raise ErroExportacao(f"situação sem registro na dim_situacao: {', '.join(sem_dim)}")
    _indices_unicos([s.descricao for s in situacoes], "situações")

    # linhas indexadas e ordenadas
    indexadas: list[tuple[int, int, int, int, int, int]] = []
    for linha in dados.linhas:
        if linha.dias is None:
            dias = DIAS_NULO
        else:
            dias = int(linha.dias)
            if not 0 <= dias < DIAS_NULO:
                raise ErroExportacao(f"dias até a última situação fora da faixa aceita: {dias}")
        indexadas.append(
            (
                idx_mes[str(linha.ano_mes)],
                idx_grupo[str(linha.grupo)],
                idx_bairro[nome_bairro(linha.bairro)],
                idx_situacao[str(linha.situacao)],
                dias,
                linha.qtd,
            )
        )
    indexadas.sort()

    col_mes, col_bairro, col_grupo, col_situacao = (array("B") for _ in range(4))
    col_dias = array("H")
    for mes, grupo, bairro, situacao, dias, qtd in indexadas:
        col_mes.extend([mes] * qtd)
        col_bairro.extend([bairro] * qtd)
        col_grupo.extend([grupo] * qtd)
        col_situacao.extend([situacao] * qtd)
        col_dias.extend([dias] * qtd)
    if sys.byteorder == "big":
        col_dias.byteswap()

    binario = b"".join(
        [
            CABECALHO.pack(MAGIC, VERSAO, 0, total),
            col_mes.tobytes(),
            col_bairro.tobytes(),
            col_grupo.tobytes(),
            col_situacao.tobytes(),
            col_dias.tobytes(),
        ]
    )

    dimensoes: dict[str, Any] = {
        "versao": VERSAO,
        "meses": meses,
        "mes_parcial": mes_parcial(dados.ultima_demanda),
        "periodo": {
            "inicio": dados.primeira_demanda.isoformat(),
            "fim": dados.ultima_demanda.isoformat(),
        },
        "bairros": [{"nome": nome, "rpa": next(iter(rpas_bairro[nome]))} for nome in nomes_bairro],
        "rpas": sorted({r for rs in rpas_bairro.values() for r in rs if r is not None}),
        "grupos": [
            {"nome": nome, "original": original}
            for nome, original in zip(nomes_grupo, grupos, strict=True)
        ],
        "situacoes": [
            {"nome": s.descricao, "atendida": s.atendida, "ordem": s.ordem} for s in situacoes
        ],
        "tratamento": {
            "linhas_bronze": dados.linhas_bronze,
            "versoes_antigas_removidas": dados.versoes_antigas_removidas,
            "linhas_silver": dados.linhas_silver,
            "fora_escopo_antigos": dados.fora_escopo_antigos,
            "linhas_gold": dados.linhas_fato,
        },
        "fonte": {**FONTE, "baixado_em": dados.baixado_em.isoformat()},
    }
    return binario, dimensoes


def exportar(gold: Path, saida: Path) -> Exportacao:
    """Lê a gold e grava os dois arquivos. Só grava depois que tudo foi conferido."""
    binario, dimensoes = montar(ler_gold(gold))
    texto = (json.dumps(dimensoes, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    saida.mkdir(parents=True, exist_ok=True)
    (saida / ARQUIVO_BIN).write_bytes(binario)
    (saida / ARQUIVO_JSON).write_bytes(texto)
    linhas = CABECALHO.unpack_from(binario)[3]
    return Exportacao(pasta=saida, linhas=linhas, bytes_bin=len(binario), bytes_json=len(texto))


def _n(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Exporta os dados do painel web a partir da gold.")
    parser.add_argument("--gold", type=Path, default=caminhos_padrao().gold_db)
    parser.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    args = parser.parse_args(argv)
    try:
        resultado = exportar(args.gold, args.saida)
    except (FileNotFoundError, ErroExportacao, duckdb.Error) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    print(f"{ARQUIVO_BIN}: {_n(resultado.linhas)} linhas, {_n(resultado.bytes_bin)} bytes")
    print(f"{ARQUIVO_JSON}: {_n(resultado.bytes_json)} bytes")
    print(f"gravado em {resultado.pasta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
