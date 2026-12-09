-- Etapa 1: zákazníci, kontaktní osoby a poptávky.

CREATE TABLE zakaznik (
    id          serial PRIMARY KEY,
    typ         text NOT NULL CHECK (typ IN ('osoba', 'firma')),
    nazev       text NOT NULL,                 -- osoba: „Příjmení Jméno“ (jako v Raynetu), firma: obchodní jméno
    ico         text CHECK (ico ~ '^\d{8}$'),
    dic         text,
    adresa      text NOT NULL DEFAULT '',
    email       text CHECK (email = lower(email)),
    telefon     text NOT NULL DEFAULT '',
    raynet_id   integer,
    poznamka    text NOT NULL DEFAULT '',
    vytvoreno   timestamptz NOT NULL DEFAULT now(),
    vytvoril    text NOT NULL
);
CREATE UNIQUE INDEX zakaznik_ico ON zakaznik (ico) WHERE ico IS NOT NULL;
CREATE UNIQUE INDEX zakaznik_raynet ON zakaznik (raynet_id) WHERE raynet_id IS NOT NULL;
CREATE INDEX zakaznik_email ON zakaznik (email);

CREATE TABLE kontakt (
    id          serial PRIMARY KEY,
    zakaznik_id integer NOT NULL REFERENCES zakaznik ON DELETE CASCADE,
    jmeno       text NOT NULL,
    funkce      text NOT NULL DEFAULT '',
    email       text CHECK (email = lower(email)),
    telefon     text NOT NULL DEFAULT '',
    raynet_id   integer,
    vytvoreno   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX kontakt_zakaznik ON kontakt (zakaznik_id);
CREATE INDEX kontakt_email ON kontakt (email);

-- Číselná řada poptávek po letech: P-26-0001 …
CREATE TABLE poptavka_rada (
    rok      integer PRIMARY KEY,
    posledni integer NOT NULL
);

CREATE TABLE poptavka (
    id            serial PRIMARY KEY,
    cislo         text NOT NULL UNIQUE,          -- P-26-0001 (přiděluje aplikace)
    kod_op        text UNIQUE,                   -- OWF-26-0054 (přiděluje Raynet, doplní se po založení OP)
    raynet_op_id  integer,
    zakaznik_id   integer NOT NULL REFERENCES zakaznik,
    kontakt_id    integer REFERENCES kontakt ON DELETE SET NULL,
    produkt       text NOT NULL,
    zdroj         text NOT NULL,
    stav          text NOT NULL DEFAULT 'nova'
                  CHECK (stav IN ('nova', 'v_reseni', 'nabidka', 'vyhrano', 'prohrano', 'zruseno')),
    misto         text NOT NULL DEFAULT '',      -- místo realizace
    termin        text NOT NULL DEFAULT '',      -- požadovaný termín (volný text: „jaro 2027“)
    popis         text NOT NULL DEFAULT '',      -- popis od klienta
    slozka_url    text,                          -- složka OP na Google Disku
    obchodnik     text,                          -- e-mail uživatele
    technik       text,
    vytvoreno     timestamptz NOT NULL DEFAULT now(),
    vytvoril      text NOT NULL,
    zmeneno       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX poptavka_zakaznik ON poptavka (zakaznik_id);
CREATE INDEX poptavka_stav ON poptavka (stav, zmeneno DESC);

-- Historie poptávky: založení, změny stavu a údajů, poznámky.
CREATE TABLE poptavka_udalost (
    id          bigserial PRIMARY KEY,
    poptavka_id integer NOT NULL REFERENCES poptavka ON DELETE CASCADE,
    kdy         timestamptz NOT NULL DEFAULT now(),
    kdo         text NOT NULL,
    druh        text NOT NULL CHECK (druh IN ('zalozeni', 'stav', 'zmena', 'poznamka')),
    text        text NOT NULL
);
CREATE INDEX poptavka_udalost_poptavka ON poptavka_udalost (poptavka_id, kdy DESC);
