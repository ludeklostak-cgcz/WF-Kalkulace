-- Claude na každé stránce: konverzace k záznamu (kontext „firma:12“, sdílená týmem) nebo osobní („osobni:email“).
-- Navržené akce (úprava údajů, úkol, poznámka) se ukládají u odpovědi a provádí je člověk tlačítkem.
CREATE TABLE IF NOT EXISTS claude_zprava (
    id bigserial PRIMARY KEY,
    kontext text NOT NULL,
    cesta text NOT NULL DEFAULT '',
    role text NOT NULL CHECK (role IN ('uzivatel', 'claude')),
    autor text NOT NULL,
    text text NOT NULL,
    navrhy jsonb NOT NULL DEFAULT '[]',
    meta jsonb,
    vytvoreno timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS claude_zprava_kontext ON claude_zprava (kontext, id);
