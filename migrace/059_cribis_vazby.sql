-- 1.17.0: Diagram vazeb CRIBIS (CribisGetRelationsReport) – vazby společností na kartě firmy (Kredit a platby).
CREATE TABLE IF NOT EXISTS cribis_vazby (
    id serial PRIMARY KEY,
    zakaznik_id integer NOT NULL REFERENCES zakaznik(id) ON DELETE CASCADE,
    ico text NOT NULL DEFAULT '',
    kdy timestamptz NOT NULL DEFAULT now(),
    kdo text NOT NULL DEFAULT '',
    hloubka integer NOT NULL DEFAULT 2,
    stav text NOT NULL CHECK (stav IN ('ok', 'nenalezeno', 'chyba')),
    vysledek jsonb,
    xml text,
    chyba text
);
CREATE INDEX IF NOT EXISTS cribis_vazby_firma ON cribis_vazby (zakaznik_id, id DESC);
