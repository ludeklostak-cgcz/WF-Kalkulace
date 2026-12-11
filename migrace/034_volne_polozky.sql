-- Vlastní (volné) položky kalkulace: název, popis, množství, MJ, prodejní cena a náklad za MJ (Luděk 11. 12. 2026)
ALTER TABLE kalkulace ADD COLUMN IF NOT EXISTS volne_polozky jsonb NOT NULL DEFAULT '[]';
