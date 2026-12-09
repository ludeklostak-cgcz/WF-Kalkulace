-- Claude: návrhy z e-mailu a z příloh čekající na potvrzení.

CREATE TABLE ai_navrh (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    druh        text NOT NULL CHECK (druh IN ('email', 'prilohy')),
    poptavka_id integer REFERENCES poptavka ON DELETE CASCADE,
    vstup       jsonb NOT NULL,          -- text e-mailu, názvy souborů, poznámka
    vysledek    jsonb NOT NULL,          -- odpověď Claude (zákazník, poptávka, parametry, chybí, shrnutí) + model a tokeny
    autor       text NOT NULL,
    vytvoreno   timestamptz NOT NULL DEFAULT now(),
    pouzito     timestamptz
);
CREATE INDEX ai_navrh_poptavka ON ai_navrh (poptavka_id);
