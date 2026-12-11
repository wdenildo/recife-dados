-- Recorte da silver usado na gold: chamados abertos entre o início do escopo e hoje.
-- Os arquivos anuais trazem chamados antigos que mudaram de situação no ano;
-- eles ficam na silver mas não entram no modelo.

CREATE OR REPLACE TEMP VIEW stg_chamados AS
SELECT *
FROM read_parquet(${silver_parquet})
WHERE data_demanda BETWEEN ${data_inicio}::DATE AND current_date;
