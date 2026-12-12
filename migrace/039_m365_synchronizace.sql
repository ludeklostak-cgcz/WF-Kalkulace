-- Synchronizace pošty a kalendáře s Microsoft 365 (Luděk 12. 12. 2026): schránky zapínané v aplikaci,
-- e-maily s klienty a dodavateli přiřazené k firmě / osobě / poptávce / zakázce, kalendář obousměrně.

CREATE TABLE IF NOT EXISTS schranka (
    id              serial PRIMARY KEY,
    adresa          text NOT NULL UNIQUE CHECK (adresa = lower(adresa)),
    uzivatel        text,                                   -- e-mail uživatele aplikace; NULL = společná (obchod@…)
    posta           boolean NOT NULL DEFAULT false,         -- načítat e-maily
    kalendar        boolean NOT NULL DEFAULT false,         -- synchronizovat kalendář
    posta_od        timestamptz,                            -- kurzor: poslední zpracovaný receivedDateTime
    sync_posta      timestamptz,
    sync_kalendar   timestamptz,
    stav            text NOT NULL DEFAULT 'novy' CHECK (stav IN ('novy', 'ok', 'chyba')),
    chyba           text NOT NULL DEFAULT '',
    vytvoril        text NOT NULL,
    vytvoreno       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS schranka_uzivatel ON schranka (uzivatel);

CREATE TABLE IF NOT EXISTS email_zprava (
    id                   serial PRIMARY KEY,
    schranka_id          integer REFERENCES schranka ON DELETE SET NULL,
    graph_id             text NOT NULL,
    internet_message_id  text NOT NULL UNIQUE,                -- stejný e-mail ve dvou schránkách = jeden záznam
    conversation_id      text NOT NULL DEFAULT '',
    smer                 text NOT NULL CHECK (smer IN ('in', 'out')),
    od                   text NOT NULL DEFAULT '',
    od_jmeno             text NOT NULL DEFAULT '',
    komu                 text[] NOT NULL DEFAULT '{}',
    kopie                text[] NOT NULL DEFAULT '{}',
    predmet              text NOT NULL DEFAULT '',
    nahled               text NOT NULL DEFAULT '',
    telo                 text NOT NULL DEFAULT '',            -- text (bez HTML), max. 100 000 znaků
    prilohy              boolean NOT NULL DEFAULT false,
    web_link             text NOT NULL DEFAULT '',
    kdy                  timestamptz NOT NULL,
    firma_id             integer REFERENCES zakaznik ON DELETE SET NULL,
    osoba_id             integer REFERENCES osoba ON DELETE SET NULL,
    poptavka_id          integer REFERENCES poptavka ON DELETE SET NULL,
    zakazka_id           integer REFERENCES zakazka ON DELETE SET NULL,
    prirazeno            text NOT NULL DEFAULT '',            -- adresa / cislo / rucne
    nacteno              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS email_zprava_firma ON email_zprava (firma_id, kdy DESC);
CREATE INDEX IF NOT EXISTS email_zprava_poptavka ON email_zprava (poptavka_id);
CREATE INDEX IF NOT EXISTS email_zprava_zakazka ON email_zprava (zakazka_id);
CREATE INDEX IF NOT EXISTS email_zprava_kdy ON email_zprava (kdy DESC);

ALTER TABLE aktivita ADD COLUMN IF NOT EXISTS outlook_schranka_id integer REFERENCES schranka ON DELETE SET NULL;
ALTER TABLE aktivita ADD COLUMN IF NOT EXISTS outlook_zmeneno timestamptz;   -- lastModifiedDateTime v Outlooku
ALTER TABLE aktivita ADD COLUMN IF NOT EXISTS outlook_sync timestamptz;      -- poslední shoda s Outlookem
ALTER TABLE aktivita ADD COLUMN IF NOT EXISTS outlook_ical text;             -- iCalUId (stejná schůzka u více lidí)
CREATE INDEX IF NOT EXISTS aktivita_outlook ON aktivita (outlook_id);
CREATE INDEX IF NOT EXISTS aktivita_outlook_ical ON aktivita (outlook_ical);
