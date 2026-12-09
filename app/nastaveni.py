"""Nastavení z proměnných prostředí (v Cloud Run je doplní GitHub Actions a Secret Manager)."""
import os


def _seznam(nazev, vychozi=""):
    return [x.strip().lower() for x in os.environ.get(nazev, vychozi).split(",") if x.strip()]


def database_url():
    """Např. postgresql://wfk_app:HESLO@/wfk?host=/cloudsql/PROJEKT:europe-west1:wfk-db (Cloud Run)
    nebo postgresql://localhost/wfk (lokálně)."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Chybí DATABASE_URL")
    return url


def google_client_id():
    return os.environ.get("GOOGLE_CLIENT_ID", "")


def povolene_domeny():
    return _seznam("POVOLENE_DOMENY", "comfort-group.cz")


def admini():
    """E-maily, které dostanou roli administrátora při přihlášení (ADMINI=a@firma.cz,b@firma.cz)."""
    return _seznam("ADMINI")


def session_key():
    klic = os.environ.get("SESSION_KEY")
    if not klic:
        raise RuntimeError("Chybí SESSION_KEY")
    return klic


def cookie_secure():
    return os.environ.get("COOKIE_SECURE", "1") == "1"
