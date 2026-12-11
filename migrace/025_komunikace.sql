-- SMS a marketingové kampaně (Luděk 11. 12. 2026).
-- SMS: GoSMS přímo z aplikace (odchozí fronta s pravidlem času odesílání, doručenky, příchozí odpovědi, STOP).
-- E-maily: ze schránky Microsoft 365 (Graph, MIME s List-Unsubscribe a List-Unsubscribe-Post).
-- Oslovit lze kontakt se souhlasem nebo stávajícího zákazníka (§ 7 zák. 480/2004 Sb.), nikdy odhlášeného.

-- telefon uživatele (připomínky úkolů SMS)
ALTER TABLE uzivatel ADD COLUMN telefon text NOT NULL DEFAULT '';

CREATE TABLE sms_sablona (
    id        serial PRIMARY KEY,
    nazev     text NOT NULL,
    text      text NOT NULL,
    aktivni   boolean NOT NULL DEFAULT true,
    vytvoril  text,
    vytvoreno timestamptz NOT NULL DEFAULT now()
);
INSERT INTO sms_sablona (nazev, text) VALUES
    ('Potvrzení zaměření', 'Dobrý den, potvrzujeme zaměření {datum} v {cas}. WOOD FORTE, {telefon_firmy}'),
    ('Nabídka odeslána', 'Dobrý den, poslali jsme Vám e-mailem cenovou nabídku {poptavka}. S pozdravem WOOD FORTE');

