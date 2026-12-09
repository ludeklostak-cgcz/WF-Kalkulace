-- Příjem poptávek z formulářů (Tally přes Make), vzdálenost z mapy
ALTER TABLE poptavka ADD COLUMN externi_id text UNIQUE,            -- Tally responseId (ochrana proti zdvojení)
                     ADD COLUMN prijem jsonb,                       -- odpověď formuláře, jak přišla
                     ADD COLUMN vzdalenost_km numeric(7,1),         -- jedna cesta z nejbližší provozovny
                     ADD COLUMN provozovna text;
ALTER TABLE poptavka_parametr DROP CONSTRAINT poptavka_parametr_zdroj_check;
ALTER TABLE poptavka_parametr ADD CONSTRAINT poptavka_parametr_zdroj_check
    CHECK (zdroj IN ('formular', 'email', 'pd', 'technik', 'ai', 'model', 'matice', 'mapy'));
ALTER TABLE priloha DROP CONSTRAINT priloha_zdroj_check;
ALTER TABLE priloha ADD CONSTRAINT priloha_zdroj_check
    CHECK (zdroj IN ('nahrano', 'email', 'prilohy_ai', 'nabidka', 'formular'));
