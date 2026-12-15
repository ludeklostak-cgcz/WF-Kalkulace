-- CRIBIS Connected: historie lustrací firem (výsledek, surové XML pro dohledání, chyby).
CREATE TABLE IF NOT EXISTS cribis_lustrace (
    id serial PRIMARY KEY,
    zakaznik_id int NOT NULL REFERENCES zakaznik(id) ON DELETE CASCADE,
    ico text NOT NULL DEFAULT '',
    kdy timestamptz NOT NULL DEFAULT now(),
    kdo text NOT NULL,
    automaticky boolean NOT NULL DEFAULT false,
    stav text NOT NULL CHECK (stav IN ('ok', 'nenalezeno', 'chyba')),
    index10 int,
    rating text NOT NULL DEFAULT '',
    riziko text NOT NULL DEFAULT '',
    vysledek jsonb,
    xml text,
    chyba text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS cribis_lustrace_firma ON cribis_lustrace (zakaznik_id, id DESC);
