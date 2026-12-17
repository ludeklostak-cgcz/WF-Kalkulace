-- 1.19.0: Výhra / Prohra u nabídky – důvod prohry u poptávky, klient označený jako nezajímavý.
ALTER TABLE poptavka ADD COLUMN IF NOT EXISTS prohra_duvod text NOT NULL DEFAULT '';
ALTER TABLE poptavka ADD COLUMN IF NOT EXISTS prohra_poznamka text NOT NULL DEFAULT '';
ALTER TABLE poptavka ADD COLUMN IF NOT EXISTS prohra_kdy timestamptz;
ALTER TABLE poptavka ADD COLUMN IF NOT EXISTS prohra_kdo text;
ALTER TABLE zakaznik ADD COLUMN IF NOT EXISTS nezajimavy timestamptz;
ALTER TABLE zakaznik ADD COLUMN IF NOT EXISTS nezajimavy_duvod text NOT NULL DEFAULT '';
ALTER TABLE zakaznik ADD COLUMN IF NOT EXISTS nezajimavy_kdo text;
