-- Chat s Claudem u poptávky: konverzace sdílená týmem, odpovědi Clauda s návrhy změn k potvrzení
CREATE TABLE chat_zprava (
    id              bigserial PRIMARY KEY,
    poptavka_id     integer NOT NULL REFERENCES poptavka(id) ON DELETE CASCADE,
    kalkulace_verze integer,                     -- verze kalkulace, nad kterou se psalo (kontext)
    role            text NOT NULL CHECK (role IN ('uzivatel', 'claude')),
    autor           text NOT NULL,
    text            text NOT NULL,
    navrhy          jsonb NOT NULL DEFAULT '[]', -- [{druh, …, popis, stav: navrzeno|provedeno|zamitnuto, kdo, kdy}]
    meta            jsonb,
    vytvoreno       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chat_zprava_poptavka ON chat_zprava (poptavka_id, id);
