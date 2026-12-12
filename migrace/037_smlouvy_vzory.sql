-- Vzory smluv: každý účel (druh smlouvy × spotřebitel / podnikatel) má vlastní články a vlastní pasáže (Luděk 12. 12. 2026)
-- Výchozí vzory a texty doplní aplikace z app/smlouvy_knihovna.py (smlouvy.zajisti_knihovnu); úpravy z původní
-- společné knihovny (smlouva_pasaz) se při tom převezmou. Tabulka smlouva_pasaz zůstává jen jako záloha.

CREATE TABLE IF NOT EXISTS smlouva_vzor (
    kod            text PRIMARY KEY,                            -- sod_osoba, sod_firma, … / vlastní sod_osoba_2
    druh           text NOT NULL CHECK (druh IN ('sod', 'kupni', 'ramcova', 'dodatek')),
    koncept        text NOT NULL CHECK (koncept IN ('firma', 'osoba')),
    nazev          text NOT NULL,
    popis          text NOT NULL DEFAULT '',
    poradi         integer NOT NULL DEFAULT 100,
    clanky         jsonb NOT NULL DEFAULT '[]',                 -- [[kod, název], …] v pořadí
    aktivni        boolean NOT NULL DEFAULT true,
    vychozi        boolean NOT NULL DEFAULT false,              -- nabízí se jako první pro druh × koncept
    vlastni        boolean NOT NULL DEFAULT false,              -- založený uživatelem (kopie)
    zkontroloval   text NOT NULL DEFAULT '',                    -- advokát
    zkontrolovano  date,
    upravil        text,
    upraveno       timestamptz
);

CREATE TABLE IF NOT EXISTS smlouva_vzor_pasaz (
    vzor       text NOT NULL REFERENCES smlouva_vzor ON DELETE CASCADE,
    kod        text NOT NULL,
    clanek     text NOT NULL,
    poradi     integer NOT NULL DEFAULT 100,
    nazev      text NOT NULL,
    text       text NOT NULL,
    vychozi    boolean NOT NULL DEFAULT true,                   -- zapnutá v nové smlouvě
    povinna    boolean NOT NULL DEFAULT false,                  -- nejde vypnout
    produkty   text[] NOT NULL DEFAULT '{}',                    -- prázdné = všechny výrobky
    aktivni    boolean NOT NULL DEFAULT true,                   -- vyřazená se do nových smluv nedává
    vlastni    boolean NOT NULL DEFAULT false,
    upravil    text,
    upraveno   timestamptz,
    PRIMARY KEY (vzor, kod)
);

ALTER TABLE smlouva ADD COLUMN IF NOT EXISTS vzor text;
ALTER TABLE smlouva ADD COLUMN IF NOT EXISTS clanky jsonb NOT NULL DEFAULT '[]';
UPDATE smlouva SET vzor = druh || '_' || CASE WHEN druh = 'ramcova' THEN 'firma' ELSE koncept END WHERE vzor IS NULL;
