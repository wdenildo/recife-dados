-- Tipagem, padronização de texto, faixa geográfica e hashes.
-- Uma linha por linha da bronze.

CREATE OR REPLACE TABLE silver_tipado AS
WITH bruto AS (
    SELECT *
    FROM read_parquet(${bronze_glob}, union_by_name = true)
),

tipado AS (
    SELECT
        para_inteiro(GRUPOSERVICO_CODIGO)  AS grupo_servico_codigo,
        chave_texto(GRUPOSERVICO_DESCRICAO) AS grupo_servico,
        para_inteiro(SERVICO_CODIGO)        AS servico_codigo,
        chave_texto(SERVICO_DESCRICAO)      AS servico,
        limpa_texto(LOGRADOURO)             AS logradouro,
        upper(limpa_texto(NUMERO))          AS numero,
        limpa_texto(BAIRRO)                 AS bairro_nome,
        chave_texto(BAIRRO)                 AS bairro_chave,
        CASE WHEN para_inteiro(RPA) BETWEEN 1 AND 6 THEN para_inteiro(RPA) END AS rpa,
        para_data(DATA_DEMANDA)             AS data_demanda,
        chave_texto(SITUACAO)               AS situacao,
        para_data(DATA_ULT_SITUACAO)        AS data_ult_situacao,
        para_decimal(LATITUDE)              AS lat_bruta,
        para_decimal(LONGITUDE)             AS lon_bruta,
        _arquivo,
        _ano_recurso,
        _linha,
        _ingestao_em
    FROM bruto
),

geo AS (
    SELECT
        *,
        coalesce(
            lat_bruta BETWEEN ${lat_min} AND ${lat_max}
            AND lon_bruta BETWEEN ${lon_min} AND ${lon_max},
            FALSE
        ) AS coordenada_ok,
        date_diff('day', data_demanda, data_ult_situacao) AS dias_brutos
    FROM tipado
)

SELECT
    grupo_servico_codigo,
    grupo_servico,
    servico_codigo,
    servico,
    logradouro,
    numero,
    bairro_nome,
    bairro_chave,
    rpa,
    data_demanda,
    situacao,
    data_ult_situacao,
    CASE WHEN coordenada_ok THEN lat_bruta END AS latitude,
    CASE WHEN coordenada_ok THEN lon_bruta END AS longitude,
    (lat_bruta IS NOT NULL OR lon_bruta IS NOT NULL) AND NOT coordenada_ok
        AS coordenada_descartada,
    CASE WHEN dias_brutos >= 0 THEN dias_brutos END AS dias_ate_ult_situacao,
    coalesce(dias_brutos < 0, FALSE) AS datas_inconsistentes,
    -- hash da linha normalizada inteira: deduplicação exata
    sha256(concat_ws('|',
        coalesce(grupo_servico_codigo::VARCHAR, ''), coalesce(grupo_servico, ''),
        coalesce(servico_codigo::VARCHAR, ''), coalesce(servico, ''),
        coalesce(upper(strip_accents(logradouro)), ''), coalesce(numero, ''),
        coalesce(bairro_chave, ''), coalesce(rpa::VARCHAR, ''),
        coalesce(data_demanda::VARCHAR, ''), coalesce(situacao, ''),
        coalesce(data_ult_situacao::VARCHAR, ''),
        coalesce(lat_bruta::VARCHAR, ''), coalesce(lon_bruta::VARCHAR, '')
    )) AS hash_linha,
    -- mesmo hash sem a situação: identifica o chamado entre arquivos de anos diferentes
    sha256(concat_ws('|',
        coalesce(grupo_servico_codigo::VARCHAR, ''), coalesce(grupo_servico, ''),
        coalesce(servico_codigo::VARCHAR, ''), coalesce(servico, ''),
        coalesce(upper(strip_accents(logradouro)), ''), coalesce(numero, ''),
        coalesce(bairro_chave, ''), coalesce(rpa::VARCHAR, ''),
        coalesce(data_demanda::VARCHAR, ''),
        coalesce(lat_bruta::VARCHAR, ''), coalesce(lon_bruta::VARCHAR, '')
    )) AS chave_chamado,
    _arquivo,
    _ano_recurso,
    _linha,
    _ingestao_em
FROM geo;
