-- Grão: um chamado (uma linha da silver dentro do escopo).
CREATE OR REPLACE TABLE fato_chamado AS
SELECT
    row_number() OVER (ORDER BY s.data_demanda, s.hash_linha)::INTEGER AS chamado_key,
    s.hash_linha                                  AS chamado_hash,
    coalesce(ds.servico_key, -1)                  AS servico_key,
    coalesce(db.bairro_key, -1)                   AS bairro_key,
    coalesce(dsit.situacao_key, -1)               AS situacao_key,
    coalesce(dd.data_key, -1)                     AS data_demanda_key,
    coalesce(du.data_key, -1)                     AS data_ult_situacao_key,
    s.logradouro,
    s.numero,
    s.latitude,
    s.longitude,
    s.dias_ate_ult_situacao,
    s._arquivo                                    AS arquivo_origem,
    s._ano_recurso                                AS ano_recurso
FROM stg_chamados s
LEFT JOIN dim_servico ds
    ON ds.servico_key > 0
   AND ds.grupo_servico_codigo IS NOT DISTINCT FROM s.grupo_servico_codigo
   AND ds.servico_codigo IS NOT DISTINCT FROM s.servico_codigo
LEFT JOIN dim_bairro db
    ON db.bairro_key > 0 AND db.bairro_chave = s.bairro_chave
LEFT JOIN dim_situacao dsit
    ON dsit.situacao_key > 0 AND dsit.situacao = s.situacao
LEFT JOIN dim_data dd
    ON dd.data_key > 0 AND dd.data = s.data_demanda
LEFT JOIN dim_data du
    ON du.data_key > 0 AND du.data = s.data_ult_situacao;
