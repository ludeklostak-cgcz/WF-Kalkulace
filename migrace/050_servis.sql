-- Reklamace a servis (Luděk 13. 12. 2026): reklamace RK-RR-NNNN (zákonná lhůta 30 dní u spotřebitele, potvrzení
-- o přijetí a vyřízení) a servisní zásahy SV-RR-NNNN (záruční / pozáruční / údržba). Řešitel, četa (portál),
-- termín v kalendáři, fotky, náklady (vyhodnocení zakázky).

CREATE TABLE IF NOT EXISTS servis_rada (druh text NOT NULL, rok integer NOT NULL, posledni integer NOT NULL,
                                        PRIMARY KEY (druh, rok));

CREATE TABLE IF NOT EXISTS servisni_pripad (
    id               serial PRIMARY KEY,
    cislo            text NOT NULL UNIQUE,
    druh             text NOT NULL CHECK (druh IN ('reklamace', 'servis')),
    stav             text NOT NULL DEFAULT 'prijato' CHECK (stav IN
                     ('prijato', 'posouzeni', 'v_reseni', 'vyrizeno', 'zamitnuto', 'zruseno')),
    firma_id         integer NOT NULL REFERENCES zakaznik,
    zakazka_id       integer REFERENCES zakazka ON DELETE SET NULL,
    kontakt_jmeno    text NOT NULL DEFAULT '',
    kontakt_telefon  text NOT NULL DEFAULT '',
    kontakt_email    text NOT NULL DEFAULT '',
    nazev            text NOT NULL,                              -- předmět (co je reklamováno / co se servisuje)
    popis            text NOT NULL DEFAULT '',                   -- popis vady / požadavku
    misto            text NOT NULL DEFAULT '',
    prijato          date NOT NULL DEFAULT current_date,         -- den uplatnění reklamace / nahlášení
    zpusob_uplatneni text NOT NULL DEFAULT '',                   -- e-mail, telefon, osobně, dopis…
    pozadavek        text NOT NULL DEFAULT '',                   -- reklamace: požadovaný způsob vyřízení
    spotrebitel      boolean NOT NULL DEFAULT false,             -- reklamace: zákonná lhůta 30 dní
    lhuta            date,                                       -- do kdy vyřídit
    zaruka_do        date,                                       -- konec záruky (předání + 24 měsíců)
    typ              text NOT NULL DEFAULT 'zarucni' CHECK (typ IN ('zarucni', 'pozarucni', 'udrzba', 'jine')),
    placeny          boolean NOT NULL DEFAULT false,             -- servis hrazený klientem
    cena             numeric(12,2),                              -- cena pro klienta bez DPH (placený servis)
    naklady          numeric(12,2),                              -- vlastní náklady (materiál, práce, četa) – Kč
    mena             text NOT NULL DEFAULT 'CZK' CHECK (mena IN ('CZK', 'EUR')),
    resitel          text,                                       -- uživatel (e-mail)
    ceta_id          integer REFERENCES zdroj,                   -- četa, která zásah dělá (portál)
    termin           date,                                       -- naplánovaný zásah
    uznano           boolean,                                    -- reklamace uznána / neuznána
    zpusob_vyrizeni  text NOT NULL DEFAULT '' CHECK (zpusob_vyrizeni IN
                     ('', 'oprava', 'vymena', 'sleva', 'odstoupeni', 'zamitnuto', 'provedeno', 'jine')),
    vyrizeni         text NOT NULL DEFAULT '',                   -- popis vyřízení (do potvrzení klientovi)
    vyrizeno         date,
    hlaseni          text NOT NULL DEFAULT '',                   -- zpráva čety ze zásahu
    aktivita_id      integer REFERENCES aktivita ON DELETE SET NULL,
    vytvoril         text NOT NULL,
    vytvoreno        timestamptz NOT NULL DEFAULT now(),
    zmeneno          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS servisni_pripad_firma ON servisni_pripad (firma_id);
CREATE INDEX IF NOT EXISTS servisni_pripad_zakazka ON servisni_pripad (zakazka_id);
CREATE INDEX IF NOT EXISTS servisni_pripad_ceta ON servisni_pripad (ceta_id);

CREATE TABLE IF NOT EXISTS servis_udalost (
    id         serial PRIMARY KEY,
    pripad_id  integer NOT NULL REFERENCES servisni_pripad ON DELETE CASCADE,
    kdy        timestamptz NOT NULL DEFAULT now(),
    kdo        text NOT NULL,
    text       text NOT NULL
);
CREATE INDEX IF NOT EXISTS servis_udalost_p ON servis_udalost (pripad_id, id);

CREATE TABLE IF NOT EXISTS servis_foto (
    id         serial PRIMARY KEY,
    pripad_id  integer NOT NULL REFERENCES servisni_pripad ON DELETE CASCADE,
    data       bytea NOT NULL,
    mime       text NOT NULL,
    nazev      text NOT NULL DEFAULT '',
    vytvoril   text NOT NULL,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS servis_foto_p ON servis_foto (pripad_id);

-- typ události v kalendáři
INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi)
SELECT 'typ_udalosti', 'servis', 'Servis / reklamace', 6
WHERE NOT EXISTS (SELECT 1 FROM ciselnik_hodnota WHERE ciselnik = 'typ_udalosti' AND kod = 'servis');

-- práva: moduly reklamace a servis (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, m, a, 'vse' FROM unnest(ARRAY['obchodnik', 'technik']) r, unnest(ARRAY['reklamace', 'servis']) m,
       unnest(ARRAY['cteni', 'zapis', 'uprava', 'mazani']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'planovac', m, a, 'vse' FROM unnest(ARRAY['reklamace', 'servis']) m, unnest(ARRAY['cteni', 'zapis', 'uprava']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'planovac')
UNION ALL
SELECT r, m, 'cteni', 'vse' FROM unnest(ARRAY['vyroba', 'ctenar']) r, unnest(ARRAY['reklamace', 'servis']) m
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
ON CONFLICT DO NOTHING;
