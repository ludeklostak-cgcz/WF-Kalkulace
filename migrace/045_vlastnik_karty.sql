-- Vlastník karty: žádný záznam nesmí zůstat bez přiděleného uživatele.
-- Výchozí vlastník = zakladatel (je-li to aktivní uživatel), jinak výchozí obchodník z Nastavení → Firma, jinak
-- první administrátor. U poptávky naopak nejdřív výchozí obchodník (tak to chodí z formulářů a e-mailů).
ALTER TABLE osoba ADD COLUMN vlastnik text;
ALTER TABLE objednavka ADD COLUMN vlastnik text;
ALTER TABLE preprava ADD COLUMN vlastnik text;

CREATE OR REPLACE FUNCTION wf_vychozi_vlastnik(zakladatel text, nejdriv_vychozi boolean DEFAULT false)
RETURNS text LANGUAGE sql STABLE AS $$
    WITH z AS (SELECT email FROM uzivatel WHERE email = lower(trim(coalesce(zakladatel, ''))) AND aktivni AND role <> '{}'),
         v AS (SELECT u.email FROM uzivatel u JOIN nastaveni n ON n.klic = 'firma'
               WHERE u.aktivni AND u.email = lower(trim(coalesce(n.hodnota->>'vychozi_obchodnik', '')))),
         a AS (SELECT email FROM uzivatel WHERE aktivni AND 'admin' = ANY(role) ORDER BY vytvoreno, email LIMIT 1)
    SELECT CASE WHEN nejdriv_vychozi
                THEN coalesce((SELECT email FROM v), (SELECT email FROM z), (SELECT email FROM a))
                ELSE coalesce((SELECT email FROM z), (SELECT email FROM v), (SELECT email FROM a)) END
$$;

-- Trigger: prázdný vlastník při založení = výchozí; při úpravě nejde vymazat (zůstane původní).
CREATE OR REPLACE FUNCTION wf_hlidej_vlastnika() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    sloupec text := TG_ARGV[0];
    zakladatel text := TG_ARGV[1];
    nejdriv_vychozi boolean := coalesce(TG_ARGV[2], 'false')::boolean;
    nova text; puvodni text; kdo text;
BEGIN
    nova := nullif(trim(to_jsonb(NEW)->>sloupec), '');
    IF nova IS NOT NULL THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' THEN
        puvodni := to_jsonb(OLD)->>sloupec;
    END IF;
    kdo := to_jsonb(NEW)->>zakladatel;
    NEW := jsonb_populate_record(NEW, jsonb_build_object(sloupec,
             coalesce(puvodni, wf_vychozi_vlastnik(kdo, nejdriv_vychozi))));
    RETURN NEW;
END $$;

CREATE TRIGGER poptavka_vlastnik BEFORE INSERT OR UPDATE OF obchodnik ON poptavka
    FOR EACH ROW EXECUTE FUNCTION wf_hlidej_vlastnika('obchodnik', 'vytvoril', 'true');
CREATE TRIGGER zakaznik_vlastnik BEFORE INSERT OR UPDATE OF vlastnik ON zakaznik
    FOR EACH ROW EXECUTE FUNCTION wf_hlidej_vlastnika('vlastnik', 'vytvoril');
CREATE TRIGGER osoba_vlastnik BEFORE INSERT OR UPDATE OF vlastnik ON osoba
    FOR EACH ROW EXECUTE FUNCTION wf_hlidej_vlastnika('vlastnik', 'vytvoril');
CREATE TRIGGER objednavka_vlastnik BEFORE INSERT OR UPDATE OF vlastnik ON objednavka
    FOR EACH ROW EXECUTE FUNCTION wf_hlidej_vlastnika('vlastnik', 'vytvoril');
CREATE TRIGGER preprava_vlastnik BEFORE INSERT OR UPDATE OF vlastnik ON preprava
    FOR EACH ROW EXECUTE FUNCTION wf_hlidej_vlastnika('vlastnik', 'vytvoril');

-- Doplnění existujících záznamů bez vlastníka (převzaté z Raynetu, z formulářů, importy)
UPDATE poptavka SET obchodnik = wf_vychozi_vlastnik(vytvoril, true) WHERE coalesce(obchodnik, '') = '';
UPDATE zakaznik SET vlastnik = wf_vychozi_vlastnik(vytvoril) WHERE coalesce(vlastnik, '') = '';
UPDATE osoba SET vlastnik = wf_vychozi_vlastnik(vytvoril) WHERE coalesce(vlastnik, '') = '';
UPDATE objednavka SET vlastnik = wf_vychozi_vlastnik(vytvoril) WHERE coalesce(vlastnik, '') = '';
UPDATE preprava SET vlastnik = wf_vychozi_vlastnik(vytvoril) WHERE coalesce(vlastnik, '') = '';
