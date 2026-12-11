-- Pravidla aplikace: jen to, co uživatel změnil proti výchozí definici v app/pravidla.py.
CREATE TABLE IF NOT EXISTS pravidlo (
    kod text PRIMARY KEY,
    aktivni boolean NOT NULL DEFAULT true,
    parametry jsonb NOT NULL DEFAULT '{}'::jsonb,
    upraveno timestamptz NOT NULL DEFAULT now(),
    upravil text
);
