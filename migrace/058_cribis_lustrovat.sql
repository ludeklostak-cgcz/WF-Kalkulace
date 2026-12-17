-- 1.16.5: volba „Lustrace“ na kartě firmy (Kredit a platby) – jen zaškrtnuté firmy se prověřují automaticky v CRIBIS.
-- Všechny stávající firmy zůstávají nezaškrtnuté (false), dokud je někdo ručně nezařadí.
ALTER TABLE zakaznik ADD COLUMN IF NOT EXISTS cribis_lustrovat boolean NOT NULL DEFAULT false;
