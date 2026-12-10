-- Etapa 3a: sklady, skladové karty, pohyby (v kusech), rezervace, kurzy ČNB, zakázky a brána zálohy.

ALTER TABLE uzivatel DROP CONSTRAINT uzivatel_role_platne;
ALTER TABLE uzivatel ADD CONSTRAINT uzivatel_role_platne CHECK (
    role <@ ARRAY['admin','obchodnik','technik','spravce_cen','vyroba','ctenar','sklad','planovac']::text[]);

CREATE TABLE sklad (
    id        serial PRIMARY KEY,
    kod       text NOT NULL UNIQUE,
    nazev     text NOT NULL,
    mena      text NOT NULL CHECK (mena IN ('CZK', 'EUR')),
    poradi    integer NOT NULL DEFAULT 0,
    aktivni   boolean NOT NULL DEFAULT true
);
INSERT INTO sklad (kod, nazev, mena, poradi) VALUES ('RYM', 'Rýmařov', 'CZK', 1), ('SNI', 'Snina (SK)', 'EUR', 2);

-- Karta materiálu: skladová jednotka je vždy kus; nákupní jednotka (paleta, balík) se převádí na kusy.
CREATE TABLE skladova_karta (
    id                  serial PRIMARY KEY,
    kod                 text NOT NULL UNIQUE,
    nazev               text NOT NULL,
    druh                text NOT NULL DEFAULT '',            -- druh sortimentu
    delka_mm            numeric(10,1),
    sirka_mm            numeric(10,1),
    tloustka_mm         numeric(10,1),
    nakupni_mj          text NOT NULL DEFAULT 'ks',
    ks_na_mj            numeric(12,3) NOT NULL DEFAULT 1 CHECK (ks_na_mj > 0),   -- ručně, editovatelné
    dodavatel           text NOT NULL DEFAULT '',
    dodaci_lhuta_tydny  numeric(5,1) CHECK (dodaci_lhuta_tydny >= 0),
    material_id         text,                                -- vazba na ceník (nepovinná)
    typy_vyrobku        text[] NOT NULL DEFAULT '{}',
    poznamka            text NOT NULL DEFAULT '',
    aktivni             boolean NOT NULL DEFAULT true,
    vytvoril            text,
    vytvoreno           timestamptz NOT NULL DEFAULT now(),
    zmeneno             timestamptz NOT NULL DEFAULT now()
);

-- Nastavení karty po skladech; umístění (regál, pozice) je připravené pro pozdější použití.
CREATE TABLE karta_sklad (
    karta_id    integer NOT NULL REFERENCES skladova_karta ON DELETE CASCADE,
    sklad_id    integer NOT NULL REFERENCES sklad,
    min_zasoba  numeric(12,3) NOT NULL DEFAULT 0 CHECK (min_zasoba >= 0),
    umisteni    text,
    PRIMARY KEY (karta_id, sklad_id)
);

CREATE TABLE kurz (
    datum   date NOT NULL,
    mena    text NOT NULL,
    kurz    numeric(12,4) NOT NULL CHECK (kurz > 0),    -- Kč za 1 jednotku měny
    zdroj   text NOT NULL DEFAULT 'ČNB',
    PRIMARY KEY (datum, mena)
);

CREATE TABLE zakazka_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

CREATE TABLE zakazka (
    id               serial PRIMARY KEY,
    cislo            text NOT NULL UNIQUE,                           -- Z-26-0001
    poptavka_id      integer NOT NULL UNIQUE REFERENCES poptavka,
    kalkulace_id     integer NOT NULL REFERENCES kalkulace,
    stav             text NOT NULL DEFAULT 'ceka_zaloha' CHECK (stav IN (
                        'ceka_zaloha', 'priprava', 've_fronte', 've_vyrobe', 'expedovano', 'prevzato',
                        'montaz', 'dokonceno', 'uzavreno', 'pozastaveno', 'storno')),
    sklad_id         integer REFERENCES sklad,                       -- výrobní sklad zakázky
    zaloha_uhrazena  date,
    zaloha_doklad    text,
    zaloha_castka    numeric(14,2),
    zaloha_zdroj     text,                                           -- idoklad / ručně
    vyjimka          text,                                           -- výjimka administrátora z brány zálohy
    vyjimka_kdo      text,
    vyjimka_kdy      timestamptz,
    termin_vyroby    date,
    termin_expedice  date,
    poznamka         text NOT NULL DEFAULT '',
    vytvoril         text,
    vytvoreno        timestamptz NOT NULL DEFAULT now(),
    zmeneno          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE zakazka_udalost (
    id          bigserial PRIMARY KEY,
    zakazka_id  integer NOT NULL REFERENCES zakazka ON DELETE CASCADE,
    kdo         text NOT NULL,
    druh        text NOT NULL,
    text        text NOT NULL,
    kdy         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rezervace (
    id          serial PRIMARY KEY,
    zakazka_id  integer NOT NULL REFERENCES zakazka,
    karta_id    integer NOT NULL REFERENCES skladova_karta,
    sklad_id    integer NOT NULL REFERENCES sklad,
    kusy        numeric(12,3) NOT NULL CHECK (kusy > 0),
    vydano      numeric(12,3) NOT NULL DEFAULT 0 CHECK (vydano >= 0),
    potreba_do  date,
    stav        text NOT NULL DEFAULT 'aktivni' CHECK (stav IN ('aktivni', 'vydano', 'zruseno')),
    kdo         text NOT NULL,
    kdy         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX rezervace_karta ON rezervace (karta_id, sklad_id) WHERE stav = 'aktivni';

-- Každý pohyb materiálu je záznam v kusech (+ přírůstek, − úbytek); stav skladu = jejich součet.
CREATE TABLE pohyb (
    id                bigserial PRIMARY KEY,
    karta_id          integer NOT NULL REFERENCES skladova_karta,
    sklad_id          integer NOT NULL REFERENCES sklad,
    druh              text NOT NULL CHECK (druh IN ('pocatek', 'prijem', 'vydej', 'prevod', 'inventura', 'vraceni')),
    kusy              numeric(12,3) NOT NULL CHECK (kusy <> 0),
    nakupni_mnozstvi  numeric(12,3),
    nakupni_mj        text,
    ks_na_mj          numeric(12,3),
    cena_ks           numeric(14,4) NOT NULL DEFAULT 0 CHECK (cena_ks >= 0),   -- nákupní cena v měně skladu
    mena              text NOT NULL,
    kurz              numeric(12,4) NOT NULL DEFAULT 1,                       -- ČNB ke dni nákupu (EUR)
    cena_ks_czk       numeric(14,4) NOT NULL DEFAULT 0,
    datum             date NOT NULL DEFAULT current_date,
    zakazka_id        integer REFERENCES zakazka,
    rezervace_id      integer REFERENCES rezervace,
    prevod_id         bigint,                                                -- párový pohyb převodu
    doklad            text NOT NULL DEFAULT '',
    dodavatel         text NOT NULL DEFAULT '',
    poznamka          text NOT NULL DEFAULT '',
    kdo               text NOT NULL,
    kdy               timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX pohyb_karta ON pohyb (karta_id, sklad_id);
CREATE INDEX pohyb_zakazka ON pohyb (zakazka_id) WHERE zakazka_id IS NOT NULL;
