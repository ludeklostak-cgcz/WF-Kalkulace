-- Nabídky z Word šablon výrobků (Luděk 11. 12. 2026): číslo NWF-RR-NNNN od 1, texty k úpravě (jako vlastní pole
-- nabídky v Raynetu), Claude píše oslovení, úvod a popis řešení; PDF a Word ze šablony výrobku. Raynet nabídky končí.
CREATE TABLE nabidka_rada (rok integer PRIMARY KEY, posledni integer NOT NULL);

CREATE TABLE nabidka (
    id            serial PRIMARY KEY,
    cislo         text NOT NULL UNIQUE,                         -- NWF-26-0001
    poptavka_id   integer NOT NULL REFERENCES poptavka,
    kalkulace_id  integer NOT NULL REFERENCES kalkulace,
    verze         integer NOT NULL,
    produkt       text NOT NULL,
    nazev         text NOT NULL DEFAULT '',
    stav          text NOT NULL DEFAULT 'koncept'
                  CHECK (stav IN ('koncept', 'odeslana', 'prijata', 'odmitnuta', 'zrusena')),
    platnost_od   date NOT NULL DEFAULT current_date,
    platnost_do   date NOT NULL,
    texty         jsonb NOT NULL DEFAULT '{}',                  -- osloveni, uvod, reseni, parametry, v_cene, …
    polozky       jsonb NOT NULL DEFAULT '[]',                  -- snímek položek kalkulace
    mena          text NOT NULL DEFAULT 'CZK',
    bez_dph       numeric(14,2) NOT NULL DEFAULT 0,
    s_dph         numeric(14,2) NOT NULL DEFAULT 0,
    zpracoval     text,                                         -- e-mail obchodníka v podpisu
    ai_stav       text NOT NULL DEFAULT '',                     -- '' / hotovo / chyba: …
    vytvoril      text NOT NULL,
    vytvoreno     timestamptz NOT NULL DEFAULT now(),
    zmeneno       timestamptz NOT NULL DEFAULT now(),
    odeslano      timestamptz
);
CREATE INDEX nabidka_poptavka ON nabidka (poptavka_id, verze);

CREATE TABLE nabidka_sablona (                                  -- vlastní šablona výrobku (jinak výchozí z aplikace)
    produkt    text PRIMARY KEY,
    nazev      text NOT NULL,
    obsah      bytea NOT NULL,
    nahral     text NOT NULL,
    nahrano    timestamptz NOT NULL DEFAULT now()
);
