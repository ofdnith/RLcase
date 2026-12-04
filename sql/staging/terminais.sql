-- De-para de terminal: ID numérico (usado no realizado) -> código (T01...). Vale a carga mais recente.
CREATE OR REPLACE TABLE staging.terminais AS
SELECT terminal_id::INTEGER AS terminal_id, codigo_terminal AS terminal
FROM raw.terminais
QUALIFY row_number() OVER (PARTITION BY terminal_id::INTEGER ORDER BY _carga DESC) = 1;
