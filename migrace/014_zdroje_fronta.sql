-- Etapa 3c: číselník ZDROJŮ (stroje, pracoviště, montážní čety), operace zakázky, fronta a plán výroby.
-- Časy operací se do příchodu XML kusovníku (krok 3b) zadávají u zakázky odhadem; pak je doplní dílce.

CREATE TABLE zdroj (
    id             serial PRIMARY KEY,
    kod            text NOT NULL,
    nazev          text NOT NULL,
    druh           text NOT NULL DEFAULT 'stroj' CHECK (druh IN ('stroj', 'pracoviste', 'ceta')),
    operace        text[] NOT NULL DEFAULT '{}',          -- druhy operací, které zdroj dělá
    sklad_id       integer REFERENCES sklad,              -- provoz (Rýmařov / Snina); u čety prázdné
    hodin_den      numeric(6,2) NOT NULL DEFAULT 8 CHECK (hodin_den >= 0),   -- kapacita za pracovní den
    dny            integer[] NOT NULL DEFAULT '{1,2,3,4,5}',                -- pracovní dny (1 = pondělí)
    svatky         boolean NOT NULL DEFAULT true,         -- státní svátky ČR jsou volno
    vychozi_misto  text NOT NULL DEFAULT '',              -- četa: odkud vyjíždí (pro poptávku montáže)
    email          text NOT NULL DEFAULT '',
    telefon        text NOT NULL DEFAULT '',
    poradi         integer NOT NULL DEFAULT 0,
    poznamka       text NOT NULL DEFAULT '',
    aktivni        boolean NOT NULL DEFAULT true,
    vytvoreno      timestamptz NOT NULL DEFAULT now(),
    zmeneno        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX zdroj_kod ON zdroj (lower(kod));

-- odstávky, dovolené, servis: zdroj v těchto dnech nepracuje (hodin = 0) nebo jen zčásti
CREATE TABLE zdroj_volno (
    id        serial PRIMARY KEY,
    zdroj_id  integer NOT NULL REFERENCES zdroj ON DELETE CASCADE,
    od        date NOT NULL,
    "do"      date NOT NULL CHECK ("do" >= od),
    hodin     numeric(6,2) NOT NULL DEFAULT 0 CHECK (hodin >= 0),   -- kapacita v těch dnech (0 = celé volno)
    duvod     text NOT NULL DEFAULT '',
    kdo       text,
    vytvoreno timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX zdroj_volno_zdroj ON zdroj_volno (zdroj_id, od);

-- nárok zakázky na zdroje: operace v pořadí (formátování → obrábění → … → expedice)
CREATE TABLE zakazka_operace (
    id          serial PRIMARY KEY,
    zakazka_id  integer NOT NULL REFERENCES zakazka ON DELETE CASCADE,
    druh        text NOT NULL,
    zdroj_id    integer REFERENCES zdroj,
    hodiny      numeric(8,2) NOT NULL CHECK (hodiny >= 0),
    poradi      integer NOT NULL DEFAULT 0,
    puvod       text NOT NULL DEFAULT 'odhad' CHECK (puvod IN ('odhad', 'kusovnik')),
    hotovo      boolean NOT NULL DEFAULT false,
    hotovo_kdy  timestamptz,
    hotovo_kdo  text,
    poznamka    text NOT NULL DEFAULT '',
    kdo         text,
    zmeneno     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX zakazka_operace_zakazka ON zakazka_operace (zakazka_id, poradi);

ALTER TABLE zakazka ADD COLUMN fronta_poradi integer;           -- pozice ve frontě (1 = první); NULL = mimo frontu
ALTER TABLE zakazka ADD COLUMN material_od date;                -- materiál k dispozici od (dřív výroba nezačne)
CREATE INDEX zakazka_fronta ON zakazka (fronta_poradi) WHERE fronta_poradi IS NOT NULL;
