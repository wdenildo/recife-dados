-- Deduplicação em duas etapas.
-- 1. Linhas idênticas depois da normalização: fica uma.
-- 2. O mesmo chamado aparece no arquivo de um ano e de novo no arquivo do ano
--    seguinte com a situação atualizada. Quando a chave_chamado aparece em mais
--    de um arquivo, fico só com as linhas do arquivo mais recente.
--    Dentro de um mesmo arquivo nada é removido nessa etapa: sem ID na fonte,
--    dois pedidos iguais no mesmo dia podem ser cidadãos diferentes.

CREATE OR REPLACE TABLE silver_sem_duplicata AS
SELECT *
FROM silver_tipado
QUALIFY row_number() OVER (
    PARTITION BY hash_linha
    ORDER BY _ano_recurso DESC, _linha
) = 1;

CREATE OR REPLACE TABLE silver_chamados AS
SELECT
    * EXCLUDE (ano_mais_recente),
    year(data_demanda) AS ano_demanda
FROM (
    SELECT
        *,
        max(_ano_recurso) OVER (PARTITION BY chave_chamado) AS ano_mais_recente
    FROM silver_sem_duplicata
)
WHERE _ano_recurso = ano_mais_recente
ORDER BY data_demanda, hash_linha;

CREATE OR REPLACE TABLE silver_estatisticas AS
SELECT
    (SELECT count(*) FROM silver_tipado)                                  AS linhas_bronze,
    (SELECT count(*) FROM silver_tipado) - (SELECT count(*) FROM silver_sem_duplicata)
                                                                          AS removidas_hash,
    (SELECT count(*) FROM silver_sem_duplicata) - (SELECT count(*) FROM silver_chamados)
                                                                          AS removidas_versao_antiga,
    (SELECT count(*) FROM silver_chamados)                                AS linhas_silver,
    (SELECT count(*) FROM silver_chamados WHERE coordenada_descartada)    AS coordenadas_descartadas,
    (SELECT count(*) FROM silver_chamados WHERE datas_inconsistentes)     AS datas_inconsistentes,
    (SELECT count(*) FROM silver_chamados WHERE data_demanda IS NULL)     AS data_demanda_nula,
    current_timestamp::TIMESTAMP                                          AS processado_em;

COPY silver_chamados TO ${silver_parquet} (FORMAT parquet, COMPRESSION zstd);
COPY silver_estatisticas TO ${silver_estatisticas} (FORMAT parquet);
