"""Painel do 156 da Emlurb. Lê apenas a camada gold (data/gold/recife156.duckdb)."""

from __future__ import annotations

import duckdb
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from recife156.config import caminhos_padrao

GOLD = caminhos_padrao().gold_db

AZUL = "#257de0"
AZUL_ESCURO = "#1757ac"
AZUL_CLARO = "#b6d5f8"
LARANJA = "#f47230"
CINZA = "#bdbdbd"
TEXTO = "#191919"
TEXTO_2 = "#666666"
GRADE = "#ececec"
# ordem fixa das categorias (nunca reciclar cores)
CATEGORICAS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#6a4ce2"]

st.set_page_config(page_title="156 Emlurb Recife", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 2rem; max-width: 1280px;}
      [data-testid="stMetricValue"] {font-size: 1.9rem;}
      .rodape {color: #666; font-size: 0.85rem; border-top: 1px solid #e5e5e5;
               padding-top: 0.8rem; margin-top: 2rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def conexao() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(GOLD), read_only=True)


@st.cache_data(show_spinner=False)
def consulta(sql: str, params: tuple = ()) -> pd.DataFrame:
    return conexao().execute(sql, list(params)).df()


def filtro_sql(anos: list[int], grupos: list[str]) -> tuple[str, tuple]:
    partes, params = ["TRUE"], []
    if anos:
        partes.append(f"d.ano IN ({', '.join('?' * len(anos))})")
        params += anos
    if grupos:
        partes.append(f"s.grupo_servico IN ({', '.join('?' * len(grupos))})")
        params += grupos
    return " AND ".join(partes), tuple(params)


def estilo(fig: go.Figure, altura: int = 380, legenda: bool = False) -> go.Figure:
    fig.update_layout(
        height=altura,
        margin={"l": 10, "r": 10, "t": 40 if legenda else 10, "b": 10},
        plot_bgcolor="white",
        paper_bgcolor="white",
        font={"color": TEXTO, "size": 13},
        showlegend=legenda,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "x": 0,
            "title": None,
            "traceorder": "normal",
        },
        hoverlabel={"bgcolor": "white", "font_color": TEXTO},
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False, linecolor=GRADE, tickfont={"color": TEXTO_2})
    fig.update_yaxes(gridcolor=GRADE, zeroline=False, tickfont={"color": TEXTO_2})
    return fig


