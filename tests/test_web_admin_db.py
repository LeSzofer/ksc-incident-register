"""Panel Administratora w przeglądarce (moduł 4c1). Dane fikcyjne."""

import pytest
from sqlalchemy import select

import app.services.auth
import app.services.users
from app.models import AuditLog, Role, User
from tests.web import browser, csrf_of, login, make_entity, make_user, shown_password


@pytest.fixture
def admin_web(web, db):
    make_entity(db)
    make_user(db, "admin", Role.ADMIN)
    login(web, "admin")
    return web


def _token(web) -> str:
    return csrf_of(web.get("/admin/uzytkownicy"))


# znak „&” w HTML to „&amp;” – hasło musi działać tak, jak je widzi Administrator (błąd z CI)
TRICKY_PASSWORD = "Abc<def>ghijklmno&"


NEW = {
    "login": "enowak",
    "role": "PRACOWNIK",
    "first_name": "Ewa",
    "last_name": "Nowak",
    "phone": "+48 22 000 00 03",
    "email": "ewa.nowak@energosiec.example",
}


def test_nowe_konto_domyslnie_pracownik(admin_web):
    page = admin_web.get("/admin/uzytkownicy/nowy").text
    assert '<option value="PRACOWNIK" selected>' in page
    assert '<option value="ADMIN" >' in page


@pytest.mark.parametrize("role", [Role.PRACOWNIK, Role.KIEROWNIK])
def test_panel_tylko_dla_administratora(web, db, role):
    make_user(db, "inny", role, pin_hash="ustawiony" if role is Role.KIEROWNIK else None)
    login(web, "inny")
    for path in ("/admin/uzytkownicy", "/admin/uzytkownicy/nowy", "/admin/podmiot"):
        assert web.get(path).status_code == 403


def test_zalozenie_konta_i_haslo_pokazane_raz(web_app, admin_web, db, monkeypatch):
    monkeypatch.setattr(app.services.users, "generate_one_time_password", lambda: TRICKY_PASSWORD)
    data = NEW | {"csrf_token": _token(admin_web)}
    response = admin_web.post("/admin/uzytkownicy/nowy", data=data)
    assert response.status_code == 200
    assert "ghijklmno&amp;" in response.text  # w HTML zakodowane (ochrona przed XSS)
    password = shown_password(response)
    assert password == TRICKY_PASSWORD
    user = db.scalars(select(User).where(User.login == "enowak")).one()
    assert user.must_change_password
    assert password not in user.password_hash

    employee = browser(web_app)  # nowy użytkownik loguje się hasłem jednorazowym
    assert login(employee, "enowak", password).headers["location"] == "/zmiana-hasla"


def test_zalozenie_konta_bez_tokenu_odrzucone(admin_web, db):
    assert admin_web.post("/admin/uzytkownicy/nowy", data=NEW).status_code == 403
    assert db.scalars(select(User).where(User.login == "enowak")).first() is None


def test_blad_w_formularzu_zostawia_wpisane_dane(admin_web):
    data = NEW | {"email": "brak-malpy", "csrf_token": _token(admin_web)}
    response = admin_web.post("/admin/uzytkownicy/nowy", data=data)
    assert response.status_code == 400
    assert "Nieprawidłowy adres e-mail" in response.text
    assert 'value="Nowak"' in response.text


def test_edycja_konta(admin_web, db):
    user = make_user(db)
    data = NEW | {"role": "KIEROWNIK", "csrf_token": _token(admin_web)}
    response = admin_web.post(f"/admin/uzytkownicy/{user.id}", data=data)
    assert response.headers["location"].endswith("info=zapisano")
    assert user.role is Role.KIEROWNIK and user.last_name == "Nowak"
    assert user.login == "pracownik"  # login się nie zmienia


def test_reset_hasla(web_app, admin_web, db, monkeypatch):
    monkeypatch.setattr(app.services.auth, "generate_one_time_password", lambda: TRICKY_PASSWORD)
    user = make_user(db)
    response = admin_web.post(
        f"/admin/uzytkownicy/{user.id}/reset-hasla", data={"csrf_token": _token(admin_web)}
    )
    password = shown_password(response)
    assert user.must_change_password
    assert login(browser(web_app), "pracownik", password).headers["location"] == "/zmiana-hasla"


def test_dezaktywacja_konczy_sesje_uzytkownika(web_app, admin_web, db):
    user = make_user(db)
    employee = browser(web_app)
    login(employee)
    admin_web.post(
        f"/admin/uzytkownicy/{user.id}/aktywnosc",
        data={"active": "false", "csrf_token": _token(admin_web)},
    )
    assert not user.is_active
    assert employee.get("/").headers["location"] == "/login?wygasla=1"


def test_nie_mozna_dezaktywowac_ostatniego_administratora(admin_web, db):
    admin = db.scalars(select(User).where(User.login == "admin")).one()
    response = admin_web.post(
        f"/admin/uzytkownicy/{admin.id}/aktywnosc",
        data={"active": "false", "csrf_token": _token(admin_web)},
    )
    assert response.headers["location"].endswith("info=ostatni")
    assert admin.is_active
    page = admin_web.get(response.headers["location"]).text
    assert "musi zostać co najmniej jeden aktywny Administrator" in page


def test_reset_pinu_kierownika(admin_web, db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="x")
    response = admin_web.post(
        f"/admin/uzytkownicy/{manager.id}/reset-pinu", data={"csrf_token": _token(admin_web)}
    )
    assert response.headers["location"].endswith("info=pin")
    assert manager.pin_hash is None


def test_dane_podmiotu(admin_web, db):
    token = _token(admin_web)
    data = {"name": "EnergoSieć Testowa", "address": "ul. Przykładowa 1", "nip": "1234563219"}
    response = admin_web.post("/admin/podmiot", data=data | {"csrf_token": token})
    assert response.status_code == 400  # zła suma kontrolna NIP
    data |= {"nip": "1234563218"}
    response = admin_web.post("/admin/podmiot", data=data | {"csrf_token": token})
    assert response.headers["location"] == "/admin/podmiot?info=zapisano"
    assert "EnergoSieć Testowa" in admin_web.get("/admin/podmiot").text


def test_zmiany_administratora_w_dzienniku(admin_web, db):
    admin = db.scalars(select(User).where(User.login == "admin")).one()
    admin_web.post("/admin/uzytkownicy/nowy", data=NEW | {"csrf_token": _token(admin_web)})
    user = db.scalars(select(User).where(User.login == "enowak")).one()
    log = db.scalars(
        select(AuditLog).where(AuditLog.table_name == "app_user", AuditLog.record_id == user.id)
    ).one()
    assert log.action == "INSERT" and log.user_id == admin.id
    assert log.changes["password_hash"] == [None, "***"]
