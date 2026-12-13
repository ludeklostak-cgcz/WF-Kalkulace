-- Návod k aplikaci (F1): kapitoly po jazycích, balík z repozitáře (app/navod) + ruční úpravy v Nastavení → Návod.
CREATE TABLE navod_kapitola (
    id            serial PRIMARY KEY,
    klic          text NOT NULL,                  -- např. 'poptavky-detail'
    jazyk         text NOT NULL DEFAULT 'cs',
    nadrazena     text,                           -- klíč nadřazené kapitoly (strom obsahu)
    poradi        integer NOT NULL DEFAULT 100,
    nazev         text NOT NULL,
    obsah         text NOT NULL DEFAULT '',       -- Markdown
    stranky       text[] NOT NULL DEFAULT '{}',   -- adresy, kde kapitolu otevře F1 (':id' = číslo v adrese, '*' na konci = vše pod)
    zdroj         text NOT NULL DEFAULT 'rucne' CHECK (zdroj IN ('balik', 'rucne')),
    otisk_baliku  text,                           -- otisk textu z balíku při posledním načtení
    upraveno      boolean NOT NULL DEFAULT false, -- ručně změněno po načtení z balíku
    skryta        boolean NOT NULL DEFAULT false,
    zmenil        text,
    zmeneno       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (klic, jazyk)
);
CREATE TABLE navod_obrazek (
    id        serial PRIMARY KEY,
    nazev     text NOT NULL,
    mime      text NOT NULL,
    obsah     bytea NOT NULL,
    nahral    text NOT NULL,
    nahrano   timestamptz NOT NULL DEFAULT now()
);
