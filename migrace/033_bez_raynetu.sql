-- Konec Raynetu (Luděk 11. 12. 2026): kód obchodního případu OWF-RR-NNNN přiděluje aplikace (navazuje na Raynet),
-- vztahy firem pro převod z Raynetu, záznamy chatu z webu na kartě klienta.
CREATE TABLE op_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

INSERT INTO ciselnik_hodnota (ciselnik, kod, nazev, poradi)
SELECT 'vztah_firmy', v.kod, v.nazev, v.poradi FROM (VALUES ('interierovy_designer', 'Interiérový designer', 8),
    ('stavebni_firma', 'Stavební firma', 9)) v(kod, nazev, poradi)
WHERE NOT EXISTS (SELECT 1 FROM ciselnik_hodnota h WHERE h.ciselnik = 'vztah_firmy' AND h.kod = v.kod);

DELETE FROM pravidlo WHERE kod = 'nabidka_po_raynetu';

CREATE TABLE chat_web (
    id              serial PRIMARY KEY,
    web             text NOT NULL DEFAULT 'wf',                  -- web, odkud chat přišel
    ticket          text NOT NULL DEFAULT '',
    firma_id        integer REFERENCES zakaznik ON DELETE SET NULL,
    poptavka_id     integer REFERENCES poptavka ON DELETE SET NULL,
    aktivita_id     integer REFERENCES aktivita ON DELETE SET NULL,
    jmeno           text NOT NULL DEFAULT '',
    email           text NOT NULL DEFAULT '',
    telefon         text NOT NULL DEFAULT '',
    obec            text NOT NULL DEFAULT '',
    obor            text NOT NULL DEFAULT '',
    produkt         text,
    popis           text NOT NULL DEFAULT '',
    prubeh          text NOT NULL DEFAULT '',
    stranka         text NOT NULL DEFAULT '',
    zdroj_navstevy  text NOT NULL DEFAULT '',
    lokalita        text NOT NULL DEFAULT '',
    zarizeni        text NOT NULL DEFAULT '',
    id_konverzace   text NOT NULL DEFAULT '',
    prijato         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chat_web_firma ON chat_web (firma_id, prijato DESC);
CREATE UNIQUE INDEX chat_web_konverzace ON chat_web (web, id_konverzace) WHERE id_konverzace <> '';
