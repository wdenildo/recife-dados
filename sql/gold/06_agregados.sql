-- Agregados prontos para consulta. Somas podem ser recombinadas por qualquer
-- filtro; as medianas de tempo são por ano e serviço.

CREATE OR REPLACE TABLE agg_chamados_bairro_mes AS
SELECT
    d.ano,
    d.mes,
    d.ano_mes,
    b.bairro_key,
    b.bairro_nome,
    b.rpa,
    s.grupo_servico,
    count(*)                                  AS qtd_chamados,
    count(*) FILTER (WHERE st.atendida)       AS qtd_atendidos
FROM fato_chamado f
JOIN dim_data d     ON d.data_key = f.data_demanda_key
JOIN dim_bairro b   ON b.bairro_key = f.bairro_key
JOIN dim_servico s  ON s.servico_key = f.servico_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key
GROUP BY ALL;

CREATE OR REPLACE TABLE agg_tempo_servico AS
SELECT
    d.ano,
    s.grupo_servico,
    s.servico,
    count(*)                                              AS qtd_atendidos,
    median(f.dias_ate_ult_situacao)                       AS mediana_dias,
    quantile_cont(f.dias_ate_ult_situacao, 0.9)           AS p90_dias,
    round(avg(f.dias_ate_ult_situacao), 1)                AS media_dias
FROM fato_chamado f
JOIN dim_data d      ON d.data_key = f.data_demanda_key
JOIN dim_servico s   ON s.servico_key = f.servico_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key
WHERE st.atendida AND f.dias_ate_ult_situacao IS NOT NULL
GROUP BY ALL;

CREATE OR REPLACE TABLE agg_situacao_rpa AS
SELECT
    d.ano,
    b.rpa,
    b.rpa_nome,
    s.grupo_servico,
    count(*)                                   AS qtd_chamados,
    count(*) FILTER (WHERE st.atendida)        AS qtd_atendidos,
    count(*) FILTER (WHERE NOT st.atendida)    AS qtd_em_aberto
FROM fato_chamado f
JOIN dim_data d      ON d.data_key = f.data_demanda_key
JOIN dim_bairro b    ON b.bairro_key = f.bairro_key
JOIN dim_servico s   ON s.servico_key = f.servico_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key
GROUP BY ALL;

-- visão achatada para exploração ad hoc
CREATE OR REPLACE VIEW vw_chamados AS
SELECT
    f.chamado_key,
    d.data          AS data_demanda,
    d.ano,
    d.ano_mes,
    d.dia_semana,
    d.dia_semana_num,
    du.data         AS data_ult_situacao,
    s.grupo_servico,
    s.servico,
    b.bairro_nome,
    b.rpa,
    st.situacao,
    st.descricao    AS situacao_descricao,
    st.atendida,
    f.dias_ate_ult_situacao,
    f.logradouro,
    f.numero,
    f.latitude,
    f.longitude
FROM fato_chamado f
JOIN dim_data d      ON d.data_key = f.data_demanda_key
JOIN dim_data du     ON du.data_key = f.data_ult_situacao_key
JOIN dim_servico s   ON s.servico_key = f.servico_key
JOIN dim_bairro b    ON b.bairro_key = f.bairro_key
JOIN dim_situacao st ON st.situacao_key = f.situacao_key;
