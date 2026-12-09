-- Životní cyklus nabídky: schváleno → odesláno klientovi → přijato
ALTER TABLE kalkulace ADD COLUMN odeslal text, ADD COLUMN odeslano timestamptz,
                      ADD COLUMN prijal text, ADD COLUMN prijato timestamptz;
CREATE INDEX kalkulace_stav ON kalkulace (stav, prepocteno DESC);
