"""Strony Kierownika w przeglądarce: PIN, weryfikacja, odblokowanie (moduł 4c2). Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Role
from app.services.verification import set_pin
from tests.web import NOW, csrf_of, login, make_entity, make_user

PIN = "468213"


@pytest.fixture
def manager(db):
    user = make_user(db, "kierownik", Role.KIEROWNIK)
    set_pin(db, user, PIN)
    return user


@pytest.fixture
def manager_web(web, manager):
    login(web, "kierownik")
    return web


def _token(web) -> str:
    return csrf_of(web.get("/kierownik/uzytkownicy"))


def test_kierownik_bez_pinu_najpierw_ustawia_pin(web, db):
    user = make_user(db, "kierownik", Role.KIEROWNIK)
    login(web, "kierownik")
    assert web.get("/").headers["location"] == "/kierownik/pin"
    page = web.get("/kierownik/pin")
    assert "Ustaw PIN" in page.text
    data = {"csrf_token": csrf_of(page), "new_pin": "123456", "repeat_pin": "123456"}
    assert web.post("/kierownik/pin", data=data).status_code == 400  # zbyt prosty
    data |= {"new_pin": PIN, "repeat_pin": PIN}
    assert web.post("/kierownik/pin", data=data).status_code == 303
    assert user.pin_hash is not None
    assert web.get("/").status_code == 200


def test_najpierw_haslo_potem_pin(web, db):
    make_user(db, "kierownik", Role.KIEROWNIK, must_change_password=True)
    assert login(web, "kierownik").headers["location"] == "/zmiana-hasla"
    assert web.get("/kierownik/pin").headers["location"] == "/zmiana-hasla"


@pytest.mark.parametrize("role", [Role.ADMIN, Role.PRACOWNIK])
def test_strony_tylko_dla_kierownika(web, db, role):
    make_entity(db)
    make_user(db, "inny", role)
    login(web, "inny")
    assert web.get("/kierownik/uzytkownicy").status_code == 403
    assert web.get("/kierownik/pin").status_code == 403


def test_zmiana_pinu(manager_web, manager):
    page = manager_web.get("/kierownik/pin")
    assert "Obecny PIN" in page.text
    data = {"csrf_token": csrf_of(page), "current_pin": PIN}
    data |= {"new_pin": "975310", "repeat_pin": "975310"}
    response = manager_web.post("/kierownik/pin", data=data)
    assert response.headers["location"] == "/kierownik/uzytkownicy?info=pin"


def test_potwierdzenie_danych_pracownika(manager_web, manager, db):
    employee = make_user(db)
    page = manager_web.get("/kierownik/uzytkownicy").text
    assert "+48 22 000 00 01" in page and "niepotwierdzone" in page
    second = make_user(db, "drugi")
    response = manager_web.post(  # kilka osób jednym PIN-em (ocena F26)
        "/kierownik/uzytkownicy/potwierdz",
        data={"pin": PIN, "csrf_token": _token(manager_web), "user_ids": [employee.id, second.id]},
    )
    assert response.headers["location"] == "/kierownik/uzytkownicy?info=potwierdzono"
    assert employee.verified_by_id == manager.id and second.verified_by_id == manager.id
    assert "potwierdzone 05.12.2026 10:00" in manager_web.get("/kierownik/uzytkownicy").text


def test_bledny_pin_liczony_mimo_bledu(manager_web, manager, db):
    employee = make_user(db)
    response = manager_web.post(
        "/kierownik/uzytkownicy/potwierdz",
        data={"pin": "111222", "csrf_token": _token(manager_web), "user_ids": [employee.id]},
    )
    assert response.status_code == 400
    assert "pozostało prób: 4" in response.text
    assert manager.pin_failed_attempts == 1
    assert not employee.is_verified


def test_potwierdzenie_bez_zaznaczenia(manager_web, manager, db):
    response = manager_web.post(
        "/kierownik/uzytkownicy/potwierdz", data={"pin": PIN, "csrf_token": _token(manager_web)}
    )
    assert response.status_code == 400 and "Zaznacz osoby" in response.text
    assert manager.pin_failed_attempts == 0  # PIN nie był nawet sprawdzany


def test_odblokowanie_z_powodem_w_dzienniku(manager_web, db):
    employee = make_user(db, locked_until=NOW + timedelta(minutes=30))
    token = _token(manager_web)
    assert "Zablokowane do 05.12.2026 10:30" in manager_web.get("/kierownik/uzytkownicy").text
    path = f"/kierownik/uzytkownicy/{employee.id}/odblokuj"
    assert manager_web.post(path, data={"reason": " ", "csrf_token": token}).status_code == 400
    reason = "Osobiste stawiennictwo, dowód sprawdzony"
    response = manager_web.post(path, data={"reason": reason, "csrf_token": token})
    assert response.headers["location"] == "/kierownik/uzytkownicy?info=odblokowano"
    assert employee.locked_until is None
    log = db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == "app_user", AuditLog.record_id == employee.id)
        .order_by(AuditLog.id.desc())
    ).first()
    assert log.comment == reason


def test_reset_pinu_przez_administratora_wymusza_nowy(manager_web, manager, db):
    manager.pin_hash = None  # jak po resecie przez Administratora (4c1)
    db.flush()
    assert manager_web.get("/").headers["location"] == "/kierownik/pin"
