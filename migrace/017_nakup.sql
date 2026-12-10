-- Etapa 3d: dodavatelé, hromadné objednávky, příjem proti objednávce.

CREATE TABLE dodavatel (
    id                  serial PRIMARY KEY,
    nazev               text NOT NULL,
    ico                 text NOT NULL DEFAULT '',
    email               text NOT NULL DEFAULT '',            -- pro objednávky
    telefon             text NOT NULL DEFAULT '',
    kontakt             text NOT NULL DEFAULT '',            -- kontaktní osoba
    dodaci_lhuta_tydny  numeric(5,1) CHECK (dodaci_lhuta_tydny >= 0),   -- výchozí, karta ji může přepsat
    poznamka            text NOT NULL DEFAULT '',
    aktivni             boolean NOT NULL DEFAULT true,
    vytvoreno           timestamptz NOT NULL DEFAULT now(),
    zmeneno             timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX dodavatel_nazev ON dodavatel (lower(nazev));

ALTER TABLE skladova_karta ADD COLUMN dodavatel_id integer REFERENCES dodavatel;

-- dodavatelé z dosavadního textového pole karet
INSERT INTO dodavatel (nazev)
SELECT DISTINCT ON (lower(trim(dodavatel))) trim(dodavatel) FROM skladova_karta WHERE trim(dodavatel) <> ''
ORDER BY lower(trim(dodavatel)), trim(dodavatel);
UPDATE skladova_karta k SET dodavatel_id = d.id FROM dodavatel d WHERE lower(trim(k.dodavatel)) = lower(d.nazev);

CREATE TABLE objednavka_rada (
    rok      integer PRIMARY KEY,
    posledni integer NOT NULL
);

CREATE TABLE objednavka (
    id                 serial PRIMARY KEY,
    cislo              text NOT NULL UNIQUE,                  -- OBJ-26-0001
    dodavatel_id       integer NOT NULL REFERENCES dodavatel,
    sklad_id           integer NOT NULL REFERENCES sklad,     -- cílový sklad
    stav               text NOT NULL DEFAULT 'navrh' CHECK (stav IN (
                          'navrh', 'odeslana', 'potvrzena', 'castecne', 'prijata', 'zrusena')),
    pozadovany_termin  date,
    potvrzeny_termin   date,
    odeslano           date,
    poznamka           text NOT NULL DEFAULT '',
    vytvoril           text,
    vytvoreno          timestamptz NOT NULL DEFAULT now(),
    zmeneno            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE objednavka_polozka (
    id             serial PRIMARY KEY,
    objednavka_id  integer NOT NULL REFERENCES objednavka ON DELETE CASCADE,
    karta_id       integer NOT NULL REFERENCES skladova_karta,
    mnozstvi_mj    numeric(12,3) NOT NULL CHECK (mnozstvi_mj > 0),
    ks_na_mj       numeric(12,3) NOT NULL CHECK (ks_na_mj > 0),
    kusy           numeric(12,3) NOT NULL CHECK (kusy > 0),
    cena_mj        numeric(14,4) CHECK (cena_mj >= 0),        -- v měně cílového skladu, nepovinná
    prijato_kusy   numeric(12,3) NOT NULL DEFAULT 0,
    poznamka       text NOT NULL DEFAULT '',
    UNIQUE (objednavka_id, karta_id)
);
CREATE INDEX objednavka_polozka_karta ON objednavka_polozka (karta_id);

CREATE TABLE objednavka_udalost (
    id             bigserial PRIMARY KEY,
    objednavka_id  integer NOT NULL REFERENCES objednavka ON DELETE CASCADE,
    kdo            text NOT NULL,
    text           text NOT NULL,
    kdy            timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE pohyb ADD COLUMN objednavka_polozka_id integer REFERENCES objednavka_polozka;
