-- 1.18.1: hotové PDF / Word nabídky (mezipaměť) – stejná nabídka se nepřevádí znovu, dokud se nezmění.
CREATE TABLE IF NOT EXISTS nabidka_soubor (
    nabidka_id integer NOT NULL REFERENCES nabidka(id) ON DELETE CASCADE,
    format text NOT NULL,
    jazyk text NOT NULL DEFAULT 'cs',
    otisk text NOT NULL,
    obsah bytea NOT NULL,
    vytvoreno timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (nabidka_id, format, jazyk)
);
