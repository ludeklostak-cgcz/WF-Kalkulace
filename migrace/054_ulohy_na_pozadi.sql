-- Úlohy na pozadí (dlouhé akce s Claudem, překlady, přesun na Disk): uživatel pracuje dál, v liště se točí hodiny
-- a po dokončení dostane odkaz na výsledek (převzato ze Stavby-legal).
CREATE TABLE IF NOT EXISTS uloha_pozadi (
    id serial PRIMARY KEY,
    druh text NOT NULL,
    popis text NOT NULL,
    stav text NOT NULL DEFAULT 'bezi' CHECK (stav IN ('bezi', 'hotovo', 'chyba')),
    url text,
    zprava text NOT NULL DEFAULT '',
    kdo text NOT NULL,
    zacatek timestamptz NOT NULL DEFAULT now(),
    konec timestamptz,
    videno boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS uloha_pozadi_kdo ON uloha_pozadi (kdo, videno, zacatek DESC);
