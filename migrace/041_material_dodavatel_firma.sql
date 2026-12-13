-- Dodavatel materiálu v číselníku = odkaz na kartu firmy (nepovinný). Text „dodavatel“ zůstává (import z tabulky,
-- historie); u propojené položky nese název firmy.
ALTER TABLE material ADD COLUMN dodavatel_firma_id integer REFERENCES zakaznik(id);
CREATE INDEX material_dodavatel_firma ON material (dodavatel_firma_id) WHERE do_verze IS NULL;

-- propojení podle názvu: firma se stejným názvem (jediná), jinak nákupní profil dodavatele se stejným názvem
WITH shoda AS (
    SELECT lower(trim(nazev)) AS jm, min(id) AS fid FROM zakaznik
    WHERE smazano IS NULL AND trim(nazev) <> '' GROUP BY lower(trim(nazev)) HAVING count(*) = 1
    UNION
    SELECT lower(trim(d.nazev)), min(d.firma_id) FROM dodavatel d
    WHERE d.firma_id IS NOT NULL AND trim(d.nazev) <> '' GROUP BY lower(trim(d.nazev)) HAVING count(DISTINCT d.firma_id) = 1
), jedna AS (
    SELECT jm, min(fid) AS fid FROM shoda GROUP BY jm HAVING count(DISTINCT fid) = 1
)
UPDATE material m SET dodavatel_firma_id = j.fid
FROM jedna j WHERE lower(trim(m.dodavatel)) = j.jm AND trim(m.dodavatel) <> '';

-- propojené firmy dostanou vztah Dodavatel
INSERT INTO firma_vztah (firma_id, vztah_id)
SELECT DISTINCT m.dodavatel_firma_id, h.id FROM material m, ciselnik_hodnota h
WHERE m.dodavatel_firma_id IS NOT NULL AND m.do_verze IS NULL AND h.ciselnik = 'vztah_firmy' AND h.kod = 'dodavatel'
ON CONFLICT DO NOTHING;
