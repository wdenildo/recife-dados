-- Situações conhecidas da fonte. Só ATENDIDA conta como atendida;
-- as demais são etapas de um chamado ainda em aberto.
CREATE OR REPLACE TABLE dim_situacao AS
WITH conhecidas(situacao, descricao, ordem) AS (
    VALUES
        ('CADASTRADA',    'Cadastrada',       1),
        ('PREPARACAO',    'Em preparação',    2),
        ('EXECUCAO',      'Em execução',      3),
        ('PENDENCIA',     'Com pendência',    4),
        ('FISCALIZACAO',  'Em fiscalização',  5),
        ('MONITORAMENTO', 'Em monitoramento', 6),
        ('ATENDIDA',      'Atendida',         7)
),
presentes AS (
    SELECT DISTINCT situacao FROM stg_chamados WHERE situacao IS NOT NULL
),
todas AS (
    SELECT
        coalesce(c.situacao, p.situacao) AS situacao,
        coalesce(c.descricao, p.situacao) AS descricao,
        coalesce(c.ordem, 90) AS ordem
    FROM conhecidas c
    FULL OUTER JOIN presentes p USING (situacao)
)
SELECT
    row_number() OVER (ORDER BY ordem, situacao)::INTEGER AS situacao_key,
    situacao,
    descricao,
    situacao = 'ATENDIDA' AS atendida,
    CASE WHEN situacao = 'ATENDIDA' THEN 'Atendida' ELSE 'Em aberto' END AS status,
    ordem
FROM todas

UNION ALL

SELECT -1, 'NAO INFORMADO', 'Não informado', FALSE, 'Em aberto', 99;
