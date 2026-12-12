"""Logowanie w przeglądarce, sesja 1 h + 5 min, CSRF, nagłówki, role (moduł 4b). Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.api.deps import SESSION_COOKIE
from app.models import AuditLog, Role, UserSession
from tests.web import GOOD, NOW, browser, make_entity
from tests.web import csrf_of as _csrf
from tests.web import login as _login
from tests.web import make_user as _user

# --- bez logowania --------------------------------------------------------------------------------


def test_strona_glowna_wymaga_logowania(web):
    response = web.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_zadanie_fetch_bez_sesji_dostaje_401(web):
    response = web.get("/", headers={"accept": "*/*"})
    assert response.status_code == 401  # session.js po 401 sam przechodzi na stronę logowania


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
    assert "Jan Kowalski<small>Pracownik</small>" in page.text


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
    other = browser(web_app)
    _login(other)
    assert other.get("/").status_code == 200
    response = web.get("/")
    assert response.headers["location"] == "/login?wygasla=1"


# --- sesja 1 h + 5 min ----------------------------------------------------------------------------


def test_sesja_wygasa_po_65_minutach_bez_dzialania(web, db, clock):
    _user(db)
    _login(web)
    clock.now = NOW + timedelta(minutes=64)
    assert web.get("/").status_code == 200  # działanie odświeża sesję
    clock.now += timedelta(minutes=64)
    assert web.get("/").status_code == 200
    clock.now += timedelta(minutes=65)
    response = web.get("/")
    assert response.headers["location"] == "/login?wygasla=1"
    assert db.scalars(select(UserSession)).first() is None


def test_strona_przekazuje_czasy_do_okna_ostrzezenia(web, db):
    _user(db)
    _login(web)
    page = web.get("/").text
    assert 'data-session-idle="3600"' in page and 'data-session-confirm="300"' in page
    assert "/static/session.js" in page


def test_przedluzenie_sesji_wymaga_tokenu(web, db, clock):
    _user(db)
    _login(web)
    token = _csrf(web.get("/"))
    assert web.post("/sesja/przedluz").status_code == 403
    clock.now = NOW + timedelta(minutes=63)
    assert web.post("/sesja/przedluz", headers={"X-CSRF-Token": token}).status_code == 204
    clock.now += timedelta(minutes=63)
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
    make_entity(db)
    _user(db)
    _user(db, "admin", Role.ADMIN)
    _login(web)
    assert web.get("/admin/uzytkownicy").status_code == 403
    admin = browser(web_app)
    _login(admin, "admin")
    assert admin.get("/admin/uzytkownicy").status_code == 200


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
