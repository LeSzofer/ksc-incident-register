"""Hasła, logowanie, blokada, reset i odblokowanie (moduł 4a). Dane fikcyjne."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.admin import create_first_admin
from app.models import AuditLog, Role, User
from app.services.auth import (
    AuthError,
    authenticate,
    change_password,
    check_password_policy,
    generate_one_time_password,
    hash_password,
    reset_password,
    unlock,
)

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
GOOD = "Bardzo-dlugie-haslo-1"


def _user(db, login="pracownik", role=Role.PRACOWNIK, password=GOOD) -> User:
    user = User(
        login=login,
        password_hash=hash_password(password),
        role=role,
        first_name="Jan",
        last_name="Kowalski",
        phone="+48 22 000 00 01",
        email=f"{login}@energosiec.example",
    )
    db.add(user)
    db.flush()
    return user


# --- polityka haseł (decyzja autora: min. 15 znaków + znak specjalny) ----------------------------


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("Krotkie-1", "co najmniej 15 znaków"),
        ("BardzoDlugieHaslo1", "znak specjalny"),
        ("bardzo dlugie haslo", None),  # spacja to też znak specjalny
    ],
)
def test_polityka_hasel(password, message):
    if message is None:
        check_password_policy(password)
    else:
        with pytest.raises(ValueError, match=message):
            check_password_policy(password)


def test_haslo_jednorazowe_spelnia_polityke_i_jest_losowe():
    passwords = {generate_one_time_password() for _ in range(20)}
    assert len(passwords) == 20
    for password in passwords:
        check_password_policy(password)


def test_w_bazie_tylko_skrot_argon2(db):
    user = _user(db)
    assert user.password_hash.startswith("$argon2id$")
    assert GOOD not in user.password_hash


# --- logowanie i blokada --------------------------------------------------------------------------


def test_poprawne_logowanie(db):
    user = _user(db)
    assert authenticate(db, " pracownik ", GOOD, now=NOW) is user


def test_bledne_haslo_i_nieznany_login_daja_ten_sam_komunikat(db):
    _user(db)
    with pytest.raises(AuthError) as wrong_password:
        authenticate(db, "pracownik", "Zle-haslo-ale-dlugie", now=NOW)
    with pytest.raises(AuthError) as unknown_login:
        authenticate(db, "nie-ma-takiego", GOOD, now=NOW)
    assert str(wrong_password.value) == str(unknown_login.value)  # nie zdradza, które konta są


def test_piec_nieudanych_prob_blokuje_na_30_minut(db):
    user = _user(db)
    for _ in range(5):
        with pytest.raises(AuthError):
            authenticate(db, "pracownik", "Zle-haslo-ale-dlugie", now=NOW)
    assert user.locked_until == NOW + timedelta(minutes=30)
    with pytest.raises(AuthError, match="zablokowane"):
        authenticate(db, "pracownik", GOOD, now=NOW + timedelta(minutes=29))  # nawet dobre hasło
    assert authenticate(db, "pracownik", GOOD, now=NOW + timedelta(minutes=31)) is user
    assert user.failed_logins == 0


def test_udane_logowanie_zeruje_licznik(db):
    user = _user(db)
    for _ in range(4):
        with pytest.raises(AuthError):
            authenticate(db, "pracownik", "Zle-haslo-ale-dlugie", now=NOW)
    authenticate(db, "pracownik", GOOD, now=NOW)
    assert user.failed_logins == 0


def test_konto_nieaktywne_nie_loguje(db):
    user = _user(db)
    user.is_active = False
    with pytest.raises(AuthError, match="Nieprawidłowy login lub hasło"):
        authenticate(db, "pracownik", GOOD, now=NOW)


# --- zmiana i reset hasła -------------------------------------------------------------------------


def test_zmiana_hasla(db):
    user = _user(db)
    user.must_change_password = True
    change_password(db, user, GOOD, "Nowe-bardzo-dlugie-haslo")
    assert not user.must_change_password
    assert authenticate(db, "pracownik", "Nowe-bardzo-dlugie-haslo", now=NOW) is user


def test_zmiana_hasla_wymaga_obecnego_i_nowego_innego(db):
    user = _user(db)
    with pytest.raises(AuthError, match="Obecne hasło"):
        change_password(db, user, "Zle-haslo-ale-dlugie", "Nowe-bardzo-dlugie-haslo")
    with pytest.raises(ValueError, match="inne niż obecne"):
        change_password(db, user, GOOD, GOOD)
    with pytest.raises(ValueError, match="15 znaków"):
        change_password(db, user, GOOD, "Krotkie-1")


def test_reset_przez_administratora_wymusza_zmiane(db):
    user = _user(db)
    one_time = reset_password(db, user)
    assert user.must_change_password
    assert authenticate(db, "pracownik", one_time, now=NOW) is user
    with pytest.raises(AuthError):
        authenticate(db, "pracownik", GOOD, now=NOW)  # stare hasło już nie działa


# --- odblokowanie (tylko Kierownik, z powodem w dzienniku) ----------------------------------------


def test_kierownik_odblokowuje_z_powodem_w_dzienniku(db):
    manager = _user(db, "kierownik", Role.KIEROWNIK)
    user = _user(db)
    user.failed_logins, user.locked_until = 0, NOW + timedelta(minutes=30)
    db.flush()
    unlock(db, manager, user, reason="Osobiste stawiennictwo, dowód sprawdzony")
    assert user.locked_until is None
    log = db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == "app_user", AuditLog.record_id == user.id)
        .order_by(AuditLog.id.desc())
    ).first()
    assert log.comment == "Osobiste stawiennictwo, dowód sprawdzony"
    assert "audit_comment" not in db.info  # komentarz nie przecieka do kolejnych zapisów


@pytest.mark.parametrize("role", [Role.ADMIN, Role.PRACOWNIK])
def test_tylko_kierownik_odblokowuje(db, role):
    actor = _user(db, "inny", role)
    user = _user(db)
    with pytest.raises(PermissionError, match="tylko Kierownik"):
        unlock(db, actor, user, reason="powód")


def test_odblokowanie_wymaga_powodu(db):
    manager = _user(db, "kierownik", Role.KIEROWNIK)
    with pytest.raises(ValueError, match="powód"):
        unlock(db, manager, _user(db), reason="  ")


# --- pierwsze konto Administratora ----------------------------------------------------------------


def _admin_fields(**extra):
    return {
        "login": "admin",
        "password": GOOD,
        "first_name": "Adam",
        "last_name": "Administrator",
        "phone": "+48 22 000 00 10",
        "email": "admin@energosiec.example",
    } | extra


def test_pierwszy_administrator(db):
    admin = create_first_admin(db, **_admin_fields())
    assert admin.role is Role.ADMIN
    assert not admin.must_change_password  # sam ustawił hasło
    assert authenticate(db, "admin", GOOD, now=NOW) is admin


def test_drugiego_administratora_polecenie_nie_zaklada(db):
    create_first_admin(db, **_admin_fields())
    with pytest.raises(RuntimeError, match="już istnieje"):
        create_first_admin(db, **_admin_fields(login="admin2"))


def test_slabe_haslo_administratora_odrzucone(db):
    with pytest.raises(ValueError, match="15 znaków"):
        create_first_admin(db, **_admin_fields(password="Krotkie-1"))
    assert db.scalars(select(User)).all() == []
