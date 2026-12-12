-- Smlouvy skládané z pasáží (SoD, kupní, rámcová B2B, dodatek), předávací protokoly a dodací listy (Luděk 12. 12. 2026)

CREATE TABLE IF NOT EXISTS smlouva_pasaz (                       -- knihovna pasáží (výchozí v app/smlouvy_knihovna.py)
    kod        text PRIMARY KEY,
    druhy      text[] NOT NULL,
    clanek     text NOT NULL,
    poradi     integer NOT NULL DEFAULT 100,
    nazev      text NOT NULL,
    text       text NOT NULL,
    pro        text NOT NULL DEFAULT 'vse' CHECK (pro IN ('vse', 'firma', 'osoba')),
    vychozi    boolean NOT NULL DEFAULT true,
    povinna    boolean NOT NULL DEFAULT false,
    produkty   text[] NOT NULL DEFAULT '{}',                   -- prázdné = všechny výrobky
    aktivni    boolean NOT NULL DEFAULT true,
    vlastni    boolean NOT NULL DEFAULT false,                 -- založená uživatelem (není ve výchozí knihovně)
    upravil    text,
    upraveno   timestamptz
);

CREATE TABLE IF NOT EXISTS smlouva_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

CREATE TABLE IF NOT EXISTS smlouva (
    id               serial PRIMARY KEY,
    cislo            text NOT NULL UNIQUE,                     -- SWF-26-0001, dodatek SWF-26-0001-D1
    druh             text NOT NULL CHECK (druh IN ('sod', 'kupni', 'ramcova', 'dodatek')),
    koncept          text NOT NULL DEFAULT 'osoba' CHECK (koncept IN ('firma', 'osoba')),
    stav             text NOT NULL DEFAULT 'koncept' CHECK (stav IN ('koncept', 'odeslana', 'podepsana', 'zrusena')),
    zakaznik_id      integer NOT NULL REFERENCES zakaznik,
    zakazka_id       integer REFERENCES zakazka,
    nabidka_id       integer REFERENCES nabidka,
    nadrazena_id     integer REFERENCES smlouva,               -- dodatek → původní smlouva
    nazev            text NOT NULL DEFAULT '',
    udaje            jsonb NOT NULL DEFAULT '{}',
    pasaze           jsonb NOT NULL DEFAULT '[]',              -- snímek pasáží: kod, clanek, nazev, text, zapnuto, upraveno
    podepsano        date,
    podepsany_soubor bytea,
    podepsany_nazev  text,
    podepsany_mime   text,
    vytvoril         text NOT NULL,
    vytvoreno        timestamptz NOT NULL DEFAULT now(),
    zmeneno          timestamptz NOT NULL DEFAULT now(),
    odeslano         timestamptz
);
CREATE INDEX IF NOT EXISTS smlouva_zakazka ON smlouva (zakazka_id);
CREATE INDEX IF NOT EXISTS smlouva_zakaznik ON smlouva (zakaznik_id);

CREATE TABLE IF NOT EXISTS protokol_rada (druh text NOT NULL, rok integer NOT NULL, posledni integer NOT NULL,
                                          PRIMARY KEY (druh, rok));

CREATE TABLE IF NOT EXISTS protokol (
    id               serial PRIMARY KEY,
    cislo            text NOT NULL UNIQUE,                     -- PP-26-0001 předávací, DL-26-0001 dodací list
    druh             text NOT NULL CHECK (druh IN ('predavaci', 'dodaci')),
    zakazka_id       integer REFERENCES zakazka,
    zakaznik_id      integer NOT NULL REFERENCES zakaznik,
    stav             text NOT NULL DEFAULT 'koncept' CHECK (stav IN ('koncept', 'podepsano', 'zruseno')),
    datum            timestamptz NOT NULL DEFAULT now(),
    misto            text NOT NULL DEFAULT '',
    polozky          jsonb NOT NULL DEFAULT '[]',              -- nazev, mnozstvi, mj, prevzato, poznamka
    vysledek         text NOT NULL DEFAULT 'bez_vad' CHECK (vysledek IN ('bez_vad', 'drobne_vady', 'neprevzato')),
    vady             text NOT NULL DEFAULT '',
    poznamka         text NOT NULL DEFAULT '',
    predal_jmeno     text NOT NULL DEFAULT '',
    prevzal_jmeno    text NOT NULL DEFAULT '',
    podpis_predal    bytea,
    podpis_prevzal   bytea,
    email_klient     text NOT NULL DEFAULT '',
    pdf              bytea,
    odeslano         timestamptz,
    vytvoril         text NOT NULL,
    vytvoreno        timestamptz NOT NULL DEFAULT now(),
    uzavrel          text,
    uzavreno         timestamptz
);
CREATE INDEX IF NOT EXISTS protokol_zakazka ON protokol (zakazka_id);

CREATE TABLE IF NOT EXISTS protokol_foto (
    id           serial PRIMARY KEY,
    protokol_id  integer NOT NULL REFERENCES protokol ON DELETE CASCADE,
    data         bytea NOT NULL,
    mime         text NOT NULL,
    nazev        text NOT NULL DEFAULT '',
    vytvoril     text NOT NULL,
    vytvoreno    timestamptz NOT NULL DEFAULT now()
);

-- práva (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT 'obchodnik', 'smlouvy', a, 'vse' FROM unnest(ARRAY['cteni', 'zapis', 'uprava', 'mazani']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'obchodnik')
UNION ALL
SELECT r, 'smlouvy', 'cteni', 'vse' FROM unnest(ARRAY['technik', 'planovac', 'ctenar']) r
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT r, 'protokoly', a, 'vse' FROM unnest(ARRAY['obchodnik', 'technik', 'planovac', 'vyroba', 'sklad']) r,
       unnest(ARRAY['cteni', 'zapis', 'uprava']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'ctenar', 'protokoly', 'cteni', 'vse' WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'ctenar')
ON CONFLICT DO NOTHING;
