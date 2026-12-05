"""Logowanie w przeglądarce, sesja 30 + 5 min, CSRF, nagłówki, role (moduł 4b). Dane fikcyjne."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import LOGIN_CSRF_COOKIE, SESSION_COOKIE, get_now, require_role
from app.db import get_db
from app.models import AuditLog, Role, User, UserSession
from app.services.auth import hash_password

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
GOOD = "Bardzo-dlugie-haslo-1"


def _user(db, login="pracownik", role=Role.PRACOWNIK, **extra) -> User:
    user = User(
        login=login,
        password_hash=hash_password(GOOD),
        role=role,
        first_name="Jan",
        last_name="Kowalski",
        phone="+48 22 000 00 01",
        email=f"{login}@energosiec.example",
        **extra,
    )
    db.add(user)
    db.flush()
    return user


class _Clock:
    now = NOW


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def web_app(app, db, clock):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_now] = lambda: clock.now

    @app.get("/tylko-admin")
    def _admin_only(_user: Annotated[User, Depends(require_role(Role.ADMIN))]):
        return "ok"

    return app


def _browser(app) -> TestClient:
    return TestClient(
        app, base_url="https://testserver", follow_redirects=False, headers={"accept": "text/html"}
    )


@pytest.fixture
def web(web_app):
    return _browser(web_app)


def _login(web, login="pracownik", password=GOOD):
    web.get("/login")
    return web.post(
        "/login",
        data={"login": login, "password": password, "csrf_token": web.cookies[LOGIN_CSRF_COOKIE]},
    )


def _csrf(response) -> str:
    return response.text.split('data-csrf="')[1].split('"')[0]


# --- bez logowania --------------------------------------------------------------------------------


def test_strona_glowna_wymaga_logowania(web):
    response = web.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_zadanie_fetch_bez_sesji_dostaje_401(web):
    response = web.get("/", headers={"accept": "*/*"})
    assert response.status_code == 401
    assert response.headers["hx-redirect"] == "/login"


def test_naglowki_bezpieczenstwa(web):
    response = web.get("/login")
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_dokumentacja_api_wylaczona(web):
    assert web.get("/docs").status_code == 404
    assert web.get("/openapi.json").status_code == 404


# --- logowanie ------------------------------------------------------------------------------------


def test_logowanie_zaklada_sesje(web, db):
    _user(db)
    response = _login(web)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    token = web.cookies[SESSION_COOKIE]
    session = db.scalars(select(UserSession)).one()
    assert token not in session.token_hash  # w bazie tylko skrót
    page = web.get("/")
    assert page.status_code == 200
    assert "Jan Kowalski (Pracownik)" in page.text


def test_logowanie_bez_tokenu_formularza_odrzucone(web, db):
    _user(db)
    web.get("/login")
    response = web.post(
        "/login", data={"login": "pracownik", "password": GOOD, "csrf_token": "podrobiony"}
    )
    assert response.status_code == 403
    assert SESSION_COOKIE not in web.cookies


def test_bledne_haslo_ogolny_komunikat_i_licznik(web, db):
    user = _user(db)
    response = _login(web, password="Zle-haslo-ale-dlugie")
    assert response.status_code == 401
    assert "Nieprawidłowy login lub hasło" in response.text
    assert user.failed_logins == 1  # licznik zapisany mimo błędu
    assert SESSION_COOKIE not in web.cookies


def test_nowe_logowanie_konczy_poprzednia_sesje(web_app, web, db):
    _user(db)
    _login(web)
    other = _browser(web_app)
    _login(other)
    assert other.get("/").status_code == 200
    response = web.get("/")
    assert response.headers["location"] == "/login?wygasla=1"


# --- sesja 30 + 5 min -----------------------------------------------------------------------------


def test_sesja_wygasa_po_35_minutach_bez_dzialania(web, db, clock):
    _user(db)
    _login(web)
    clock.now = NOW + timedelta(minutes=34)
    assert web.get("/").status_code == 200  # działanie odświeża sesję
    clock.now += timedelta(minutes=34)
    assert web.get("/").status_code == 200
    clock.now += timedelta(minutes=35)
    response = web.get("/")
    assert response.headers["location"] == "/login?wygasla=1"
    assert db.scalars(select(UserSession)).first() is None


def test_strona_przekazuje_czasy_do_okna_ostrzezenia(web, db):
    _user(db)
    _login(web)
    page = web.get("/").text
    assert 'data-session-idle="1800"' in page and 'data-session-confirm="300"' in page
    assert "/static/session.js" in page


def test_przedluzenie_sesji_wymaga_tokenu(web, db, clock):
    _user(db)
    _login(web)
    token = _csrf(web.get("/"))
    assert web.post("/sesja/przedluz").status_code == 403
    clock.now = NOW + timedelta(minutes=33)
    assert web.post("/sesja/przedluz", headers={"X-CSRF-Token": token}).status_code == 204
    clock.now += timedelta(minutes=33)
    assert web.get("/").status_code == 200


def test_konto_dezaktywowane_traci_sesje(web, db):
    user = _user(db)
    _login(web)
    user.is_active = False
    db.flush()
    assert web.get("/").headers["location"] == "/login?wygasla=1"


# --- wylogowanie ----------------------------------------------------------------------------------


def test_wylogowanie(web, db):
    _user(db)
    _login(web)
    token = _csrf(web.get("/"))
    assert web.post("/logout").status_code == 403  # bez tokenu formularza
    response = web.post("/logout", data={"csrf_token": token})
    assert response.headers["location"] == "/login"
    assert db.scalars(select(UserSession)).first() is None
    assert web.get("/").headers["location"].startswith("/login")


# --- wymuszona zmiana hasła -----------------------------------------------------------------------


def test_wymuszona_zmiana_hasla_przed_praca(web, db):
    user = _user(db, must_change_password=True)
    assert _login(web).headers["location"] == "/zmiana-hasla"
    assert web.get("/").headers["location"] == "/zmiana-hasla"
    page = web.get("/zmiana-hasla")
    assert "Przed dalszą pracą ustaw własne hasło" in page.text
    response = web.post(
        "/zmiana-hasla",
        data={
            "csrf_token": _csrf(page),
            "current_password": GOOD,
            "new_password": "Nowe-bardzo-dlugie-haslo",
            "repeat_password": "Nowe-bardzo-dlugie-haslo",
        },
    )
    assert response.headers["location"] == "/"
    assert not user.must_change_password
    assert web.get("/").status_code == 200


@pytest.mark.parametrize(
    ("current", "new", "repeat", "message"),
    [
        (GOOD, "Nowe-bardzo-dlugie-haslo", "Inne-bardzo-dlugie-haslo", "różnią"),
        ("Zle-haslo-ale-dlugie", "Nowe-bardzo-dlugie-haslo", "Nowe-bardzo-dlugie-haslo", "Obecne"),
        (GOOD, "Krotkie-1", "Krotkie-1", "15 znaków"),
    ],
)
def test_zmiana_hasla_bledy(web, db, current, new, repeat, message):
    _user(db)
    _login(web)
    page = web.get("/zmiana-hasla")
    response = web.post(
        "/zmiana-hasla",
        data={
            "csrf_token": _csrf(page),
            "current_password": current,
            "new_password": new,
            "repeat_password": repeat,
        },
    )
    assert response.status_code == 400
    assert message in response.text


# --- role i dziennik ------------------------------------------------------------------------------


def test_strona_tylko_dla_roli(web_app, web, db):
    _user(db)
    _user(db, "admin", Role.ADMIN)
    _login(web)
    assert web.get("/tylko-admin").status_code == 403
    admin = _browser(web_app)
    _login(admin, "admin")
    assert admin.get("/tylko-admin").status_code == 200


def test_logowanie_w_dzienniku_bez_identyfikatora_sesji(web, db, clock):
    user = _user(db)
    _login(web)
    clock.now = NOW + timedelta(minutes=1)
    web.get("/")  # odświeżenie sesji – nie trafia do dziennika
    logs = db.scalars(select(AuditLog).where(AuditLog.table_name == "user_session")).all()
    assert [log.action for log in logs] == ["INSERT"]
    assert logs[0].user_id == user.id
    assert logs[0].changes["token_hash"] == [None, "***"]
    assert logs[0].changes["csrf_token"] == [None, "***"]
