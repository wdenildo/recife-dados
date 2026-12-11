CREATE OR REPLACE TABLE dim_servico AS
WITH servicos AS (
    SELECT
        grupo_servico_codigo,
        servico_codigo,
        mode(grupo_servico) AS grupo_servico,
        mode(servico)       AS servico
    FROM stg_chamados
    GROUP BY grupo_servico_codigo, servico_codigo
)
SELECT
    row_number() OVER (
        ORDER BY grupo_servico, servico, grupo_servico_codigo, servico_codigo
    )::INTEGER AS servico_key,
    grupo_servico_codigo,
    grupo_servico,
    servico_codigo,
    servico
FROM servicos

UNION ALL

SELECT -1, NULL, 'NAO INFORMADO', NULL, 'NAO INFORMADO';
