-- Šablony sestav (Luděk 11. 12. 2026): zapnutí a nastavení tiskových sestav (definice v app/sestavy.py).
CREATE TABLE sestava_nastaveni (
    kod        text PRIMARY KEY,
    aktivni    boolean NOT NULL DEFAULT true,
    nastaveni  jsonb NOT NULL DEFAULT '{}',      -- titul, zahlavi, zapati, orientace, barva, logo, formaty
    upraveno   timestamptz,
    upravil    text
);
