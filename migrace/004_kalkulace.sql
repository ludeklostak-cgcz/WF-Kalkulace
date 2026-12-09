-- Etapa 1: parametry poptávky a kalkulace ve verzích.

-- Parametr poptávky: použitá hodnota a odkud pochází (formulář, e-mail, PD, technik, AI, model, matice).
CREATE TABLE poptavka_parametr (
    poptavka_id integer NOT NULL REFERENCES poptavka ON DELETE CASCADE,
    cast_strechy integer NOT NULL DEFAULT 1,        -- příprava na střechy po částech
    klic        text NOT NULL,
    hodnota     text NOT NULL,
    zdroj       text NOT NULL CHECK (zdroj IN ('formular', 'email', 'pd', 'technik', 'ai', 'model', 'matice')),
    jistota     numeric(3,2),
    autor       text NOT NULL,
    zmeneno     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (poptavka_id, cast_strechy, klic)
);

-- Verze kalkulace: přesné vstupy, ruční korekce, verze ceníku a celý výsledek, aby šla kdykoli zopakovat a porovnat.
CREATE TABLE kalkulace (
    id              serial PRIMARY KEY,
    poptavka_id     integer NOT NULL REFERENCES poptavka ON DELETE CASCADE,
    verze           integer NOT NULL,
    varianta        text NOT NULL DEFAULT '',
    produkt         text NOT NULL,
    stav            text NOT NULL DEFAULT 'koncept'
                    CHECK (stav IN ('koncept', 'ke_kontrole', 'schvaleno', 'odeslano', 'prijato')),
    cenik_verze     integer REFERENCES cenik_verze,
    vstupy          jsonb NOT NULL,
    korekce         jsonb NOT NULL DEFAULT '{}',
    koeficienty     jsonb NOT NULL DEFAULT '{}',
    nabidka_korekce jsonb NOT NULL DEFAULT '{}',
    vysledek        jsonb NOT NULL,
    cena            numeric(14,2) NOT NULL,
    naklady         numeric(14,2) NOT NULL,
    kontrola        text NOT NULL DEFAULT '',
    porovnani       jsonb,                          -- např. výsledek původní matice při importu
    poznamka        text NOT NULL DEFAULT '',
    vytvoril        text NOT NULL,
    vytvoreno       timestamptz NOT NULL DEFAULT now(),
    prepocteno      timestamptz NOT NULL DEFAULT now(),
    schvalil        text,
    schvaleno       timestamptz,
    UNIQUE (poptavka_id, verze)
);
