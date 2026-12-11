-- Logistika (Luděk 11. 12. 2026): přepravy k zakázkám a objednávkám materiálu, poptávka více dopravcům,
-- porovnání nabídek, objednávka dopravy, stavy a náklady na přepravu.
INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi)
SELECT 'vztah_firmy', 'dopravce', 'Dopravce', 7
WHERE NOT EXISTS (SELECT 1 FROM ciselnik_hodnota WHERE ciselnik = 'vztah_firmy' AND kod = 'dopravce');

CREATE TABLE preprava_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

CREATE TABLE preprava (
    id              serial PRIMARY KEY,
    cislo           text NOT NULL UNIQUE,                     -- PR-26-0001
    typ             text NOT NULL CHECK (typ IN ('expedice', 'material', 'presun', 'jine')),
    stav            text NOT NULL DEFAULT 'koncept'
                    CHECK (stav IN ('koncept', 'poptano', 'nabidky', 'objednano', 'nalozeno', 'doruceno', 'zruseno')),
    zakazka_id      integer REFERENCES zakazka ON DELETE SET NULL,
    objednavka_id   integer REFERENCES objednavka ON DELETE SET NULL,
    stredisko_id    integer REFERENCES stredisko,
    odkud           text NOT NULL DEFAULT '',
    kam             text NOT NULL DEFAULT '',
    nakladka_od     date,
    nakladka_do     date,
    vykladka        date,
    naklad          text NOT NULL DEFAULT '',                 -- popis nákladu
    hmotnost_kg     numeric(10,1),
    palet           integer,
    delka_m         numeric(6,2),                             -- nejdelší kus (krovy, nosníky)
    pozadavky       text[] NOT NULL DEFAULT '{}',             -- hydraulická ruka, plachta, návěs…
    vzdalenost_km   numeric(8,1),
    dopravce_id     integer REFERENCES zakaznik,
    cena_sjednana   numeric(12,2),
    cena_skutecna   numeric(12,2),
    mena            text NOT NULL DEFAULT 'CZK' CHECK (mena IN ('CZK', 'EUR')),
    kontakt_nakladka text NOT NULL DEFAULT '',
    kontakt_vykladka text NOT NULL DEFAULT '',
    poznamka        text NOT NULL DEFAULT '',
    objednano       timestamptz,
    nalozeno        timestamptz,
    doruceno        timestamptz,
    vytvoril        text NOT NULL,
    vytvoreno       timestamptz NOT NULL DEFAULT now(),
    zmeneno         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX preprava_zakazka ON preprava (zakazka_id);
CREATE INDEX preprava_objednavka ON preprava (objednavka_id);
CREATE INDEX preprava_stav ON preprava (stav, nakladka_od);

CREATE TABLE preprava_nabidka (
    id            serial PRIMARY KEY,
    preprava_id   integer NOT NULL REFERENCES preprava ON DELETE CASCADE,
    dopravce_id   integer NOT NULL REFERENCES zakaznik,
    stav          text NOT NULL DEFAULT 'poslano' CHECK (stav IN ('poslano', 'nabidka', 'odmitnuto', 'vybrano', 'nevybrano')),
    email         text NOT NULL DEFAULT '',
    cena          numeric(12,2),
    mena          text NOT NULL DEFAULT 'CZK',
    termin        date,
    poznamka      text NOT NULL DEFAULT '',
    poslano       timestamptz,
    odpoved       timestamptz,
    kdo           text NOT NULL,
    UNIQUE (preprava_id, dopravce_id)
);

CREATE TABLE preprava_udalost (
    id          bigserial PRIMARY KEY,
    preprava_id integer NOT NULL REFERENCES preprava ON DELETE CASCADE,
    kdy         timestamptz NOT NULL DEFAULT now(),
    kdo         text NOT NULL,
    text        text NOT NULL
);

-- práva: modul logistika (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, 'logistika', a, 'vse' FROM unnest(ARRAY['planovac', 'sklad']) r, unnest(ARRAY['cteni', 'zapis', 'uprava', 'mazani']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'obchodnik', 'logistika', a, 'vse' FROM unnest(ARRAY['cteni', 'zapis']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'obchodnik')
UNION ALL
SELECT r, 'logistika', 'cteni', 'vse' FROM unnest(ARRAY['technik', 'vyroba', 'ctenar']) r
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
ON CONFLICT DO NOTHING;
