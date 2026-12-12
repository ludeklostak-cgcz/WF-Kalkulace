-- Přihlášení e-mailem a heslem pro uživatele bez Google účtu (Luděk 12. 12. 2026). Účet zakládá jen administrátor.
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS heslo_hash text;
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS heslo_nastaveno timestamptz;
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS neuspesne_pokusy integer NOT NULL DEFAULT 0;
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS zamceno_do timestamptz;

-- jednorázové odkazy: pozvánka (nastavení hesla) a obnova zapomenutého hesla; ukládá se jen SHA-256 tokenu
CREATE TABLE IF NOT EXISTS heslo_token (
    id          serial PRIMARY KEY,
    token_hash  text NOT NULL UNIQUE,
    email       text NOT NULL REFERENCES uzivatel ON DELETE CASCADE,
    ucel        text NOT NULL CHECK (ucel IN ('pozvanka', 'obnova')),
    plati_do    timestamptz NOT NULL,
    pouzito     timestamptz,
    vytvoril    text NOT NULL DEFAULT '',
    vytvoreno   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS heslo_token_email ON heslo_token (email);
