-- Funções de limpeza reaproveitadas pelos modelos da silver.

-- trim e espaços internos colapsados; texto vazio vira nulo
CREATE OR REPLACE MACRO limpa_texto(s) AS
    nullif(trim(regexp_replace(s, '\s+', ' ', 'g')), '');

-- chave de comparação: maiúsculas e sem acento
CREATE OR REPLACE MACRO chave_texto(s) AS
    upper(strip_accents(limpa_texto(s)));

CREATE OR REPLACE MACRO para_inteiro(s) AS
    try_cast(limpa_texto(s) AS INTEGER);

-- a fonte usa AAAA-MM-DD; aceito DD/MM/AAAA por garantia
CREATE OR REPLACE MACRO para_data(s) AS
    coalesce(
        try_cast(limpa_texto(s) AS DATE),
        try_strptime(limpa_texto(s), '%d/%m/%Y')::DATE
    );

CREATE OR REPLACE MACRO para_decimal(s) AS
    try_cast(replace(limpa_texto(s), ',', '.') AS DOUBLE);
