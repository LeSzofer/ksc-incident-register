"""PIN Kierownika i weryfikacja danych użytkowników (moduł 4c2). Dane fikcyjne."""

import pytest

from app.models import Role
from app.services.verification import (
    PinError,
    change_pin,
    check_pin,
    check_pin_policy,
    set_pin,
    verify_users,
)
from tests.web import NOW, make_user

PIN = "468213"


def _manager(db, login="kierownik"):
    manager = make_user(db, login, Role.KIEROWNIK)
    set_pin(db, manager, PIN)
    return manager


@pytest.mark.parametrize(
    ("pin", "message"),
    [
        ("12345", "dokładnie 6 cyfr"),
        ("12a456", "dokładnie 6 cyfr"),
        ("４６８２１３", "dokładnie 6 cyfr"),  # cyfry pełnej szerokości – tylko 0–9
        ("000000", "zbyt prosty"),
        ("123456", "zbyt prosty"),
        ("654321", "zbyt prosty"),
        ("468213", None),
        ("112233", None),
    ],
)
def test_polityka_pinu(pin, message):
    if message is None:
        check_pin_policy(pin)
    else:
        with pytest.raises(ValueError, match=message):
            check_pin_policy(pin)


def test_pin_tylko_jako_skrot_i_tylko_kierownik(db):
    manager = _manager(db)
    assert manager.pin_hash.startswith("$argon2id$") and PIN not in manager.pin_hash
    with pytest.raises(PermissionError):
        set_pin(db, make_user(db), PIN)
    with pytest.raises(ValueError, match="już ustawiony"):
        set_pin(db, manager, "975310")


def test_piec_bledow_blokuje_pin_do_resetu(db):
    manager = _manager(db)
    for left in (4, 3, 2, 1):
        with pytest.raises(PinError, match=f"pozostało prób: {left}"):
            check_pin(db, manager, "111222")
    with pytest.raises(PinError, match="PIN zablokowany"):
        check_pin(db, manager, "111222")
    with pytest.raises(PinError, match="zablokowany"):
        check_pin(db, manager, PIN)  # nawet dobry PIN


def test_dobry_pin_zeruje_licznik(db):
    manager = _manager(db)
    with pytest.raises(PinError):
        check_pin(db, manager, "111222")
    check_pin(db, manager, PIN)
    assert manager.pin_failed_attempts == 0


def test_zmiana_pinu(db):
    manager = _manager(db)
    with pytest.raises(PinError, match="Błędny PIN"):
        change_pin(db, manager, "111222", "975310")
    with pytest.raises(ValueError, match="inny niż obecny"):
        change_pin(db, manager, PIN, PIN)
    change_pin(db, manager, PIN, "975310")
    check_pin(db, manager, "975310")


def test_weryfikacja_pracownika_i_siebie(db):
    manager = _manager(db)
    employee = make_user(db)
    verify_users(db, manager, [employee], PIN, now=NOW)
    assert employee.verified_at == NOW and employee.verified_by_id == manager.id
    verify_users(db, manager, [manager], PIN, now=NOW)
    assert manager.is_verified


def test_weryfikacja_wymaga_dobrego_pinu(db):
    manager = _manager(db)
    employee = make_user(db)
    with pytest.raises(PinError):
        verify_users(db, manager, [employee], "111222", now=NOW)
    assert not employee.is_verified
    assert manager.pin_failed_attempts == 1


def test_administratora_i_nieaktywnych_sie_nie_weryfikuje(db):
    manager = _manager(db)
    with pytest.raises(ValueError, match="tylko Kierowników i Pracowników"):
        verify_users(db, manager, [make_user(db, "admin", Role.ADMIN)], PIN, now=NOW)
    inactive = make_user(db, is_active=False)
    with pytest.raises(ValueError, match="nieaktywne"):
        verify_users(db, manager, [inactive], PIN, now=NOW)


def test_zmiana_danych_po_weryfikacji_ja_kasuje(db):
    manager = _manager(db)
    employee = make_user(db)
    verify_users(db, manager, [employee], PIN, now=NOW)
    employee.phone = "+48 22 000 00 99"
    assert not employee.is_verified
