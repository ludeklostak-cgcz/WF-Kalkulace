-- Faktury z iDokladu (Luděk 11. 12. 2026): synchronizace zálohových a vydaných faktur, stav úhrad, vazba na zakázku;
-- vystavení zálohy a doplatku z aplikace. Raynet se po dokončení aplikace ruší.
CREATE TABLE faktura (
    id               serial PRIMARY KEY,
    idoklad_id       integer NOT NULL,
    druh             text NOT NULL CHECK (druh IN ('zalohova', 'vydana', 'dobropis')),
    cislo            text NOT NULL DEFAULT '',
    variabilni_symbol text NOT NULL DEFAULT '',
    cislo_objednavky text NOT NULL DEFAULT '',
    popis            text NOT NULL DEFAULT '',
    partner          text NOT NULL DEFAULT '',
    partner_ico      text NOT NULL DEFAULT '',
    datum_vystaveni  date,
    splatnost        date,
    datum_uhrady     date,
    mena             text NOT NULL DEFAULT 'CZK',
    bez_dph          numeric(14,2) NOT NULL DEFAULT 0,
    s_dph            numeric(14,2) NOT NULL DEFAULT 0,
    uhrazeno         numeric(14,2) NOT NULL DEFAULT 0,
    stav             text NOT NULL DEFAULT 'neuhrazeno' CHECK (stav IN ('neuhrazeno', 'castecne', 'uhrazeno', 'preplaceno')),
    firma_id         integer REFERENCES zakaznik ON DELETE SET NULL,
    zakazka_id       integer REFERENCES zakazka ON DELETE SET NULL,
    poptavka_id      integer REFERENCES poptavka ON DELETE SET NULL,
    ucel             text NOT NULL DEFAULT '' CHECK (ucel IN ('', 'zaloha', 'doplatek', 'jine')),
    vystavil         text,                                    -- uživatel aplikace, když vznikla z aplikace
    idoklad_zmeneno  timestamptz,
    synchronizovano  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (druh, idoklad_id)
);
CREATE INDEX faktura_zakazka ON faktura (zakazka_id);
CREATE INDEX faktura_firma ON faktura (firma_id);
CREATE INDEX faktura_stav ON faktura (stav, splatnost);

CREATE TABLE faktura_synchronizace (
    id        serial PRIMARY KEY,
    kdy       timestamptz NOT NULL DEFAULT now(),
    kdo       text NOT NULL,
    nacteno   integer NOT NULL DEFAULT 0,
    zmeneno   integer NOT NULL DEFAULT 0,
    chyba     text NOT NULL DEFAULT ''
);

-- práva: modul faktury (výchozí matice v app/prava.py)
INSERT INTO role_pravo (role, modul, akce, rozsah)
SELECT r, 'faktury', a.akce, 'vse' FROM unnest(ARRAY['obchodnik']) r,
    (VALUES ('cteni'), ('zapis')) a(akce) WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
UNION ALL
SELECT r, 'faktury', 'cteni', 'vse' FROM unnest(ARRAY['technik', 'planovac', 'ctenar']) r
WHERE EXISTS (SELECT 1 FROM role WHERE kod = r)
ON CONFLICT DO NOTHING;
