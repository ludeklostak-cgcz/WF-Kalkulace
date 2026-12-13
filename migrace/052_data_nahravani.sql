-- Data zakázek a modul Nahrát (Luděk 13. 12. 2026): soubory obchodních případů se nahrávají jen přes aplikaci
-- (po kusech 8 MB rovnou na Google Disk do podsložky případu) a otevírají jen přes aplikaci podle práv po podsložkách
-- (moduly práv data_podklady … data_zamereni). Uživatelé do sdíleného disku 007_WOOD_FORTE přímý přístup nemají.
CREATE TABLE IF NOT EXISTS nahravani (
    id          serial PRIMARY KEY,
    kdo         text NOT NULL,
    nazev       text NOT NULL,
    mime        text NOT NULL DEFAULT '',
    velikost    bigint NOT NULL,
    poptavka_id integer NOT NULL REFERENCES poptavka ON DELETE CASCADE,
    slozka      text NOT NULL,                              -- klíč podsložky (podklady, projekt, zamereni …)
    slozka_id   text NOT NULL,                              -- id podsložky na Disku
    popis       text NOT NULL DEFAULT '',
    relace      text,                                       -- adresa resumable relace Drive
    prijato     bigint NOT NULL DEFAULT 0,
    stav        text NOT NULL DEFAULT 'nahrava' CHECK (stav IN ('nahrava', 'hotovo', 'chyba')),
    zprava      text NOT NULL DEFAULT '',
    disk_id     text,
    priloha_id  uuid REFERENCES priloha ON DELETE SET NULL,
    zacatek     timestamptz NOT NULL DEFAULT now(),
    konec       timestamptz
);
CREATE INDEX IF NOT EXISTS nahravani_kdo ON nahravani (kdo, zacatek DESC);
CREATE INDEX IF NOT EXISTS nahravani_poptavka ON nahravani (poptavka_id, zacatek DESC);

-- příloha poptávky ví, do které podsložky na Disku patří (soubory z modulu Nahrát mohou být i velké CAD soubory)
ALTER TABLE priloha ADD COLUMN IF NOT EXISTS slozka text;
ALTER TABLE priloha DROP CONSTRAINT IF EXISTS priloha_zdroj_check;
ALTER TABLE priloha ADD CONSTRAINT priloha_zdroj_check
    CHECK (zdroj IN ('nahrano', 'email', 'prilohy_ai', 'nabidka', 'formular', 'data'));
ALTER TABLE priloha ALTER COLUMN velikost TYPE bigint;

-- nová role Projektant (projektová dokumentace a data ze zaměření)
INSERT INTO role (kod, nazev, popis, systemova, poradi)
VALUES ('projektant', 'Projektant', 'Projektová dokumentace a data ze zaměření zakázek (modul Data, Nahrát)', false, 9)
ON CONFLICT (kod) DO NOTHING;

-- výchozí práva k podsložkám dat (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT v.r, v.m, v.a, v.z FROM (VALUES
    ('obchodnik', 'data_podklady', 'cteni', 'vse'),
    ('obchodnik', 'data_podklady', 'zapis', 'vse'),
    ('obchodnik', 'data_projekt', 'cteni', 'vse'),
    ('obchodnik', 'data_projekt', 'zapis', 'vse'),
    ('obchodnik', 'data_nabidka', 'cteni', 'vse'),
    ('obchodnik', 'data_nabidka', 'zapis', 'vse'),
    ('obchodnik', 'data_smlouvy', 'cteni', 'vse'),
    ('obchodnik', 'data_smlouvy', 'zapis', 'vse'),
    ('obchodnik', 'data_montaz', 'cteni', 'vse'),
    ('obchodnik', 'data_montaz', 'zapis', 'vse'),
    ('obchodnik', 'data_servis', 'cteni', 'vse'),
    ('obchodnik', 'data_servis', 'zapis', 'vse'),
    ('obchodnik', 'data_zamereni', 'cteni', 'vse'),
    ('obchodnik', 'data_zamereni', 'zapis', 'vse'),
    ('technik', 'data_podklady', 'cteni', 'vse'),
    ('technik', 'data_podklady', 'zapis', 'vse'),
    ('technik', 'data_projekt', 'cteni', 'vse'),
    ('technik', 'data_projekt', 'zapis', 'vse'),
    ('technik', 'data_nabidka', 'cteni', 'vse'),
    ('technik', 'data_smlouvy', 'cteni', 'vse'),
    ('technik', 'data_montaz', 'cteni', 'vse'),
    ('technik', 'data_montaz', 'zapis', 'vse'),
    ('technik', 'data_servis', 'cteni', 'vse'),
    ('technik', 'data_servis', 'zapis', 'vse'),
    ('technik', 'data_zamereni', 'cteni', 'vse'),
    ('technik', 'data_zamereni', 'zapis', 'vse'),
    ('vyroba', 'data_projekt', 'cteni', 'vse'),
    ('vyroba', 'data_montaz', 'cteni', 'vse'),
    ('vyroba', 'data_montaz', 'zapis', 'vse'),
    ('vyroba', 'data_zamereni', 'cteni', 'vse'),
    ('planovac', 'data_projekt', 'cteni', 'vse'),
    ('planovac', 'data_smlouvy', 'cteni', 'vse'),
    ('planovac', 'data_montaz', 'cteni', 'vse'),
    ('planovac', 'data_montaz', 'zapis', 'vse'),
    ('planovac', 'data_servis', 'cteni', 'vse'),
    ('planovac', 'data_zamereni', 'cteni', 'vse'),
    ('ctenar', 'data_podklady', 'cteni', 'vse'),
    ('ctenar', 'data_projekt', 'cteni', 'vse'),
    ('ctenar', 'data_nabidka', 'cteni', 'vse'),
    ('ctenar', 'data_smlouvy', 'cteni', 'vse'),
    ('ctenar', 'data_montaz', 'cteni', 'vse'),
    ('ctenar', 'data_servis', 'cteni', 'vse'),
    ('ctenar', 'data_zamereni', 'cteni', 'vse'),
    ('projektant', 'data_projekt', 'cteni', 'vse'),
    ('projektant', 'data_projekt', 'zapis', 'vse'),
    ('projektant', 'data_projekt', 'mazani', 'vse'),
    ('projektant', 'data_zamereni', 'cteni', 'vse'),
    ('projektant', 'data_podklady', 'cteni', 'vse')
) AS v(r, m, a, z) WHERE EXISTS (SELECT 1 FROM role WHERE kod = v.r)
ON CONFLICT DO NOTHING;
