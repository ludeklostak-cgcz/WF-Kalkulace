-- Úkoly a události (Luděk 11. 12. 2026, 17:41): vazba na libovolný záznam (modul + konkrétní záznam),
-- soukromá aktivita, ověřené místo konání z map (Google / Mapy.cz), popis jako formátovaný text (HTML).
CREATE TABLE aktivita_vazba (
    id          serial PRIMARY KEY,
    aktivita_id integer NOT NULL REFERENCES aktivita ON DELETE CASCADE,
    typ         text NOT NULL,             -- poptavka, kalkulace, zakazka, produkt, karta, objednavka, kampan, dodavatel, zdroj, cenik
    zaznam_id   text NOT NULL,             -- id / číslo záznamu
    nazev       text NOT NULL DEFAULT '',  -- popisek v okamžiku propojení
    UNIQUE (aktivita_id, typ, zaznam_id)
);
CREATE INDEX aktivita_vazba_zaznam ON aktivita_vazba (typ, zaznam_id);

INSERT INTO aktivita_vazba (aktivita_id, typ, zaznam_id, nazev)
SELECT a.id, 'poptavka', p.cislo, p.cislo FROM aktivita a JOIN poptavka p ON p.id = a.poptavka_id;
INSERT INTO aktivita_vazba (aktivita_id, typ, zaznam_id, nazev)
SELECT a.id, 'zakazka', z.cislo, z.cislo FROM aktivita a JOIN zakazka z ON z.id = a.zakazka_id;

ALTER TABLE aktivita
    ADD COLUMN soukroma boolean NOT NULL DEFAULT false,
    ADD COLUMN misto_lat double precision,
    ADD COLUMN misto_lon double precision,
    ADD COLUMN misto_typ text NOT NULL DEFAULT '',
    ADD COLUMN misto_zdroj text NOT NULL DEFAULT '';

-- přehled z widgetů: rozložení uživatele
ALTER TABLE uzivatel ADD COLUMN prehled jsonb;
