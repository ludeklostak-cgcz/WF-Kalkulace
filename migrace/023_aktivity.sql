-- Úkoly a události (Luděk 11. 12. 2026): úkoly s řešitelem a termínem, události v kalendáři (schůzka, zaměření,
-- telefonát…), vazba na firmu, osobu, poptávku a zakázku, připomenutí (e-mail / SMS – odesílání přijde s napojením
-- Microsoft 365 a modulem SMS), místo pro synchronizaci s kalendářem Outlooku.

INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi) VALUES
    ('typ_udalosti', 'schuzka', 'Schůzka', 1),
    ('typ_udalosti', 'zamereni', 'Zaměření', 2),
    ('typ_udalosti', 'telefonat', 'Telefonát', 3),
    ('typ_udalosti', 'prezentace', 'Prezentace / showroom', 4),
    ('typ_udalosti', 'montaz', 'Montáž', 5),
    ('typ_udalosti', 'predani', 'Předání', 6),
    ('typ_udalosti', 'jine', 'Jiné', 7);

CREATE TABLE aktivita (
    id                serial PRIMARY KEY,
    druh              text NOT NULL CHECK (druh IN ('ukol', 'udalost')),
    typ_id            integer REFERENCES ciselnik_hodnota,          -- typ události
    nazev             text NOT NULL,
    popis             text NOT NULL DEFAULT '',
    zacatek           timestamptz,                                  -- událost: začátek; úkol: termín
    konec             timestamptz,
    cely_den          boolean NOT NULL DEFAULT false,
    misto             text NOT NULL DEFAULT '',
    priorita          text NOT NULL DEFAULT 'normalni' CHECK (priorita IN ('nizka', 'normalni', 'vysoka')),
    resitel           text NOT NULL,                                -- e-mail uživatele
    ucastnici         text[] NOT NULL DEFAULT '{}',                 -- další uživatelé (e-maily)
    stav              text NOT NULL DEFAULT 'otevreno' CHECK (stav IN ('otevreno', 'hotovo', 'zruseno')),
    vysledek          text NOT NULL DEFAULT '',
    hotovo_kdy        timestamptz,
    hotovo_kdo        text,
    firma_id          integer REFERENCES zakaznik ON DELETE SET NULL,
    osoba_id          integer REFERENCES osoba ON DELETE SET NULL,
    poptavka_id       integer REFERENCES poptavka ON DELETE SET NULL,
    zakazka_id        integer REFERENCES zakazka ON DELETE SET NULL,
    pripomenout_min   integer CHECK (pripomenout_min >= 0),         -- minut předem; NULL = bez připomenutí
    pripomenout_kanaly text[] NOT NULL DEFAULT '{}',                -- 'email', 'sms'
    pripomenuto       timestamptz,
    outlook_id        text,                                         -- synchronizace s Outlookem (později)
    vytvoril          text NOT NULL,
    vytvoreno         timestamptz NOT NULL DEFAULT now(),
    zmeneno           timestamptz NOT NULL DEFAULT now(),
    CHECK (konec IS NULL OR zacatek IS NULL OR konec >= zacatek),
    CHECK (druh = 'ukol' OR zacatek IS NOT NULL)
);
CREATE INDEX aktivita_resitel ON aktivita (resitel, stav, zacatek);
CREATE INDEX aktivita_zacatek ON aktivita (zacatek) WHERE stav <> 'zruseno';
CREATE INDEX aktivita_firma ON aktivita (firma_id);
CREATE INDEX aktivita_poptavka ON aktivita (poptavka_id);
CREATE INDEX aktivita_zakazka ON aktivita (zakazka_id);

-- práva: modul aktivity (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, 'aktivity', a.akce, a.rozsah FROM unnest(ARRAY['obchodnik', 'technik', 'planovac']) r,
    (VALUES ('cteni', 'vse'), ('zapis', 'vse'), ('uprava', 'moje'), ('mazani', 'moje')) a(akce, rozsah)
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT r, 'aktivity', a.akce, a.rozsah FROM unnest(ARRAY['spravce_cen', 'vyroba', 'sklad']) r,
    (VALUES ('cteni', 'moje'), ('zapis', 'vse'), ('uprava', 'moje'), ('mazani', 'moje')) a(akce, rozsah)
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'ctenar', 'aktivity', 'cteni', 'vse' WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'ctenar')
ON CONFLICT DO NOTHING;
