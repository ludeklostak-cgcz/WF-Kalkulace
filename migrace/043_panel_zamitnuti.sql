-- Boční panel (historie + souvislosti) – stav rozbalení za uživatele; zamítnutí varianty kalkulace.
ALTER TABLE uzivatel ADD COLUMN panel jsonb NOT NULL DEFAULT '{"skryt": false, "historie": true, "souvislosti": true}'::jsonb;

ALTER TABLE kalkulace DROP CONSTRAINT kalkulace_stav_check;
ALTER TABLE kalkulace ADD CONSTRAINT kalkulace_stav_check
    CHECK (stav IN ('koncept', 'ke_kontrole', 'schvaleno', 'odeslano', 'prijato', 'zamitnuto'));
ALTER TABLE kalkulace ADD COLUMN zamitl text, ADD COLUMN zamitnuto timestamptz, ADD COLUMN zamitnuti_duvod text,
                      ADD COLUMN stav_pred_zamitnutim text;
