-- Google Disk (Luděk 13. 12. 2026): soubory aplikace na 000_CG_APLIKACE / Wood-Forte, soubory obchodních případů
-- na 007_WOOD_FORTE / <výrobek> / <Klient – OWF-…>. Po nahrání se obsah z databáze maže, zůstává záznam s id na Disku.
CREATE TABLE IF NOT EXISTS disk_slozka (
    klic      text PRIMARY KEY,                 -- id rodiče / název složky
    id        text NOT NULL,
    vytvoreno timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE zakaznik ADD COLUMN IF NOT EXISTS disk_slozka text;            -- složka firmy na 000_CG_APLIKACE
ALTER TABLE protokol ADD COLUMN IF NOT EXISTS pdf_disk_id text;
ALTER TABLE protokol_foto ADD COLUMN IF NOT EXISTS disk_id text;
ALTER TABLE smlouva ADD COLUMN IF NOT EXISTS podepsany_disk_id text;
ALTER TABLE montaz_foto ADD COLUMN IF NOT EXISTS disk_id text;
ALTER TABLE servis_foto ADD COLUMN IF NOT EXISTS disk_id text;
-- přílohy už nahrané na starý disk MAKE (Make / dřívější verze) zůstávají, kde jsou; nová složka vzniká na 007_WOOD_FORTE
ALTER TABLE poptavka ADD COLUMN IF NOT EXISTS disk jsonb NOT NULL DEFAULT '{}';
