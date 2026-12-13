-- Národní prostředí: jazyk rozhraní za uživatele a slovník překladů (Správa → Překlady).
ALTER TABLE uzivatel ADD COLUMN jazyk text NOT NULL DEFAULT 'cs';
CREATE TABLE preklad (
    jazyk    text NOT NULL,
    zdroj    text NOT NULL,                    -- český text rozhraní
    preklad  text NOT NULL DEFAULT '',
    stav     text NOT NULL DEFAULT 'claude' CHECK (stav IN ('claude', 'rucne')),
    zmenil   text,
    zmeneno  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (jazyk, zdroj)
);
