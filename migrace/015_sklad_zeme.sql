-- Země provozu skladu: podle ní se řídí státní svátky zdrojů (Rýmařov ČR, Snina SR).
ALTER TABLE sklad ADD COLUMN zeme text NOT NULL DEFAULT 'CZ' CHECK (zeme IN ('CZ', 'SK'));
UPDATE sklad SET zeme = 'SK' WHERE kod = 'SNI';
