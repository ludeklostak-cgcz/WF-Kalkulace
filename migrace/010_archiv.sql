-- Archiv a koš poptávek; fotky ze zaměření jako samostatný druh přílohy
ALTER TABLE poptavka ADD COLUMN archivovano timestamptz, ADD COLUMN archivoval text,
                     ADD COLUMN smazano timestamptz, ADD COLUMN smazal text;
CREATE INDEX poptavka_aktivni ON poptavka (zmeneno DESC) WHERE archivovano IS NULL AND smazano IS NULL;
ALTER TABLE priloha DROP CONSTRAINT priloha_druh_check;
ALTER TABLE priloha ADD CONSTRAINT priloha_druh_check
    CHECK (druh IN ('vykres', 'statika', 'foto', 'zamereni', 'email', 'nabidka', 'jine'));
