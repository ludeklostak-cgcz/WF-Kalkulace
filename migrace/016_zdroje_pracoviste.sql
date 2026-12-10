-- Výchozí pracoviště (Luděk 10. 12. 2026): obě místa jsou výroba – 6 pracovišť v Rýmařově a 6 ve Snině, každé
-- s jednou operací, 8 h/den Po–Pá, svátky podle země provozu. Názvy „Pracoviště N“ si WOOD FORTE přejmenuje.
-- Založí se jen do prázdného číselníku (nic nepřepíše).
INSERT INTO zdroj (kod, nazev, druh, operace, sklad_id, hodin_den, poradi)
SELECT v.kod, v.nazev, 'pracoviste', ARRAY[v.operace], s.id, 8, v.poradi
FROM (VALUES
    ('RYM', 'PR-01', 'Pracoviště 1',  'formatovani', 1),
    ('RYM', 'PR-02', 'Pracoviště 2',  'obrabeni',    2),
    ('RYM', 'PR-03', 'Pracoviště 3',  'brouseni',    3),
    ('RYM', 'PR-04', 'Pracoviště 4',  'povrch',      4),
    ('RYM', 'PR-05', 'Pracoviště 5',  'baleni',      5),
    ('RYM', 'PR-06', 'Pracoviště 6',  'expedice',    6),
    ('SNI', 'PR-07', 'Pracoviště 7',  'formatovani', 7),
    ('SNI', 'PR-08', 'Pracoviště 8',  'obrabeni',    8),
    ('SNI', 'PR-09', 'Pracoviště 9',  'brouseni',    9),
    ('SNI', 'PR-10', 'Pracoviště 10', 'povrch',      10),
    ('SNI', 'PR-11', 'Pracoviště 11', 'baleni',      11),
    ('SNI', 'PR-12', 'Pracoviště 12', 'expedice',    12)
) AS v(sklad, kod, nazev, operace, poradi)
JOIN sklad s ON s.kod = v.sklad
WHERE NOT EXISTS (SELECT 1 FROM zdroj);
