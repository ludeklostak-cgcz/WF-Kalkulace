-- Nabídka pro klienta: nastavení firmy a výchozích textů, texty dopisu u kalkulace.

CREATE TABLE nastaveni (
    klic      text PRIMARY KEY,                 -- 'firma', 'nabidka'
    hodnota   jsonb NOT NULL,
    zmenil    text NOT NULL,
    zmeneno   timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE kalkulace ADD COLUMN nabidka_texty jsonb NOT NULL DEFAULT '{}';   -- oslovení, úvod, závěr
