-- De-para de terminal: ID numérico (usado no realizado) -> código (T01...).
CREATE OR REPLACE TABLE staging.terminais AS
SELECT terminal_id::INTEGER AS terminal_id, codigo_terminal::VARCHAR AS terminal
FROM read_csv('{data_dir}/controle/terminais.csv', header = true, all_varchar = true);
