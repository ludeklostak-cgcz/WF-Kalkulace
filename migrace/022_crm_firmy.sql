-- CRM (Luděk 11. 12. 2026): jeden seznam FIREM místo zákazníků a dodavatelů. Firma = stávající tabulka zakaznik
-- (typ osoba / firma), vztahy z číselníku (zákazník, dodavatel, B2B partner, konkurence…), osoby u více firem,
-- více adres, kredit a platební podmínky, místo pro lustraci CRIBIS. Dodavatel = nákupní profil firmy (1 : 1).

-- číselníky: systémové hodnoty mají kód, aby se na ně dala navázat logika
ALTER TABLE ciselnik_hodnota ADD COLUMN kod text;
CREATE UNIQUE INDEX ciselnik_hodnota_kod ON ciselnik_hodnota (ciselnik, kod) WHERE kod IS NOT NULL;

INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi) VALUES
    ('vztah_firmy', 'zakaznik', 'Zákazník', 1),
    ('vztah_firmy', 'dodavatel', 'Dodavatel', 2),
    ('vztah_firmy', 'b2b', 'B2B partner', 3),
    ('vztah_firmy', 'projektant', 'Projektant / architekt', 4),
    ('vztah_firmy', 'subdodavatel', 'Subdodavatel / montážní četa', 5),
    ('vztah_firmy', 'konkurence', 'Konkurence', 6),
    ('druh_adresy', 'sidlo', 'Sídlo', 1),
    ('druh_adresy', 'fakturacni', 'Fakturační', 2),
    ('druh_adresy', 'dorucovaci', 'Doručovací', 3),
    ('druh_adresy', 'provozovna', 'Provozovna', 4),
    ('druh_adresy', 'kancelar', 'Kancelář', 5),
    ('druh_adresy', 'sklad', 'Sklad', 6),
    ('druh_adresy', 'stavba', 'Stavba / realizace', 7),
    ('pravni_forma', 'sro', 's.r.o.', 1),
    ('pravni_forma', 'as', 'a.s.', 2),
    ('pravni_forma', 'osvc', 'Fyzická osoba podnikající (OSVČ)', 3),
    ('pravni_forma', 'fo', 'Fyzická osoba nepodnikající', 4),
    ('pravni_forma', 'vos', 'v.o.s.', 5),
    ('pravni_forma', 'ks', 'k.s.', 6),
    ('pravni_forma', 'druzstvo', 'Družstvo', 7),
    ('pravni_forma', 'spolek', 'Spolek / nadace', 8),
    ('pravni_forma', 'verejna', 'Obec / příspěvková organizace', 9),
    ('forma_uhrady', 'prevod', 'Převodem', 1),
    ('forma_uhrady', 'zaloha', 'Zálohová faktura', 2),
    ('forma_uhrady', 'hotove', 'Hotově', 3),
    ('forma_uhrady', 'karta', 'Kartou', 4),
    ('forma_uhrady', 'dobirka', 'Dobírka', 5);

-- firma: základní údaje
ALTER TABLE zakaznik
    ADD COLUMN pravni_forma_id integer REFERENCES ciselnik_hodnota,
    ADD COLUMN datum_zalozeni date,
    ADD COLUMN datova_schranka text NOT NULL DEFAULT '',
    ADD COLUMN cislo_uctu text NOT NULL DEFAULT '',
    ADD COLUMN iban text NOT NULL DEFAULT '',
    ADD COLUMN web text NOT NULL DEFAULT '',
    ADD COLUMN vlastnik text,                                       -- e-mail obchodníka (správce firmy)
    ADD COLUMN aktivni boolean NOT NULL DEFAULT true,
    ADD COLUMN zmeneno timestamptz NOT NULL DEFAULT now(),
    -- kredit a platební podmínky
    ADD COLUMN uverovy_limit numeric(14,2) CHECK (uverovy_limit >= 0),
    ADD COLUMN limit_mena text NOT NULL DEFAULT 'CZK' CHECK (limit_mena IN ('CZK', 'EUR')),
    ADD COLUMN splatnost_dni integer CHECK (splatnost_dni BETWEEN 0 AND 365),
    ADD COLUMN forma_uhrady_id integer REFERENCES ciselnik_hodnota,
    ADD COLUMN zaloha_procent numeric(5,2) CHECK (zaloha_procent BETWEEN 0 AND 100),
    ADD COLUMN kredit_blokace boolean NOT NULL DEFAULT false,
    ADD COLUMN kredit_poznamka text NOT NULL DEFAULT '',
    ADD COLUMN cenova_hladina text NOT NULL DEFAULT '',              -- B2B ceník (připravuje se)
    ADD COLUMN sleva_procent numeric(5,2) CHECK (sleva_procent BETWEEN 0 AND 100),
    -- lustrace CRIBIS (napojení API později)
    ADD COLUMN cribis_index text NOT NULL DEFAULT '',
    ADD COLUMN cribis_rating text NOT NULL DEFAULT '',
    ADD COLUMN cribis_riziko text NOT NULL DEFAULT '' CHECK (cribis_riziko IN ('', 'nizke', 'stredni', 'vysoke')),
    ADD COLUMN cribis_overeno timestamptz,
    ADD COLUMN cribis_poznamka text NOT NULL DEFAULT '';

