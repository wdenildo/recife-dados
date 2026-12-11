-- Linhagem: o que foi baixado de cada ano e números da silver.
CREATE OR REPLACE TABLE meta_ingestao AS
SELECT
    ano::INTEGER                AS ano,
    resource_name,
    url,
    last_modified,
    arquivo,
    sha256,
    bytes::BIGINT               AS bytes,
    linhas::BIGINT              AS linhas,
    encoding,
    baixado_em::TIMESTAMP       AS baixado_em,
    convertido_em::TIMESTAMP    AS convertido_em
FROM read_json(${manifestos_glob}, format = 'auto', union_by_name = true)
ORDER BY ano;

CREATE OR REPLACE TABLE meta_silver AS
SELECT * FROM read_parquet(${silver_estatisticas});

CREATE OR REPLACE TABLE meta_gold AS
SELECT
    current_timestamp::TIMESTAMP              AS construido_em,
    ${data_inicio}::DATE                      AS escopo_inicio,
    (SELECT min(d.data) FROM fato_chamado f JOIN dim_data d ON d.data_key = f.data_demanda_key)
                                              AS primeira_demanda,
    (SELECT max(d.data) FROM fato_chamado f JOIN dim_data d ON d.data_key = f.data_demanda_key)
                                              AS ultima_demanda,
    (SELECT count(*) FROM fato_chamado)       AS linhas_fato,
    (SELECT count(*) FROM read_parquet(${silver_parquet}))
                                              AS linhas_silver,
    (SELECT count(*) FROM read_parquet(${silver_parquet})
      WHERE data_demanda < ${data_inicio}::DATE) AS fora_escopo_antigos;
