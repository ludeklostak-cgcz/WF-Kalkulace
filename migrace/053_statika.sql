-- Napojení na aplikaci Statika (statika.comfort-group.cz): objednaný statický posudek u poptávky / OP
-- a události, které Statika posílá zpět (webhook s podpisem HMAC).
CREATE TABLE statika_posudek (
    poptavka_id  integer PRIMARY KEY REFERENCES poptavka ON DELETE CASCADE,
    projekt_id   text NOT NULL,                 -- id projektu ve Statice
    externi_id   text NOT NULL UNIQUE,          -- kód, pod kterým Statika projekt zná (kód OP, jinak číslo poptávky)
    url          text NOT NULL DEFAULT '',
    stav         text NOT NULL DEFAULT '',
    stav_nazev   text NOT NULL DEFAULT '',
    cena         numeric(14,2),
    overeno      boolean NOT NULL DEFAULT false,
    data         jsonb NOT NULL DEFAULT '{}',   -- poslední stav ze Statiky (prvky, výsledky)
    objednal     text NOT NULL,
    objednano    timestamptz NOT NULL DEFAULT now(),
    zmeneno      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE statika_udalost (
    id           bigserial PRIMARY KEY,
    poptavka_id  integer REFERENCES poptavka ON DELETE CASCADE,
    udalost      text NOT NULL,
    data         jsonb NOT NULL,
    prijato      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX statika_udalost_poptavka ON statika_udalost (poptavka_id, prijato DESC);

-- příloha může přijít ze Statiky (ověřený statický výpočet)
ALTER TABLE priloha DROP CONSTRAINT IF EXISTS priloha_zdroj_check;
ALTER TABLE priloha ADD CONSTRAINT priloha_zdroj_check
    CHECK (zdroj IN ('nahrano', 'email', 'prilohy_ai', 'nabidka', 'formular', 'data', 'statika'));
