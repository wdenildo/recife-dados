-- Um registro por bairro. A RPA é a mais frequente para o bairro
-- (alguns poucos chamados vêm com RPA divergente na fonte).
CREATE OR REPLACE TABLE dim_bairro AS
WITH bairros AS (
    SELECT
        bairro_chave,
        mode(bairro_nome) AS bairro_nome,
        mode(rpa)         AS rpa
    FROM stg_chamados
    WHERE bairro_chave IS NOT NULL
    GROUP BY bairro_chave
)
SELECT
    row_number() OVER (ORDER BY bairro_chave)::INTEGER AS bairro_key,
    bairro_chave,
    bairro_nome,
    rpa,
    CASE WHEN rpa IS NULL THEN 'RPA não informada' ELSE 'RPA ' || rpa END AS rpa_nome
FROM bairros

UNION ALL

SELECT -1, 'NAO INFORMADO', 'Não informado', NULL, 'RPA não informada';