-- vztahy firmy (vícenásobný výběr)
CREATE TABLE firma_vztah (
    firma_id   integer NOT NULL REFERENCES zakaznik ON DELETE CASCADE,
    vztah_id   integer NOT NULL REFERENCES ciselnik_hodnota,
    PRIMARY KEY (firma_id, vztah_id)
);
INSERT INTO firma_vztah (firma_id, vztah_id)
SELECT z.id, h.id FROM zakaznik z, ciselnik_hodnota h WHERE h.ciselnik = 'vztah_firmy' AND h.kod = 'zakaznik';

-- adresy
CREATE TABLE firma_adresa (
    id         serial PRIMARY KEY,
    firma_id   integer NOT NULL REFERENCES zakaznik ON DELETE CASCADE,
    druh_id    integer NOT NULL REFERENCES ciselnik_hodnota,
    nazev      text NOT NULL DEFAULT '',                -- např. „Provozovna Rýmařov“
    ulice      text NOT NULL DEFAULT '',
    mesto      text NOT NULL DEFAULT '',
    psc        text NOT NULL DEFAULT '',
    zeme       text NOT NULL DEFAULT 'CZ',
    poznamka   text NOT NULL DEFAULT '',
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX firma_adresa_firma ON firma_adresa (firma_id);
INSERT INTO firma_adresa (firma_id, druh_id, ulice)
SELECT z.id, h.id, z.adresa FROM zakaznik z, ciselnik_hodnota h
WHERE h.ciselnik = 'druh_adresy' AND h.kod = 'sidlo' AND trim(z.adresa) <> '';

-- osoby: jedna karta osoby, vazby na firmy (tabulka kontakt = vazba osoba ↔ firma s funkcí a pracovním spojením)
CREATE TABLE osoba (
    id          serial PRIMARY KEY,
    jmeno       text NOT NULL,                          -- „Příjmení Jméno“ jako v Raynetu
    titul       text NOT NULL DEFAULT '',
    email       text CHECK (email = lower(email)),      -- osobní / hlavní
    telefon     text NOT NULL DEFAULT '',
    telefon2    text NOT NULL DEFAULT '',
    poznamka    text NOT NULL DEFAULT '',
    raynet_id   integer,
    aktivni     boolean NOT NULL DEFAULT true,
    vytvoreno   timestamptz NOT NULL DEFAULT now(),
    vytvoril    text
);
CREATE INDEX osoba_email ON osoba (email);
ALTER TABLE kontakt ADD COLUMN osoba_id integer REFERENCES osoba;
ALTER TABLE kontakt ADD COLUMN hlavni boolean NOT NULL DEFAULT false;
ALTER TABLE kontakt ADD COLUMN poznamka text NOT NULL DEFAULT '';

DO $$
DECLARE k record; oid integer;
BEGIN
    FOR k IN SELECT * FROM kontakt ORDER BY id LOOP
        oid := NULL;
        IF k.email IS NOT NULL THEN
            SELECT o.id INTO oid FROM osoba o WHERE o.email = k.email ORDER BY o.id LIMIT 1;
        END IF;
        IF oid IS NULL THEN
            INSERT INTO osoba (jmeno, email, telefon, raynet_id, vytvoreno)
            VALUES (k.jmeno, k.email, k.telefon, k.raynet_id, k.vytvoreno) RETURNING id INTO oid;
        END IF;
        UPDATE kontakt SET osoba_id = oid WHERE id = k.id;
    END LOOP;
END $$;
ALTER TABLE kontakt ALTER COLUMN osoba_id SET NOT NULL;
CREATE INDEX kontakt_osoba ON kontakt (osoba_id);
-- první kontakt firmy je hlavní
UPDATE kontakt SET hlavni = true WHERE id IN (SELECT min(id) FROM kontakt GROUP BY zakaznik_id);

-- dodavatelé → firmy (sloučení podle IČO, ostatní se založí)
ALTER TABLE dodavatel ADD COLUMN firma_id integer UNIQUE REFERENCES zakaznik;
DO $$
DECLARE d record; fid integer; vztah integer;
BEGIN
    SELECT id INTO vztah FROM ciselnik_hodnota WHERE ciselnik = 'vztah_firmy' AND kod = 'dodavatel';
    FOR d IN SELECT * FROM dodavatel ORDER BY id LOOP
        fid := NULL;
        IF d.ico ~ '^\d{8}$' THEN
            SELECT z.id INTO fid FROM zakaznik z WHERE z.ico = d.ico AND NOT EXISTS
                (SELECT 1 FROM dodavatel x WHERE x.firma_id = z.id);
        END IF;
        IF fid IS NULL THEN
            INSERT INTO zakaznik (typ, nazev, ico, email, telefon, web, poznamka, aktivni, vytvoril)
            VALUES ('firma', d.nazev, CASE WHEN d.ico ~ '^\d{8}$' AND NOT EXISTS (SELECT 1 FROM zakaznik z WHERE z.ico = d.ico)
                                          THEN d.ico END,
                    nullif(lower(trim(d.email)), ''), d.telefon, d.web, d.poznamka, d.aktivni, 'migrace')
            RETURNING id INTO fid;
        END IF;
        UPDATE dodavatel SET firma_id = fid WHERE id = d.id;
        INSERT INTO firma_vztah (firma_id, vztah_id) VALUES (fid, vztah) ON CONFLICT DO NOTHING;
    END LOOP;
END $$;
-- dodavatel založený jen kvůli nákupu není zákazník (vztah zákazník dostaly jen firmy, které existovaly předtím)
DELETE FROM firma_vztah fv USING zakaznik z, ciselnik_hodnota h
WHERE fv.firma_id = z.id AND z.vytvoril = 'migrace' AND fv.vztah_id = h.id AND h.kod = 'zakaznik';

-- název a IČO dodavatele drží firma
CREATE OR REPLACE FUNCTION firma_do_dodavatele() RETURNS trigger AS $$
BEGIN
    UPDATE dodavatel SET nazev = NEW.nazev, ico = coalesce(NEW.ico, ''), zmeneno = now()
    WHERE firma_id = NEW.id AND (nazev IS DISTINCT FROM NEW.nazev OR ico IS DISTINCT FROM coalesce(NEW.ico, ''));
    UPDATE skladova_karta k SET dodavatel = NEW.nazev FROM dodavatel d
    WHERE k.dodavatel_id = d.id AND d.firma_id = NEW.id AND k.dodavatel IS DISTINCT FROM NEW.nazev;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER firma_do_dodavatele AFTER UPDATE OF nazev, ico ON zakaznik
    FOR EACH ROW EXECUTE FUNCTION firma_do_dodavatele();
DROP INDEX IF EXISTS dodavatel_nazev;

-- kontakt vložený bez osoby (starší cesty, import) dostane osobu automaticky: podle e-mailu, jinak novou
CREATE OR REPLACE FUNCTION kontakt_osoba() RETURNS trigger AS $$
BEGIN
    IF NEW.osoba_id IS NULL THEN
        IF NEW.email IS NOT NULL THEN
            SELECT id INTO NEW.osoba_id FROM osoba WHERE email = NEW.email ORDER BY id LIMIT 1;
        END IF;
        IF NEW.osoba_id IS NULL THEN
            INSERT INTO osoba (jmeno, email, telefon, raynet_id) VALUES (NEW.jmeno, NEW.email, NEW.telefon, NEW.raynet_id)
            RETURNING id INTO NEW.osoba_id;
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER kontakt_osoba BEFORE INSERT ON kontakt FOR EACH ROW EXECUTE FUNCTION kontakt_osoba();

-- jméno osoby drží osoba (vazby kontakt nesou jméno kvůli starším dotazům)
CREATE OR REPLACE FUNCTION osoba_do_kontaktu() RETURNS trigger AS $$
BEGIN
    UPDATE kontakt SET jmeno = NEW.jmeno WHERE osoba_id = NEW.id AND jmeno IS DISTINCT FROM NEW.jmeno;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER osoba_do_kontaktu AFTER UPDATE OF jmeno ON osoba FOR EACH ROW EXECUTE FUNCTION osoba_do_kontaktu();

-- dokumenty firmy
ALTER TABLE priloha ADD COLUMN firma_id integer REFERENCES zakaznik ON DELETE CASCADE;
CREATE INDEX priloha_firma ON priloha (firma_id, vytvoreno) WHERE smazano IS NULL AND firma_id IS NOT NULL;
ALTER TABLE priloha DROP CONSTRAINT IF EXISTS priloha_druh_check;
ALTER TABLE priloha ADD CONSTRAINT priloha_druh_check
    CHECK (druh IN ('vykres', 'statika', 'foto', 'zamereni', 'email', 'nabidka', 'jine', 'smlouva', 'vypis', 'doklad'));
