CREATE OR REPLACE TABLE dim_data AS
WITH dias AS (
    SELECT unnest(generate_series(${data_inicio}::DATE, current_date, INTERVAL 1 DAY))::DATE AS data
)
SELECT
    CAST(strftime(data, '%Y%m%d') AS INTEGER)                    AS data_key,
    data,
    year(data)                                                   AS ano,
    quarter(data)                                                AS trimestre,
    month(data)                                                  AS mes,
    ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho',
     'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'][month(data)] AS nome_mes,
    ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul',
     'ago', 'set', 'out', 'nov', 'dez'][month(data)]             AS mes_abrev,
    strftime(data, '%Y-%m')                                      AS ano_mes,
    day(data)                                                    AS dia,
    isodow(data)                                                 AS dia_semana_num,
    ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira',
     'sexta-feira', 'sábado', 'domingo'][isodow(data)]           AS dia_semana,
    isodow(data) >= 6                                            AS fim_de_semana
FROM dias

UNION ALL

-- membro desconhecido
SELECT -1, NULL, NULL, NULL, NULL, 'não informado', 'n/i', NULL, NULL, NULL,
       'não informado', NULL;
