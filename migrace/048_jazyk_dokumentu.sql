-- Jazyk tištěných dokumentů: volba u dokumentu (předvyplněno jazykem toho, kdo dokument zakládá)
-- a paměť překladů dokumentů.
ALTER TABLE nabidka ADD COLUMN jazyk text NOT NULL DEFAULT 'cs';
ALTER TABLE smlouva ADD COLUMN jazyk text;
ALTER TABLE protokol ADD COLUMN jazyk text;
UPDATE smlouva SET jazyk = 'cs';
UPDATE protokol SET jazyk = 'cs';

CREATE OR REPLACE FUNCTION wf_jazyk_dokumentu() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.jazyk IS NULL THEN
        NEW.jazyk := coalesce((SELECT jazyk FROM uzivatel WHERE email = NEW.vytvoril), 'cs');
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER smlouva_jazyk BEFORE INSERT ON smlouva FOR EACH ROW EXECUTE FUNCTION wf_jazyk_dokumentu();
CREATE TRIGGER protokol_jazyk BEFORE INSERT ON protokol FOR EACH ROW EXECUTE FUNCTION wf_jazyk_dokumentu();
ALTER TABLE smlouva ALTER COLUMN jazyk SET NOT NULL;
ALTER TABLE protokol ALTER COLUMN jazyk SET NOT NULL;

CREATE TABLE preklad_dokument (
    jazyk    text NOT NULL,
    otisk    text NOT NULL,                 -- md5 zdrojového textu (texty bývají dlouhé)
    zdroj    text NOT NULL,
    preklad  text NOT NULL,
    zmeneno  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (jazyk, otisk)
);
