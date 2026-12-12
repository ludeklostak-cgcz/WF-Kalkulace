-- Přílohy smluv (ve vzoru i ve smlouvě, s asistencí Clauda), VOP a Zásady ochrany osobních údajů (Luděk 12. 12. 2026)

CREATE TABLE IF NOT EXISTS smlouva_vzor_priloha (
    vzor      text NOT NULL REFERENCES smlouva_vzor ON DELETE CASCADE,
    kod       text NOT NULL,
    poradi    integer NOT NULL DEFAULT 100,
    nazev     text NOT NULL,
    zadani    text NOT NULL DEFAULT '',                        -- co má příloha obsahovat (zadání pro Clauda)
    text      text NOT NULL DEFAULT '',
    typ       text NOT NULL DEFAULT 'text' CHECK (typ IN ('text', 'nabidka')),
    vychozi   boolean NOT NULL DEFAULT true,                   -- v nové smlouvě zapnutá
    aktivni   boolean NOT NULL DEFAULT true,
    vlastni   boolean NOT NULL DEFAULT false,
    upravil   text,
    upraveno  timestamptz,
    PRIMARY KEY (vzor, kod)
);

ALTER TABLE smlouva ADD COLUMN IF NOT EXISTS prilohy jsonb NOT NULL DEFAULT '[]';   -- snímek: kod, nazev, zadani, text, typ, zapnuto

CREATE TABLE IF NOT EXISTS pravni_dokument (                  -- vop, gdpr
    kod          text PRIMARY KEY,
    nazev        text NOT NULL,
    url          text NOT NULL DEFAULT '',                       -- kde je zveřejněný na webu
    verze        text NOT NULL DEFAULT '',                       -- naposledy vydaná verze (např. 2027/1)
    platnost_od  date,
    clanky       jsonb NOT NULL DEFAULT '[]',                    -- pracovní znění: [{kod, nazev, text, pro}]
    upravil      text,
    upraveno     timestamptz
);

CREATE TABLE IF NOT EXISTS pravni_dokument_verze (            -- vydaná znění (smlouvy odkazují na verzi a účinnost)
    id           serial PRIMARY KEY,
    dokument     text NOT NULL REFERENCES pravni_dokument,
    verze        text NOT NULL,
    platnost_od  date NOT NULL,
    url          text NOT NULL DEFAULT '',
    clanky       jsonb NOT NULL,
    vydal        text NOT NULL,
    vydano       timestamptz NOT NULL DEFAULT now()
);

-- pasáže vzorů (jen neupravené): ochrana údajů jen odkazem na web, VOP pro všechny, formulář odstoupení → příloha,
-- seznam příloh se skládá sám
UPDATE smlouva_vzor_pasaz SET aktivni = false
 WHERE kod IN ('gdpr', 'zaver_vop_firma', 'spotr_formular') AND upraveno IS NULL;
UPDATE smlouva_vzor_pasaz SET text = replace(text, 'vzorový formulář uvedený v této smlouvě', 'vzorový formulář, který je přílohou smlouvy')
 WHERE kod LIKE 'spotr_odstoupeni%' AND upraveno IS NULL;
UPDATE smlouva_vzor_pasaz SET text = 'Nedílnou součástí smlouvy jsou tyto přílohy:' || chr(10) || '{seznam_priloh}'
 WHERE kod = 'zaver_prilohy' AND upraveno IS NULL;
