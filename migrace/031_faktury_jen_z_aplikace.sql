-- Faktury: v aplikaci jen doklady vystavené z aplikace WF (Luděk 11. 12. 2026, 19:24). Doklady načtené první
-- synchronizací z celého iDokladu se z přehledu odstraní (v iDokladu zůstávají beze změny).
DELETE FROM faktura WHERE vystavil IS NULL;
