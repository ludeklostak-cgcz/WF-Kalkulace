-- Střediska (Luděk 10. 12. 2026): provoz = středisko; pod ním sklady, zdroje výroby, fronta, nákup a zakázky.
-- Střediska jde kdykoli přidávat. Společné pro všechna střediska zůstávají skladové karty, dodavatelé, obchod
-- (zákazníci, poptávky, kalkulace) a číselníky kategorií. Uživatel vidí přiřazená střediska (admin všechna).

CREATE TABLE stredisko (
    id         serial PRIMARY KEY,
    kod        text NOT NULL,
    nazev      text NOT NULL,
    zeme       text NOT NULL DEFAULT 'CZ' CHECK (zeme IN ('CZ', 'SK')),     -- státní svátky zdrojů
    mena       text NOT NULL DEFAULT 'CZK' CHECK (mena IN ('CZK', 'EUR')),  -- výchozí měna nových skladů
    adresa     text NOT NULL DEFAULT '',
    poradi     integer NOT NULL DEFAULT 0,
    aktivni    boolean NOT NULL DEFAULT true,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX stredisko_kod ON stredisko (lower(kod));
INSERT INTO stredisko (kod, nazev, zeme, mena, poradi) VALUES
    ('RYM', 'Rýmařov', 'CZ', 'CZK', 1),
    ('SNI', 'Snina', 'SK', 'EUR', 2);

ALTER TABLE sklad ADD COLUMN stredisko_id integer REFERENCES stredisko;
UPDATE sklad s SET stredisko_id = st.id FROM stredisko st WHERE st.kod = s.kod;
UPDATE sklad SET stredisko_id = (SELECT id FROM stredisko WHERE kod = 'RYM') WHERE stredisko_id IS NULL;
ALTER TABLE sklad ALTER COLUMN stredisko_id SET NOT NULL;
ALTER TABLE sklad DROP CONSTRAINT IF EXISTS sklad_kod_key;
CREATE UNIQUE INDEX sklad_kod ON sklad (lower(kod));

ALTER TABLE zdroj ADD COLUMN stredisko_id integer REFERENCES stredisko;      -- čety bez střediska
UPDATE zdroj z SET stredisko_id = s.stredisko_id FROM sklad s WHERE s.id = z.sklad_id;

ALTER TABLE zakazka ADD COLUMN stredisko_id integer REFERENCES stredisko;    -- hlavní středisko zakázky
UPDATE zakazka z SET stredisko_id = s.stredisko_id FROM sklad s WHERE s.id = z.sklad_id;
UPDATE zakazka SET stredisko_id = (SELECT id FROM stredisko WHERE kod = 'RYM') WHERE stredisko_id IS NULL;
ALTER TABLE zakazka ALTER COLUMN stredisko_id SET NOT NULL;

CREATE TABLE uzivatel_stredisko (
    email         text NOT NULL REFERENCES uzivatel ON DELETE CASCADE,
    stredisko_id  integer NOT NULL REFERENCES stredisko ON DELETE CASCADE,
    PRIMARY KEY (email, stredisko_id)
);
