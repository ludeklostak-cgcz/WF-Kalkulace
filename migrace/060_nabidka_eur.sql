-- 1.18.0: nabídky pro Slovensko v EUR – měna (sloupec mena už je), kurz, země DPH.
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS zeme_dph text NOT NULL DEFAULT 'CZ';
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS kurz numeric(12,4);          -- Kč za 1 EUR použitý v nabídce (ČNB + přirážka)
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS kurz_cnb numeric(12,4);      -- kurz ČNB ke dni přípravy
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS kurz_den date;
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS kurz_prirazka numeric(6,2);  -- přirážka na kurzové riziko v %
ALTER TABLE nabidka ADD COLUMN IF NOT EXISTS kurz_rucne boolean NOT NULL DEFAULT false;
