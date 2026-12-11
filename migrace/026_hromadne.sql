-- Hromadné akce v mřížkách: koš (měkké smazání s obnovou) a GDPR anonymizace.
ALTER TABLE zakaznik ADD COLUMN smazano timestamptz, ADD COLUMN smazal text, ADD COLUMN anonymizovano timestamptz;
ALTER TABLE osoba ADD COLUMN smazano timestamptz, ADD COLUMN smazal text, ADD COLUMN anonymizovano timestamptz;
ALTER TABLE skladova_karta ADD COLUMN smazano timestamptz, ADD COLUMN smazal text;
