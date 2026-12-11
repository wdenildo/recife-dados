"""Calcula os números citados no README a partir da gold.

Uso: uv run python scripts/achados.py
"""

from __future__ import annotations

import sys

import duckdb

from recife156.config import caminhos_padrao


def n(valor: float) -> str:
    return f"{valor:,.0f}".replace(",", ".")


def pct(valor: float) -> str:
    return f"{valor:.1%}".replace(".", ",")


def main() -> int:
    gold = caminhos_padrao().gold_db
    if not gold.exists():
        print(f"gold não encontrada em {gold}. Rode `make all` antes.", file=sys.stderr)
        return 1
    con = duckdb.connect(str(gold), read_only=True)
    um = lambda sql: con.execute(sql).fetchone()  # noqa: E731

    inicio, fim, total = um("SELECT primeira_demanda, ultima_demanda, linhas_fato FROM meta_gold")
    print(f"Período coberto: {inicio:%d/%m/%Y} a {fim:%d/%m/%Y} ({n(total)} chamados na fato)")
    print()

    # 1. iluminação pública domina o volume e é quase sempre atendida
    ilum, ilum_atend = um(
        "SELECT count(*), avg(atendida::INT) FROM vw_chamados "
        "WHERE grupo_servico = 'ILUMINACAO PUBLICA'"
    )
    lamp, lamp_med = um(
        "SELECT count(*), median(dias_ate_ult_situacao) FILTER (WHERE atendida) "
        "FROM vw_chamados WHERE servico = 'MANUTENCAO EM LAMPADA APAGADA'"
    )
    print("Achado 1: iluminação pública")
    print(f"  chamados de iluminação pública: {n(ilum)} ({pct(ilum / total)} do total)")
    print(f"  atendidos em iluminação pública: {pct(ilum_atend)}")
    print(f"  só 'manutenção em lâmpada apagada': {n(lamp)} ({pct(lamp / total)} do total)")
    print(f"  mediana até a última situação (lâmpada apagada, atendidas): {lamp_med:.0f} dias")
    print()

    # 2. drenagem e pavimentação: a maior parte segue em aberto
    print("Achado 2: drenagem e pavimentação ficam em aberto")
    for grupo, rotulo in (("DRENAGEM", "drenagem"), ("PAVIMENTACAO", "pavimentação")):
        qtd, aberto = um(
            f"SELECT count(*), count(*) FILTER (WHERE NOT atendida) FROM vw_chamados "
            f"WHERE grupo_servico = '{grupo}'"
        )
        print(f"  {rotulo}: {n(qtd)} chamados, {n(aberto)} em aberto ({pct(aberto / qtd)})")
    aberto, cadastrada = um(
        "SELECT count(*) FILTER (WHERE NOT atendida), count(*) FILTER (WHERE situacao = "
        "'CADASTRADA') FROM vw_chamados WHERE grupo_servico IN ('DRENAGEM', 'PAVIMENTACAO')"
    )
    print(
        f"  dos {n(aberto)} em aberto nos dois grupos, {n(cadastrada)} ({pct(cadastrada / aberto)})"
        " ainda estão como 'cadastrada'"
    )
    tapa, tapa_atend, tapa_med = um(
        "SELECT count(*), count(*) FILTER (WHERE atendida), "
        "median(dias_ate_ult_situacao) FILTER (WHERE atendida) "
        "FROM vw_chamados WHERE servico = 'OPERACAO TAPA-BURACO'"
    )
    print(
        f"  operação tapa-buraco: {n(tapa)} chamados, {n(tapa_atend)} atendidos "
        f"({pct(tapa_atend / tapa)}), mediana de {tapa_med:.0f} dias nos atendidos"
    )
    print()

    # 3. o 156 é um serviço de dia útil
    dia_top, qtd_top = um(
        "SELECT dia_semana, count(*) FROM vw_chamados GROUP BY 1 ORDER BY 2 DESC LIMIT 1"
    )
    util, fds = um(
        "SELECT count(*) FILTER (WHERE NOT d.fim_de_semana) / "
        "count(DISTINCT d.data) FILTER (WHERE NOT d.fim_de_semana), "
        "count(*) FILTER (WHERE d.fim_de_semana) / "
        "count(DISTINCT d.data) FILTER (WHERE d.fim_de_semana) "
        "FROM fato_chamado f JOIN dim_data d ON d.data_key = f.data_demanda_key"
    )
    print("Achado 3: dia da semana")
    print(f"  dia com mais demandas: {dia_top} ({n(qtd_top)} chamados)")
    print(f"  média por dia útil: {util:.0f} chamados")
    print(f"  média por dia de fim de semana: {fds:.0f} chamados")
    print(f"  razão dia útil / fim de semana: {util / fds:.1f}".replace(".", ","))
    print()

    # contexto do pipeline citado nas decisões técnicas
    print("Contexto do pipeline")
    for ano, linhas in con.execute("SELECT ano, linhas FROM meta_ingestao ORDER BY ano").fetchall():
        print(f"  bronze {ano}: {n(linhas)} linhas")
    bronze_total, versoes, silver_total = um(
        "SELECT linhas_bronze, removidas_versao_antiga, linhas_silver FROM meta_silver"
    )
    print(f"  bronze total: {n(bronze_total)} linhas")
    print(f"  versões antigas removidas na silver: {n(versoes)}")
    print(f"  silver após deduplicação: {n(silver_total)} linhas")
    (antigos,) = um("SELECT fora_escopo_antigos FROM meta_gold")
    print(f"  chamados anteriores a 2024 fora da gold: {n(antigos)}")
    (com_coord,) = um("SELECT avg((latitude IS NOT NULL)::INT) FROM fato_chamado")
    print(f"  chamados da fato com coordenada válida: {pct(com_coord)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
