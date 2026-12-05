"""Konta i podstawowe dane podmiotu – część Administratora (moduł 4c1). Dane fikcyjne."""

from datetime import UTC, datetime

import pytest

from app.models import Entity, Role
from app.services.auth import authenticate, hash_password
from app.services.users import (
    create_user,
    reset_pin,
    save_entity_basics,
    set_active,
    update_user,
)
from tests.web import NOW, make_user

CONTACT = {
    "first_name": "Ewa",
    "last_name": "Nowak",
    "phone": "+48 22 000 00 03",
    "email": "ewa.nowak@energosiec.example",
}


def test_nowe_konto_z_haslem_jednorazowym(db):
    user, password = create_user(db, login=" enowak ", role=Role.PRACOWNIK, **CONTACT)
    assert user.login == "enowak"
    assert user.must_change_password
    assert not user.is_verified
    assert authenticate(db, "enowak", password, now=NOW) is user


def test_login_zajety_bez_wzgledu_na_wielkosc_liter(db):
    make_user(db, "enowak")
    with pytest.raises(ValueError, match="zajęty"):
        create_user(db, login="ENowak", role=Role.PRACOWNIK, **CONTACT)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [("last_name", "  ", "nazwisko"), ("phone", "", "telefon"), ("email", "brak-malpy", "e-mail")],
)
def test_dane_kontaktowe_wymagane(db, field, value, message):
    with pytest.raises(ValueError, match=message):
        create_user(db, login="enowak", role=Role.PRACOWNIK, **CONTACT | {field: value})


def test_zmiana_danych_kasuje_weryfikacje(db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK)
    user = make_user(db, verified_at=datetime(2026, 12, 1, tzinfo=UTC))
    user.verified_by_id = manager.id
    update_user(db, user, role=Role.PRACOWNIK, **CONTACT)
    assert not user.is_verified and user.verified_by_id is None


def test_zmiana_roli_kasuje_weryfikacje_i_pin(db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK, pin_hash=hash_password("PIN-tylko-test-1"))
    manager.verified_at = datetime(2026, 12, 1, tzinfo=UTC)
    make_user(db, "kierownik2", Role.KIEROWNIK)  # nie jest ostatnim Kierownikiem
    contact = {k: getattr(manager, k) for k in CONTACT}  # dane bez zmian – zmienia się tylko rola
    update_user(db, manager, role=Role.PRACOWNIK, **contact)
    assert manager.role is Role.PRACOWNIK
    assert not manager.is_verified
    assert manager.pin_hash is None


def test_ostatni_aktywny_administrator_zostaje(db):
    admin = make_user(db, "admin", Role.ADMIN)
    contact = {k: getattr(admin, k) for k in CONTACT}
    with pytest.raises(ValueError, match="co najmniej jeden aktywny Administrator"):
        set_active(db, admin, False)
    with pytest.raises(ValueError, match="co najmniej jeden aktywny Administrator"):
        update_user(db, admin, role=Role.KIEROWNIK, **contact)
    assert admin.is_active and admin.role is Role.ADMIN

    make_user(db, "admin2", Role.ADMIN)  # drugi Administrator – teraz wolno
    set_active(db, admin, False)
    assert not admin.is_active


def test_ostatni_aktywny_kierownik_zostaje(db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK)
    contact = {k: getattr(manager, k) for k in CONTACT}
    with pytest.raises(ValueError, match="co najmniej jeden aktywny Kierownik"):
        set_active(db, manager, False)
    with pytest.raises(ValueError, match="co najmniej jeden aktywny Kierownik"):
        update_user(db, manager, role=Role.PRACOWNIK, **contact)

    make_user(db, "kierownik2", Role.KIEROWNIK)
    set_active(db, manager, False)
    assert not manager.is_active
    set_active(db, make_user(db), False)  # Pracownika – bez ograniczeń


def test_reset_pinu_tylko_kierownik(db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="x", pin_failed_attempts=5)
    reset_pin(db, manager)
    assert manager.pin_hash is None and manager.pin_failed_attempts == 0
    with pytest.raises(ValueError, match="tylko Kierownik"):
        reset_pin(db, make_user(db))


def test_podstawowe_dane_podmiotu(db):
    entity = save_entity_basics(
        db, name="EnergoSieć Testowa sp. z o.o.", address="ul. Przykładowa 1", nip="123-456-32-18"
    )
    assert entity.nip == "1234563218"
    save_entity_basics(db, name="EnergoSieć Testowa S.A.", address="ul. Inna 2", nip="1234563218")
    assert db.get(Entity, 1).name == "EnergoSieć Testowa S.A."
    with pytest.raises(ValueError):
        save_entity_basics(db, name="X", address="Y", nip="1234563219")  # zła suma kontrolna
