-- Přenos do Raynetu: obchodní případ s parametry a položkami při schválení kalkulace, stav OP zpět
ALTER TABLE uzivatel ADD COLUMN raynet_id integer;                 -- ID osoby uživatele v Raynetu (vlastník OP, řešitel úkolů)
ALTER TABLE poptavka ADD COLUMN raynet_verze integer,              -- verze kalkulace, která je v OP
                     ADD COLUMN raynet_prenos timestamptz,         -- poslední úspěšný přenos
                     ADD COLUMN raynet_chyba text,                 -- poslední chyba přenosu (prázdné = v pořádku)
                     ADD COLUMN raynet_stav text,                  -- stav OP v Raynetu (B_ACTIVE, E_WIN, F_LOST, G_STORNO)
                     ADD COLUMN slozky jsonb;                      -- složky OP na Disku {op, nabidka, podklady, projekt}
ALTER TABLE priloha ADD COLUMN disk_id text;                       -- soubor nahraný do složky OP na Disku
