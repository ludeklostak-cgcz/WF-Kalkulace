-- Popisky (nápověda) oken a formulářů: zapnutí/vypnutí za uživatele, výchozí zapnuto; výjimky po stránkách.
ALTER TABLE uzivatel ADD COLUMN napoveda jsonb NOT NULL DEFAULT '{"vse": true, "stranky": {}}'::jsonb;
