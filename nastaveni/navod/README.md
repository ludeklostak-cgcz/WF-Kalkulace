# Obrázky do návodu (app/static/navod)

- `schemata.py` – SVG schémata (cyklus zakázky, stavy zakázky, stavy kalkulace). Upravte texty a spusťte `python3 schemata.py`.
- `snimky.py` – výřezy obrazovek z testovacích dat (Playwright + Chrome). Nejdřív vygenerujte stránky:
  `pytest tests/test_zz_design*.py tests/test_zz_snimek*.py` (uloží /tmp/design/*.html) a stránky s panelem
  (viz test v historii repozitáře `test_tmp_navod_snimky.py`), pak `python3 snimky.py`.
- Text kapitol: `app/navod/<jazyk>/*.md` (hlavička klic, nazev, nadrazena, poradi, stranky). Po nasazení načte
  administrátor změny v Nastavení → Návod k aplikaci → „Načíst aktualizovaný návod“.
