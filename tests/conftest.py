"""Testy běží proti skutečné PostgreSQL (lokálně i v GitHub Actions).

TEST_DATABASE_URL ukazuje na prázdnou testovací databázi, např. postgresql://postgres:postgres@localhost/wfk_test.
Před každým testem se schéma smaže a migrace proběhnou znovu.
Ověření Google tokenu se v testech nahrazuje: token "test:<email>:<jméno>" znamená přihlášení tohoto účtu.
"""
import os

import psycopg
import pytest

URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost/wfk_test")
os.environ["DATABASE_URL"] = URL
os.environ.setdefault("SESSION_KEY", "test-klic")
os.environ["COOKIE_SECURE"] = "0"
os.environ["POVOLENE_DOMENY"] = "comfort-group.cz,woodforte.cz"
os.environ["ADMINI"] = "admin@comfort-group.cz"

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, pozadi, pravidla  # noqa: E402
from app.main import app  # noqa: E402


def _falesne_overeni(token):
    if not token.startswith("test:"):
        raise HTTPException(status_code=401, detail="Neplatné přihlášení Google.")
    _, email, jmeno = token.split(":", 2)
    return email.lower(), jmeno


@pytest.fixture(autouse=True)
def cista_databaze(monkeypatch):
    db.zavri()
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    monkeypatch.setattr(auth, "over_google_token", _falesne_overeni)
    from app import nabidky as _nb
    monkeypatch.setattr(_nb, "PREDGENEROVAT", False)            # PDF nabídek jen na požádání (LibreOffice ve vlákně)
    monkeypatch.setattr(pozadi, "SYNCHRONNE", True)              # úlohy na pozadí proběhnou hned v požadavku
    pravidla.vymaz_cache()
    from app import vzhled
    vzhled._CACHE.update(cas=0.0, hodnoty=None)        # cache vzhledu nesmí přežít smazanou databázi
    yield
    db.zavri()


@pytest.fixture
def klient():
    with TestClient(app) as k:
        yield k


def prihlas(klient, email, jmeno="Test Uživatel"):
    r = klient.post("/auth/google", json={"credential": f"test:{email}:{jmeno}"})
    return r


@pytest.fixture
def admin(klient):
    assert prihlas(klient, "admin@comfort-group.cz", "Luděk Lošťák").status_code == 200
    return klient


@pytest.fixture
def novy_klient():
    """Druhý prohlížeč (vlastní cookies) nad stejnou aplikací."""
    def _vyrob():
        return TestClient(app)
    return _vyrob
