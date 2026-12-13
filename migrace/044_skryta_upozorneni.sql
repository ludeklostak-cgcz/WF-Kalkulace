-- Zavřená upozornění (křížek u .hlaska) – za uživatele: {"/cesta": ["otisk textu", ...]}
ALTER TABLE uzivatel ADD COLUMN skryta_upozorneni jsonb NOT NULL DEFAULT '{}'::jsonb;
