-- Montáže a čety (krok 3e, Luděk 13. 12. 2026): montáž u zakázky, poptávka montáže četám po řadě
-- od nejbližší k místu stavby (e-mail + SMS), lhůta na odpověď v pracovních dnech, přijetí / odmítnutí,
-- při odmítnutí nebo vypršení lhůty jde výzva další četě. Četa = zdroj druhu „ceta“ (číselník zdrojů).

-- četa: firma v CRM (fakturace, IČO) a jazyk zpráv (cs / sk)
ALTER TABLE zdroj ADD COLUMN IF NOT EXISTS firma_id integer REFERENCES zakaznik ON DELETE SET NULL;
ALTER TABLE zdroj ADD COLUMN IF NOT EXISTS jazyk text NOT NULL DEFAULT 'cs' CHECK (jazyk IN ('cs', 'sk'));
ALTER TABLE zdroj ADD COLUMN IF NOT EXISTS osob integer CHECK (osob IS NULL OR osob > 0);   -- počet lidí čety

CREATE TABLE IF NOT EXISTS montaz_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

CREATE TABLE IF NOT EXISTS montaz (
    id               serial PRIMARY KEY,
    cislo            text NOT NULL UNIQUE,                       -- MO-26-0001
    zakazka_id       integer NOT NULL REFERENCES zakazka ON DELETE CASCADE,
    stav             text NOT NULL DEFAULT 'koncept' CHECK (stav IN
                     ('koncept', 'poptavka', 'nikdo', 'potvrzeno', 'probiha', 'dokonceno', 'zruseno')),
    misto            text NOT NULL DEFAULT '',                   -- adresa stavby
    termin_od        date,                                       -- požadovaný nástup
    termin_do        date,                                       -- požadované dokončení
    dni              numeric(6,1),                               -- předpoklad pracovních dní (z kalkulace)
    osob             integer,                                    -- předpoklad lidí v četě (z kalkulace)
    rozsah           text NOT NULL DEFAULT '',                   -- co se montuje (vidí četa)
    pokyny           text NOT NULL DEFAULT '',                   -- přístup, kontakt na stavbě, jeřáb… (vidí četa)
    poznamka         text NOT NULL DEFAULT '',                   -- interní (četa nevidí)
    mena             text NOT NULL DEFAULT 'CZK' CHECK (mena IN ('CZK', 'EUR')),
    cena_sjednana    numeric(12,2),                              -- cena za montáž bez DPH (vidí četa)
    cena_skutecna    numeric(12,2),                              -- vyfakturováno četou (vyhodnocení)
    ceta_id          integer REFERENCES zdroj,                   -- přijatá / přiřazená četa
    potvrzeno_od     date,                                       -- nástup potvrzený četou
    zahajeno         timestamptz,
    dokonceno        timestamptz,
    hlaseni          text NOT NULL DEFAULT '',                   -- zpráva čety o dokončení (vady, nedodělky)
    aktivita_id      integer REFERENCES aktivita ON DELETE SET NULL,   -- událost „Montáž“ v kalendáři
    vytvoril         text NOT NULL,
    vytvoreno        timestamptz NOT NULL DEFAULT now(),
    zmeneno          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS montaz_zakazka ON montaz (zakazka_id);
CREATE INDEX IF NOT EXISTS montaz_ceta ON montaz (ceta_id);

-- výzvy četám v pořadí: ceka (ještě neoslovená) → oslovena → prijato / odmitnuto / vyprselo; zruseno
CREATE TABLE IF NOT EXISTS montaz_vyzva (
    id               serial PRIMARY KEY,
    montaz_id        integer NOT NULL REFERENCES montaz ON DELETE CASCADE,
    ceta_id          integer NOT NULL REFERENCES zdroj,
    poradi           integer NOT NULL,
    km               numeric(8,1),                               -- vzdálenost výchozího místa čety od stavby
    stav             text NOT NULL DEFAULT 'ceka' CHECK (stav IN
                     ('ceka', 'oslovena', 'prijato', 'odmitnuto', 'vyprselo', 'zruseno')),
    odeslano         timestamptz,
    lhuta            timestamptz,
    odpoved          timestamptz,
    nastup           date,                                       -- kdy četa nastoupí (při přijetí)
    duvod            text NOT NULL DEFAULT '',                   -- důvod odmítnutí / poznámka čety
    token            text UNIQUE,                                -- sha256 odkazu ve zprávě (odpověď bez přihlášení)
    kanaly           text NOT NULL DEFAULT '',                   -- čím odešla (e-mail, SMS) nebo chyba
    UNIQUE (montaz_id, ceta_id)
);
CREATE INDEX IF NOT EXISTS montaz_vyzva_lhuta ON montaz_vyzva (lhuta) WHERE stav = 'oslovena';

CREATE TABLE IF NOT EXISTS montaz_udalost (
    id         serial PRIMARY KEY,
    montaz_id  integer NOT NULL REFERENCES montaz ON DELETE CASCADE,
    kdy        timestamptz NOT NULL DEFAULT now(),
    kdo        text NOT NULL,
    text       text NOT NULL
);
CREATE INDEX IF NOT EXISTS montaz_udalost_m ON montaz_udalost (montaz_id, id);

CREATE TABLE IF NOT EXISTS montaz_foto (
    id         serial PRIMARY KEY,
    montaz_id  integer NOT NULL REFERENCES montaz ON DELETE CASCADE,
    data       bytea NOT NULL,
    mime       text NOT NULL,
    nazev      text NOT NULL DEFAULT '',
    vytvoril   text NOT NULL,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS montaz_foto_m ON montaz_foto (montaz_id);

-- práva: modul montaze (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT 'planovac', 'montaze', a, 'vse' FROM unnest(ARRAY['cteni', 'zapis', 'uprava', 'mazani']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'planovac')
UNION ALL
SELECT r, 'montaze', a, 'vse' FROM unnest(ARRAY['obchodnik', 'technik']) r, unnest(ARRAY['cteni', 'zapis', 'uprava']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT r, 'montaze', 'cteni', 'vse' FROM unnest(ARRAY['vyroba', 'sklad', 'ctenar']) r
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
ON CONFLICT DO NOTHING;

-- SMS četám (výzvy k montáži) = provozní zprávy: ne marketing, bez podpisu obchodníka
ALTER TABLE sms_zprava DROP CONSTRAINT IF EXISTS sms_zprava_ucel_check;
ALTER TABLE sms_zprava ADD CONSTRAINT sms_zprava_ucel_check CHECK (ucel IN ('obchodni', 'marketing', 'pripominka', 'provozni'));

-- PORTÁL ČET (/portal): přihlášení odkazem z e-mailu (bez hesla), četa vidí jen své výzvy, montáže a servis
ALTER TABLE zdroj ADD COLUMN IF NOT EXISTS portal_verze integer NOT NULL DEFAULT 1;   -- zvýšení = odhlásit všude
ALTER TABLE zdroj ADD COLUMN IF NOT EXISTS portal_naposledy timestamptz;
CREATE TABLE IF NOT EXISTS portal_odkaz (
    id         serial PRIMARY KEY,
    token      text NOT NULL UNIQUE,                    -- sha256 jednorázového odkazu
    ceta_id    integer NOT NULL REFERENCES zdroj ON DELETE CASCADE,
    email      text NOT NULL,
    platnost   timestamptz NOT NULL,
    pouzito    timestamptz,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS portal_odkaz_email ON portal_odkaz (lower(email), vytvoreno);