def fmt(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


if not GOLD.exists():
    st.error("A camada gold ainda não existe. Rode `make all` antes de abrir o painel.")
    st.stop()

st.title("Chamados do 156 da Emlurb no Recife")
st.caption(
    "Pedidos de limpeza urbana, iluminação, drenagem, pavimentação e outros serviços "
    "registrados na central 156. O que a população pede, onde, e quantos dias passam "
    "até a última mudança de situação registrada."
)

anos_disp = consulta("SELECT DISTINCT ano FROM dim_data WHERE ano IS NOT NULL ORDER BY 1")[
    "ano"
].tolist()
grupos_disp = consulta(
    "SELECT s.grupo_servico, count(*) n FROM fato_chamado f "
    "JOIN dim_servico s USING (servico_key) GROUP BY 1 ORDER BY n DESC"
)["grupo_servico"].tolist()

c1, c2 = st.columns([1, 3])
anos = c1.multiselect("Ano da demanda", anos_disp, default=anos_disp)
grupos = c2.multiselect("Grupo de serviço", grupos_disp, default=[], placeholder="Todos os grupos")
where, params = filtro_sql(anos, grupos)

BASE = """
FROM fato_chamado f
JOIN dim_data d ON d.data_key = f.data_demanda_key
JOIN dim_servico s ON s.servico_key = f.servico_key
JOIN dim_bairro b ON b.bairro_key = f.bairro_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key
"""

kpi = consulta(
    f"""
    SELECT count(*) AS total,
           avg(st.atendida::INT) AS pct_atendidos,
           median(f.dias_ate_ult_situacao) FILTER (WHERE st.atendida) AS mediana,
           min(d.data) AS inicio, max(d.data) AS fim
    {BASE} WHERE {where}
    """,
    params,
).iloc[0]

if not kpi["total"]:
    st.warning("Nenhum chamado para os filtros escolhidos.")
    st.stop()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Chamados", fmt(kpi["total"]))
k2.metric("Atendidos", f"{kpi['pct_atendidos']:.1%}".replace(".", ","))
k3.metric("Mediana até a última situação", f"{kpi['mediana']:.0f} dias")
k4.metric("Período", f"{kpi['inicio']:%d/%m/%y} a {kpi['fim']:%d/%m/%y}")

aba_geral, aba_bairros, aba_dias = st.tabs(
    ["Visão geral", "Bairros e RPAs", "Dias até a última situação"]
)

# ---------------------------------------------------------------- visão geral
with aba_geral:
    mensal = consulta(
        f"""
        SELECT date_trunc('month', d.data)::DATE AS mes, count(*) AS chamados
        {BASE} WHERE {where} GROUP BY 1 ORDER BY 1
        """,
        params,
    )
    ultima = consulta("SELECT max(ultima_demanda) AS u FROM meta_gold").iloc[0]["u"]
    mensal["parcial"] = mensal["mes"].apply(
        lambda m: m.year == ultima.year and m.month == ultima.month
    )
    mensal["tendencia"] = mensal["chamados"].where(~mensal["parcial"]).rolling(3).mean()

    st.subheader("Volume mensal de chamados")
    st.caption(
        "Barras: chamados abertos no mês. Linha: média móvel de 3 meses. "
        f"O último mês ({ultima:%m/%Y}) está incompleto na fonte e aparece mais claro."
    )
    fig = go.Figure()
    fig.add_bar(
        x=mensal["mes"],
        y=mensal["chamados"],
        name="Chamados no mês",
        marker_color=[AZUL_CLARO if p else AZUL for p in mensal["parcial"]],
        hovertemplate="%{x|%m/%Y}<br>%{y:,.0f} chamados<extra></extra>",
    )
    fig.add_scatter(
        x=mensal["mes"],
        y=mensal["tendencia"],
        name="Média móvel 3 meses",
        mode="lines",
        line={"color": LARANJA, "width": 2.5},
        hovertemplate="%{x|%m/%Y}<br>média: %{y:,.0f}<extra></extra>",
    )
    fig.update_xaxes(dtick="M2", tickformat="%m/%y")
    st.plotly_chart(estilo(fig, legenda=True), width="stretch")

    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Dia da semana com mais demandas")
        semana = consulta(
            f"""
            SELECT d.dia_semana_num, d.dia_semana, count(*) AS chamados
            {BASE} WHERE {where} GROUP BY 1, 2 ORDER BY 1
            """,
            params,
        )
        maior = semana["chamados"].max()
        fig = go.Figure(
            go.Bar(
                x=semana["dia_semana"],
                y=semana["chamados"],
                marker_color=[
                    AZUL_ESCURO if v == maior else AZUL_CLARO for v in semana["chamados"]
                ],
                text=[fmt(v) if v == maior else "" for v in semana["chamados"]],
                textposition="outside",
                hovertemplate="%{x}<br>%{y:,.0f} chamados<extra></extra>",
            )
        )
        st.plotly_chart(estilo(fig, 340), width="stretch")
    with col_b:
        st.subheader("Grupos de serviço mais pedidos")
        por_grupo = consulta(
            f"""
            SELECT s.grupo_servico, count(*) AS chamados
            {BASE} WHERE {where} GROUP BY 1 ORDER BY 2 DESC LIMIT 8
            """,
            params,
        ).iloc[::-1]
        fig = go.Figure(
            go.Bar(
                x=por_grupo["chamados"],
                y=por_grupo["grupo_servico"],
                orientation="h",
                marker_color=AZUL,
                hovertemplate="%{y}<br>%{x:,.0f} chamados<extra></extra>",
            )
        )
        fig.update_xaxes(showgrid=True, gridcolor=GRADE)
        fig.update_yaxes(showgrid=False)
        st.plotly_chart(estilo(fig, 340), width="stretch")

# ------------------------------------------------------------ bairros e RPAs
with aba_bairros:
    st.subheader("Bairros com mais chamados, por grupo de serviço")
    bairros = consulta(
        f"""
        WITH base AS (
            SELECT b.bairro_nome, s.grupo_servico, count(*) AS chamados
            {BASE} WHERE {where} AND b.bairro_key > 0 GROUP BY 1, 2
        ),
        top_bairros AS (
            SELECT bairro_nome, sum(chamados) AS total FROM base
            GROUP BY 1 ORDER BY 2 DESC LIMIT 15
        ),
        top_grupos AS (
            SELECT grupo_servico FROM base GROUP BY 1 ORDER BY sum(chamados) DESC LIMIT 5
        )
        SELECT b.bairro_nome, t.total,
               CASE WHEN g.grupo_servico IS NULL THEN 'OUTROS' ELSE b.grupo_servico END AS grupo,
               sum(b.chamados) AS chamados
        FROM base b
        JOIN top_bairros t USING (bairro_nome)
        LEFT JOIN top_grupos g USING (grupo_servico)
        GROUP BY ALL
        """,
        params,
    )
    ordem_bairros = (
        bairros.drop_duplicates("bairro_nome").sort_values("total")["bairro_nome"].tolist()
    )
    ordem_grupos = (
        bairros[bairros["grupo"] != "OUTROS"]
        .groupby("grupo")["chamados"]
        .sum()
        .sort_values(ascending=False)
        .index.tolist()
    )
    if (bairros["grupo"] == "OUTROS").any():
        ordem_grupos.append("OUTROS")
    fig = go.Figure()
    for i, grupo in enumerate(ordem_grupos):
        parte = bairros[bairros["grupo"] == grupo].set_index("bairro_nome").reindex(ordem_bairros)
        fig.add_bar(
            y=ordem_bairros,
            x=parte["chamados"].fillna(0),
            name=grupo.capitalize(),
            orientation="h",
            marker={
                "color": CINZA if grupo == "OUTROS" else CATEGORICAS[i],
                "line": {"color": "white", "width": 1},
            },
            hovertemplate="%{y}<br>" + grupo.capitalize() + ": %{x:,.0f}<extra></extra>",
        )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(showgrid=True, gridcolor=GRADE)
    fig.update_yaxes(showgrid=False)
    st.plotly_chart(estilo(fig, 520, legenda=True), width="stretch")

    st.subheader("Atendidos e em aberto por RPA")
    st.caption(
        "RPA é a Região Político-Administrativa da prefeitura (1 a 6). "
        "Em aberto soma cadastrada, em preparação, em execução, com pendência e afins."
    )
    rpa = consulta(
        f"""
        SELECT b.rpa_nome, count(*) AS total,
               count(*) FILTER (WHERE st.atendida) AS atendidos,
               count(*) FILTER (WHERE NOT st.atendida) AS em_aberto
        {BASE} WHERE {where} AND b.rpa IS NOT NULL GROUP BY 1 ORDER BY 1 DESC
        """,
        params,
    )
    rpa["pct_atendidos"] = rpa["atendidos"] / rpa["total"]
    rpa["pct_aberto"] = rpa["em_aberto"] / rpa["total"]
    fig = go.Figure()
    fig.add_bar(
        y=rpa["rpa_nome"],
        x=rpa["pct_atendidos"],
        name="Atendidos",
        orientation="h",
        marker={"color": AZUL, "line": {"color": "white", "width": 2}},
        text=[f"{v:.0%}" for v in rpa["pct_atendidos"]],
        textposition="inside",
        insidetextfont={"color": "white"},
        customdata=rpa[["atendidos", "total"]],
        hovertemplate="%{y}<br>atendidos: %{customdata[0]:,.0f} de %{customdata[1]:,.0f}"
        " (%{x:.1%})<extra></extra>",
    )
    fig.add_bar(
        y=rpa["rpa_nome"],
        x=rpa["pct_aberto"],
        name="Em aberto",
        orientation="h",
        marker={"color": LARANJA, "line": {"color": "white", "width": 2}},
        text=[f"{v:.0%}" for v in rpa["pct_aberto"]],
        textposition="inside",
        insidetextfont={"color": TEXTO},
        customdata=rpa[["em_aberto", "total"]],
        hovertemplate="%{y}<br>em aberto: %{customdata[0]:,.0f} de %{customdata[1]:,.0f}"
        " (%{x:.1%})<extra></extra>",
    )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(tickformat=".0%", range=[0, 1], showgrid=True, gridcolor=GRADE)
    fig.update_yaxes(showgrid=False)
    st.plotly_chart(estilo(fig, 330, legenda=True), width="stretch")

# ------------------------------------------------- dias até a última situação
with aba_dias:
    st.subheader("Mediana de dias até a última situação, por serviço")
    st.caption(
        "Só chamados atendidos. A coluna DATA_ULT_SITUACAO é a data da última mudança "
        "de situação, não a data de conclusão do serviço. "
        "Serviços com pelo menos 100 chamados atendidos no filtro."
    )
    dias = consulta(
        f"""
        SELECT s.servico, s.grupo_servico,
               count(*) AS atendidos,
               median(f.dias_ate_ult_situacao) AS mediana,
               quantile_cont(f.dias_ate_ult_situacao, 0.9) AS p90
        {BASE} WHERE {where} AND st.atendida AND f.dias_ate_ult_situacao IS NOT NULL
        GROUP BY 1, 2 HAVING count(*) >= 100
        ORDER BY mediana DESC, atendidos DESC LIMIT 20
        """,
        params,
    )
    if dias.empty:
        st.info("Poucos chamados atendidos para calcular medianas com esse filtro.")
    else:
        dias = dias.iloc[::-1]
        fig = go.Figure(
            go.Bar(
                x=dias["mediana"],
                y=dias["servico"].str.capitalize(),
                orientation="h",
                marker_color=AZUL,
                text=[f"{v:.0f} d" for v in dias["mediana"]],
                textposition="outside",
                customdata=dias[["grupo_servico", "atendidos", "p90"]],
                hovertemplate="%{y}<br>%{customdata[0]}<br>mediana: %{x:.0f} dias"
                " até a última situação"
                "<br>90% chegaram à última situação em até %{customdata[2]:.0f} dias"
                "<br>%{customdata[1]:,.0f} atendidos<extra></extra>",
            )
        )
        fig.update_xaxes(
            showgrid=True, gridcolor=GRADE, title="dias até a última situação (mediana)"
        )
        fig.update_yaxes(showgrid=False)
        st.plotly_chart(estilo(fig, 620), width="stretch")

        with st.expander("Ver tabela"):
            st.dataframe(
                dias.iloc[::-1].rename(
                    columns={
                        "servico": "Serviço",
                        "grupo_servico": "Grupo",
                        "atendidos": "Atendidos",
                        "mediana": "Mediana (dias)",
                        "p90": "P90 (dias)",
                    }
                ),
                hide_index=True,
                width="stretch",
            )

# ------------------------------------------------------------------- rodapé
meta = consulta(
    "SELECT max(baixado_em) AS ingestao, string_agg(ano::VARCHAR, ', ') AS anos FROM meta_ingestao"
).iloc[0]
st.markdown(
    f"""<div class="rodape">
    Fonte: Portal de Dados Abertos do Recife, conjunto
    <a href="https://dados.recife.pe.gov.br/dataset/central-de-atendimento-de-servicos-da-emlurb-156">
    Central de Atendimento de Serviços da Emlurb 156</a> (licença ODbL).
    Arquivos de {meta["anos"]}. Última ingestão: {meta["ingestao"]:%d/%m/%Y %H:%M} (UTC).
    </div>""",
    unsafe_allow_html=True,
)
