-- Skladová karta v záložkách (Luděk 10. 12. 2026): kategorie sortimentu jako číselník (přidávání tlačítkem + přímo
-- z formuláře), váhy kusu a nákupní jednotky, odkaz na produkt u dodavatele, obrázek produktu, typy výrobků jako
-- klíče (ikony), u dodavatele obchodní zástupce a web.

-- obecné číselníky „filtrovacích“ hodnot (kategorie apod.), společné pro všechna střediska
CREATE TABLE ciselnik_hodnota (
    id         serial PRIMARY KEY,
    ciselnik   text NOT NULL,                 -- např. kategorie_sortimentu
    nazev      text NOT NULL,
    poradi     integer NOT NULL DEFAULT 0,
    aktivni    boolean NOT NULL DEFAULT true,
    vytvoril   text,
    vytvoreno  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ciselnik_hodnota_nazev ON ciselnik_hodnota (ciselnik, lower(nazev));

INSERT INTO ciselnik_hodnota (ciselnik, nazev, poradi) VALUES
    ('kategorie_sortimentu', 'Dřevo', 1),
    ('kategorie_sortimentu', 'Stavební materiál', 2),
    ('kategorie_sortimentu', 'Spojovací materiál', 3),
    ('kategorie_sortimentu', 'Obalový materiál', 4),
    ('kategorie_sortimentu', 'Nátěry', 5),
    ('kategorie_sortimentu', 'Spotřební materiál', 6),
    ('kategorie_sortimentu', 'Nástroje', 7);
-- dosavadní volné texty „druh sortimentu“ z karet
INSERT INTO ciselnik_hodnota (ciselnik, nazev, poradi)
SELECT DISTINCT ON (lower(trim(druh))) 'kategorie_sortimentu', trim(druh), 100 FROM skladova_karta
WHERE trim(druh) <> '' AND NOT EXISTS (SELECT 1 FROM ciselnik_hodnota h WHERE h.ciselnik = 'kategorie_sortimentu'
                                       AND lower(h.nazev) = lower(trim(skladova_karta.druh)))
ORDER BY lower(trim(druh)), trim(druh);

ALTER TABLE skladova_karta ADD COLUMN kategorie_id integer REFERENCES ciselnik_hodnota;
UPDATE skladova_karta k SET kategorie_id = h.id FROM ciselnik_hodnota h
WHERE h.ciselnik = 'kategorie_sortimentu' AND lower(h.nazev) = lower(trim(k.druh));

ALTER TABLE skladova_karta ADD COLUMN vaha_ks_kg numeric(10,3) CHECK (vaha_ks_kg >= 0);
ALTER TABLE skladova_karta ADD COLUMN vaha_mj_kg numeric(10,3) CHECK (vaha_mj_kg >= 0);   -- např. paleta brutto
ALTER TABLE skladova_karta ADD COLUMN url_produktu text NOT NULL DEFAULT '';

-- typy výrobků jako klíče výrobků (ikony), ne volný text
UPDATE skladova_karta SET typy_vyrobku = coalesce((
    SELECT array_agg(DISTINCT m.klic) FROM unnest(typy_vyrobku) t
    JOIN (VALUES ('krov', 'krov'), ('krovy', 'krov'), ('pergola', 'pergola'), ('pergoly', 'pergola'),
                 ('carport', 'carport'), ('carporty', 'carport'), ('schodiště', 'schodiste'), ('schodiste', 'schodiste'),
                 ('dveře', 'dvere'), ('dvere', 'dvere'), ('stoly', 'stoly'), ('stůl', 'stoly'), ('stoly a lavice', 'stoly'),
                 ('lavice', 'stoly'), ('postele', 'postele'), ('postel', 'postele'), ('akustika', 'akustika'),
                 ('akustické stěny', 'akustika')) AS m(text, klic) ON lower(trim(t)) = m.text), '{}');

CREATE TABLE karta_obrazek (
    karta_id   integer PRIMARY KEY REFERENCES skladova_karta ON DELETE CASCADE,
    mime       text NOT NULL,
    data       bytea NOT NULL,
    kdo        text,
    zmeneno    timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE dodavatel ADD COLUMN web text NOT NULL DEFAULT '';
ALTER TABLE dodavatel ADD COLUMN zastupce text NOT NULL DEFAULT '';            -- obchodní zástupce
ALTER TABLE dodavatel ADD COLUMN zastupce_telefon text NOT NULL DEFAULT '';
ALTER TABLE dodavatel ADD COLUMN zastupce_email text NOT NULL DEFAULT '';
