-- Produkty a prodejní ceníky (Luděk 11. 12. 2026). Produkt = skladová karta (jedna karta): přepínač skladová /
-- neskladová (služba, montáž, doprava – bez stavu skladu), popisy, prodejní jednotka, nákupní a prodejní cena,
-- sazby DPH ČR / SR, další obrázky. Ceníky mají měnu, zemi DPH, platnost, kategorie a hladiny s pravidly
-- (sleva ze základní ceny, přirážka k nákupní ceně, pravidla po kategoriích, pevná cena položky).
-- Kalkulační ceník (Číselníky → Materiál, Práce) zůstává zvlášť.

ALTER TABLE skladova_karta
    ADD COLUMN skladova boolean NOT NULL DEFAULT true,
    ADD COLUMN prodejni boolean NOT NULL DEFAULT true,                  -- nabízí se v cenících
    ADD COLUMN popis_kratky text NOT NULL DEFAULT '',
    ADD COLUMN popis_dlouhy text NOT NULL DEFAULT '',
    ADD COLUMN prodejni_mj text NOT NULL DEFAULT 'ks',
    ADD COLUMN nakupni_cena numeric(14,4) CHECK (nakupni_cena >= 0),     -- Kč za prodejní jednotku (prázdné = průměr skladu)
    ADD COLUMN prodejni_cena numeric(14,2) CHECK (prodejni_cena >= 0),   -- základní cena bez DPH, Kč
    ADD COLUMN prodejni_cena_eur numeric(14,2) CHECK (prodejni_cena_eur >= 0),   -- prázdné = přepočet kurzem ČNB
    ADD COLUMN dph_cz numeric(4,1) NOT NULL DEFAULT 21 CHECK (dph_cz IN (0, 12, 21)),
    ADD COLUMN dph_sk numeric(4,1) NOT NULL DEFAULT 23 CHECK (dph_sk IN (0, 5, 19, 23));

INSERT INTO ciselnik_hodnota (ciselnik, nazev, poradi)
SELECT 'kategorie_sortimentu', n, p FROM (VALUES ('Výrobky', 20), ('Služby', 21), ('Montáž', 22), ('Doprava', 23)) v(n, p)
WHERE NOT EXISTS (SELECT 1 FROM ciselnik_hodnota h WHERE h.ciselnik = 'kategorie_sortimentu' AND lower(h.nazev) = lower(n));

-- další obrázky produktu (hlavní obrázek zůstává v karta_obrazek)
CREATE TABLE karta_foto (
    id         serial PRIMARY KEY,
    karta_id   integer NOT NULL REFERENCES skladova_karta ON DELETE CASCADE,
    poradi     integer NOT NULL DEFAULT 0,
    mime       text NOT NULL,
    data       bytea NOT NULL,
    popis      text NOT NULL DEFAULT '',
    kdo        text,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE karta_foto ALTER COLUMN data SET STORAGE EXTERNAL;
CREATE INDEX karta_foto_karta ON karta_foto (karta_id, poradi);

-- prodejní ceníky
CREATE TABLE cenik_prodej (
    id            serial PRIMARY KEY,
    nazev         text NOT NULL,
    mena          text NOT NULL DEFAULT 'CZK' CHECK (mena IN ('CZK', 'EUR')),
    zeme_dph      text NOT NULL DEFAULT 'CZ' CHECK (zeme_dph IN ('CZ', 'SK')),
    platnost_od   date NOT NULL DEFAULT current_date,
    platnost_do   date,
    kategorie_ids integer[] NOT NULL DEFAULT '{}',                    -- prázdné = všechny kategorie
    popis         text NOT NULL DEFAULT '',
    poznamka_pdf  text NOT NULL DEFAULT '',                           -- text pod ceníkem v PDF (podmínky)
    aktivni       boolean NOT NULL DEFAULT true,
    vytvoril      text,
    vytvoreno     timestamptz NOT NULL DEFAULT now(),
    zmeneno       timestamptz NOT NULL DEFAULT now(),
    CHECK (platnost_do IS NULL OR platnost_do >= platnost_od)
);

CREATE TABLE cenik_hladina (
    id            serial PRIMARY KEY,
    cenik_id      integer NOT NULL REFERENCES cenik_prodej ON DELETE CASCADE,
    nazev         text NOT NULL,
    poradi        integer NOT NULL DEFAULT 0,
    zaklad        text NOT NULL DEFAULT 'prodej' CHECK (zaklad IN ('prodej', 'nakup')),
    procento      numeric(6,2) NOT NULL DEFAULT 0,                    -- prodej: sleva %, nákup: přirážka %
    zaokrouhleni  numeric(8,2) NOT NULL DEFAULT 0.01 CHECK (zaokrouhleni > 0),
    UNIQUE (cenik_id, nazev)
);

CREATE TABLE cenik_pravidlo (                                         -- pravidlo hladiny pro kategorii
    hladina_id    integer NOT NULL REFERENCES cenik_hladina ON DELETE CASCADE,
    kategorie_id  integer NOT NULL REFERENCES ciselnik_hodnota,
    zaklad        text NOT NULL CHECK (zaklad IN ('prodej', 'nakup')),
    procento      numeric(6,2) NOT NULL,
    PRIMARY KEY (hladina_id, kategorie_id)
);

CREATE TABLE cenik_pevna_cena (                                       -- ruční cena položky v hladině
    hladina_id    integer NOT NULL REFERENCES cenik_hladina ON DELETE CASCADE,
    karta_id      integer NOT NULL REFERENCES skladova_karta ON DELETE CASCADE,
    cena          numeric(14,2) NOT NULL CHECK (cena >= 0),
    PRIMARY KEY (hladina_id, karta_id)
);

-- firma → cenová hladina (B2B prodej)
ALTER TABLE zakaznik ADD COLUMN cenik_hladina_id integer REFERENCES cenik_hladina ON DELETE SET NULL;

-- práva: modul produkty (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, 'produkty', 'cteni', 'vse' FROM unnest(ARRAY['obchodnik', 'technik', 'sklad', 'ctenar']) r
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT 'spravce_cen', 'produkty', a, 'vse' FROM unnest(ARRAY['cteni', 'zapis', 'uprava', 'mazani']) a
WHERE EXISTS (SELECT 1 FROM role WHERE kod = 'spravce_cen')
ON CONFLICT DO NOTHING;
