-- Etapa 1: číselníky materiálu, práce a parametrů (koeficientů) s verzemi.
--
-- Každé uložení (ruční úprava nebo import) založí novou verzi ceníku. Řádek číselníku platí
-- od verze od_verze do verze do_verze (výlučně); aktuální řádky mají do_verze NULL.
-- Stav k verzi N:  od_verze <= N AND (do_verze IS NULL OR do_verze > N).
-- Kalkulace si uloží číslo verze, takže jde kdykoli zopakovat se stejnými cenami.

CREATE TABLE cenik_verze (
    cislo     serial PRIMARY KEY,
    vytvoreno timestamptz NOT NULL DEFAULT now(),
    autor     text NOT NULL,
    zdroj     text NOT NULL DEFAULT 'ruční úprava',   -- 'ruční úprava' | 'import DB' | 'import parametrů'
    poznamka  text NOT NULL DEFAULT ''
);

CREATE TABLE material (
    rid               bigserial PRIMARY KEY,
    id                text NOT NULL,                  -- DR-001, KR-105 …
    kategorie         text NOT NULL DEFAULT '',
    klic_volby        text,                           -- Řezivo|KVH smrk (výběr podle formuláře)
    nazev             text NOT NULL,
    nakupni_jednotka  text NOT NULL DEFAULT '',
    cena_nj           numeric(14,4) NOT NULL CHECK (cena_nj >= 0),     -- cena za nákupní jednotku
    mnozstvi_nj       numeric(14,4) NOT NULL DEFAULT 1 CHECK (mnozstvi_nj > 0),
    mj                text NOT NULL,                  -- měrná jednotka kalkulace
    cena_mj           numeric(14,4) GENERATED ALWAYS AS (round(cena_nj / mnozstvi_nj, 4)) STORED,
    dodavatel         text NOT NULL DEFAULT '',
    url               text,
    stav_ceny         text NOT NULL DEFAULT '',
    produkty          text NOT NULL DEFAULT '',       -- použití: "pergola, carport, krov" / "všechny"
    kontrola_ceny     text NOT NULL DEFAULT 'ruční' CHECK (kontrola_ceny IN ('automatická', 'ruční')),
    posledni_kontrola date,
    cena_z_webu       numeric(14,4),
    poznamka          text NOT NULL DEFAULT '',
    b2b_cena_mj       numeric(14,4) CHECK (b2b_cena_mj >= 0),            -- nákupní cena, jen informativně
    b2b_dodavatel     text NOT NULL DEFAULT '',
    aktualizovano     date,
    od_verze          integer NOT NULL REFERENCES cenik_verze,
    do_verze          integer REFERENCES cenik_verze,
    CHECK (do_verze IS NULL OR do_verze > od_verze)
);
CREATE UNIQUE INDEX material_aktualni ON material (id) WHERE do_verze IS NULL;
CREATE INDEX material_historie ON material (id, od_verze);

CREATE TABLE prace (
    rid           bigserial PRIMARY KEY,
    id            text NOT NULL,                      -- PR-001 …
    klic          text NOT NULL,                      -- sazba_vyroba, h_m3_krov … (podle něj hledá engine)
    skupina       text NOT NULL DEFAULT '',           -- SAZBY, KROV, DOPRAVA …
    nazev         text NOT NULL,
    hodnota       numeric(14,4) NOT NULL,
    jednotka      text NOT NULL DEFAULT '',
    produkty      text NOT NULL DEFAULT '',
    poznamka      text NOT NULL DEFAULT '',
    aktualizovano date,
    od_verze      integer NOT NULL REFERENCES cenik_verze,
    do_verze      integer REFERENCES cenik_verze,
    CHECK (do_verze IS NULL OR do_verze > od_verze)
);
CREATE UNIQUE INDEX prace_aktualni ON prace (id) WHERE do_verze IS NULL;
CREATE INDEX prace_historie ON prace (id, od_verze);
CREATE INDEX prace_klic ON prace (klic) WHERE do_verze IS NULL;

-- Parametry a koeficienty produktu (list Parametry šablony): geometrie, prořezy, koeficienty zisku,
-- minimální zisk, četa, DPH … Hodnota je číslo, nebo text (např. material_default).
-- Řádky převodních tabulek mají klíč "tabulka.sloupec|volba", např. "tvar_strechy.koef_plochy|Mansardová".
CREATE TABLE parametr (
    rid          bigserial PRIMARY KEY,
    produkt      text NOT NULL,                       -- 'krov', 'pergola' …, '*' = všechny produkty
    klic         text NOT NULL,
    skupina      text NOT NULL DEFAULT '',
    nazev        text NOT NULL DEFAULT '',
    hodnota      numeric(14,4),
    hodnota_text text,
    jednotka     text NOT NULL DEFAULT '',
    poznamka     text NOT NULL DEFAULT '',
    od_verze     integer NOT NULL REFERENCES cenik_verze,
    do_verze     integer REFERENCES cenik_verze,
    CHECK (do_verze IS NULL OR do_verze > od_verze),
    CHECK ((hodnota IS NULL) <> (hodnota_text IS NULL))
);
CREATE UNIQUE INDEX parametr_aktualni ON parametr (produkt, klic) WHERE do_verze IS NULL;
CREATE INDEX parametr_historie ON parametr (produkt, klic, od_verze);

-- Načtený import čekající na potvrzení (náhled změn před uložením).
CREATE TABLE import_navrh (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    vytvoreno timestamptz NOT NULL DEFAULT now(),
    autor     text NOT NULL,
    druh      text NOT NULL,                          -- 'db' | 'parametry'
    soubor    text NOT NULL DEFAULT '',
    data      jsonb NOT NULL,
    pouzito   integer REFERENCES cenik_verze
);
