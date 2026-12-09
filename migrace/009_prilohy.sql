-- Přílohy poptávky (PD, statika, fotky, e-maily, odeslané nabídky). Zatím v databázi; při napojení Disku se přesunou.
CREATE TABLE priloha (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    poptavka_id integer REFERENCES poptavka ON DELETE CASCADE,       -- NULL = návrh z e-mailu ještě nepotvrzený
    ai_navrh_id uuid REFERENCES ai_navrh ON DELETE SET NULL,
    nazev       text NOT NULL,
    mime        text NOT NULL,
    velikost    integer NOT NULL,
    sha256      text NOT NULL,
    obsah       bytea NOT NULL,
    druh        text NOT NULL CHECK (druh IN ('vykres', 'statika', 'foto', 'email', 'nabidka', 'jine')),
    zdroj       text NOT NULL CHECK (zdroj IN ('nahrano', 'email', 'prilohy_ai', 'nabidka')),
    popis       text NOT NULL DEFAULT '',
    autor       text NOT NULL,
    vytvoreno   timestamptz NOT NULL DEFAULT now(),
    smazano     timestamptz,
    smazal      text
);
ALTER TABLE priloha ALTER COLUMN obsah SET STORAGE EXTERNAL;   -- PDF a JPG jsou už komprimované
CREATE INDEX priloha_poptavka ON priloha (poptavka_id, vytvoreno) WHERE smazano IS NULL;
CREATE INDEX priloha_navrh ON priloha (ai_navrh_id) WHERE poptavka_id IS NULL;