CREATE TABLE sms_zprava (
    id            bigserial PRIMARY KEY,
    smer          text NOT NULL CHECK (smer IN ('out', 'in')),
    telefon       text NOT NULL,                               -- +420…
    text          text NOT NULL,
    stav          text NOT NULL CHECK (stav IN ('fronta', 'odesila', 'odeslano', 'doruceno', 'chyba', 'zruseno', 'prijato')),
    ucel          text NOT NULL DEFAULT 'obchodni' CHECK (ucel IN ('obchodni', 'marketing', 'pripominka')),
    naplanovano   timestamptz NOT NULL DEFAULT now(),          -- nejdřív kdy odejde (pravidlo času odesílání)
    odeslano      timestamptz,
    doruceno      timestamptz,
    chyba         text NOT NULL DEFAULT '',
    gosms_id      text,
    firma_id      integer REFERENCES zakaznik ON DELETE SET NULL,
    osoba_id      integer REFERENCES osoba ON DELETE SET NULL,
    poptavka_id   integer REFERENCES poptavka ON DELETE SET NULL,
    kampan_id     integer,
    odpoved_na    bigint REFERENCES sms_zprava ON DELETE SET NULL,
    precteno      boolean NOT NULL DEFAULT false,              -- příchozí
    vytvoril      text,
    vytvoreno     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sms_fronta ON sms_zprava (naplanovano) WHERE stav = 'fronta';
CREATE INDEX sms_telefon ON sms_zprava (telefon, vytvoreno DESC);
CREATE INDEX sms_firma ON sms_zprava (firma_id, vytvoreno DESC);
CREATE UNIQUE INDEX sms_prichozi_gosms ON sms_zprava (gosms_id, telefon, text) WHERE smer = 'in';

-- souhlasy a odhlášení (podle adresy: e-mail malými písmeny / telefon +420…)
CREATE TABLE marketing_souhlas (
    kanal     text NOT NULL CHECK (kanal IN ('email', 'sms')),
    adresa    text NOT NULL,
    kdy       timestamptz NOT NULL DEFAULT now(),
    zdroj     text NOT NULL DEFAULT '',                        -- formulář, osobně, e-mail…
    kdo       text,
    PRIMARY KEY (kanal, adresa)
);
CREATE TABLE marketing_odhlaseni (
    kanal     text NOT NULL CHECK (kanal IN ('email', 'sms')),
    adresa    text NOT NULL,
    kdy       timestamptz NOT NULL DEFAULT now(),
    zdroj     text NOT NULL DEFAULT '',                        -- odkaz v e-mailu, jedním klikem, STOP, ručně
    kampan_id integer,
    PRIMARY KEY (kanal, adresa)
);

-- skupiny příjemců
CREATE TABLE marketing_skupina (
    id        serial PRIMARY KEY,
    nazev     text NOT NULL UNIQUE,
    popis     text NOT NULL DEFAULT '',
    vytvoreno timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE marketing_skupina_clen (
    skupina_id integer NOT NULL REFERENCES marketing_skupina ON DELETE CASCADE,
    firma_id   integer NOT NULL REFERENCES zakaznik ON DELETE CASCADE,
    PRIMARY KEY (skupina_id, firma_id)
);

-- kampaně
CREATE TABLE kampan (
    id              serial PRIMARY KEY,
    nazev           text NOT NULL,
    kanal           text NOT NULL CHECK (kanal IN ('email', 'sms')),
    stav            text NOT NULL DEFAULT 'koncept' CHECK (stav IN ('koncept', 'naplanovano', 'odesila', 'odeslano', 'zruseno')),
    predmet         text NOT NULL DEFAULT '',
    preheader       text NOT NULL DEFAULT '',
    odesilatel      text NOT NULL DEFAULT 'WOOD FORTE',
    rezim           text NOT NULL DEFAULT 'bloky' CHECK (rezim IN ('bloky', 'html')),
    bloky           jsonb NOT NULL DEFAULT '[]',
    html            text NOT NULL DEFAULT '',                  -- hotové HTML (navrhuje Claude)
    sms_text        text NOT NULL DEFAULT '',
    segment         jsonb NOT NULL DEFAULT '{}',               -- vztahy, skupiny, firmy, komu ve firmě
    cenik_hladina_id integer REFERENCES cenik_hladina ON DELETE SET NULL,   -- ceny produktů v newsletteru
    naplanovano_na  timestamptz,
    verejna_adresa  text NOT NULL DEFAULT '',
    vytvoril        text,
    vytvoreno       timestamptz NOT NULL DEFAULT now(),
    zmeneno         timestamptz NOT NULL DEFAULT now(),
    spusteno        timestamptz,
    dokonceno       timestamptz
);
ALTER TABLE sms_zprava ADD CONSTRAINT sms_kampan FOREIGN KEY (kampan_id) REFERENCES kampan ON DELETE SET NULL;

CREATE TABLE kampan_prijemce (
    id          bigserial PRIMARY KEY,
    kampan_id   integer NOT NULL REFERENCES kampan ON DELETE CASCADE,
    adresa      text NOT NULL,                                  -- e-mail / telefon
    jmeno       text NOT NULL DEFAULT '',
    firma_id    integer REFERENCES zakaznik ON DELETE SET NULL,
    osoba_id    integer REFERENCES osoba ON DELETE SET NULL,
    duvod       text NOT NULL DEFAULT '',                       -- souhlas / zákazník
    token       text NOT NULL UNIQUE,
    stav        text NOT NULL DEFAULT 'fronta' CHECK (stav IN ('fronta', 'odeslano', 'chyba', 'vynechano')),
    chyba       text NOT NULL DEFAULT '',
    odeslano    timestamptz,
    otevreno    timestamptz,
    otevreni    integer NOT NULL DEFAULT 0,
    kliknuto    timestamptz,
    kliku       integer NOT NULL DEFAULT 0,
    odhlaseno   timestamptz,
    UNIQUE (kampan_id, adresa)
);
CREATE INDEX kampan_prijemce_fronta ON kampan_prijemce (kampan_id) WHERE stav = 'fronta';

CREATE TABLE kampan_klik (
    prijemce_id bigint NOT NULL REFERENCES kampan_prijemce ON DELETE CASCADE,
    url         text NOT NULL,
    kdy         timestamptz NOT NULL DEFAULT now()
);

-- odeslané e-maily (připomínky, test) – kontrola limitu schránky
CREATE TABLE email_odeslany (
    id        bigserial PRIMARY KEY,
    komu      text NOT NULL,
    predmet   text NOT NULL,
    ucel      text NOT NULL,
    kdy       timestamptz NOT NULL DEFAULT now(),
    chyba     text NOT NULL DEFAULT ''
);
CREATE INDEX email_odeslany_kdy ON email_odeslany (kdy);

-- práva (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, 'sms', a, 'vse' FROM unnest(ARRAY['obchodnik', 'technik', 'planovac']) r, unnest(ARRAY['cteni', 'zapis']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'obchodnik', 'marketing', a, 'vse' FROM unnest(ARRAY['cteni', 'zapis', 'uprava']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'obchodnik')
UNION ALL
SELECT 'ctenar', m, 'cteni', 'vse' FROM unnest(ARRAY['sms', 'marketing']) m
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'ctenar')
ON CONFLICT DO NOTHING;
