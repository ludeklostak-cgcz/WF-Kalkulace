-- Profil uživatele do nabídek a podpis v e-mailech (převzato ze Stavby-legal 0.47–0.48):
-- funkce a fotka zpracovatele nabídky, HTML podpis z editoru a obrázky do podpisu (v e-mailu jako vložené přílohy).
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS funkce text NOT NULL DEFAULT '';
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS foto bytea;
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS foto_mime text;
ALTER TABLE uzivatel ADD COLUMN IF NOT EXISTS podpis_email text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS podpis_obrazek (
    id serial PRIMARY KEY,
    email text NOT NULL,
    data bytea NOT NULL,
    mime text NOT NULL,
    nahrano timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS podpis_obrazek_email ON podpis_obrazek (email);
