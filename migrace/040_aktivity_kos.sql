-- Úkoly a události (Luděk 12. 12. 2026, 19:25): koš (hromadné smazání, obnovení) a zrušení úkolů s poptávkou v koši.
ALTER TABLE aktivita
    ADD COLUMN smazano    timestamptz,
    ADD COLUMN smazal     text,
    ADD COLUMN stav_pred  text,               -- stav před smazáním (obnovení z koše ho vrátí)
    ADD COLUMN zruseno_s  text;               -- 'poptavka:<id>' = zrušeno automaticky s poptávkou v koši
CREATE INDEX aktivita_smazano ON aktivita (smazano) WHERE smazano IS NOT NULL;

-- otevřené úkoly a události poptávek, které už v koši jsou
UPDATE aktivita a SET stav = 'zruseno', zruseno_s = 'poptavka:' || p.id, zmeneno = now(),
       vysledek = coalesce(nullif(a.vysledek, ''), 'Zrušeno automaticky – poptávka ' || p.cislo || ' je v koši.')
  FROM poptavka p
 WHERE p.smazano IS NOT NULL AND a.stav = 'otevreno' AND a.smazano IS NULL
   AND (a.poptavka_id = p.id OR EXISTS (SELECT 1 FROM aktivita_vazba v WHERE v.aktivita_id = a.id
                                         AND v.typ = 'poptavka' AND v.zaznam_id = p.cislo));
