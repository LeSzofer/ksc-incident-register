"""PIN Kierownika i weryfikacja danych użytkowników (FR-17; moduł 4c2).

Decyzje autora (KSC-notatki/DECYZJE-MODUL4.md, 13–15 i wcześniejsze):
- PIN: 6 cyfr, tylko skrót argon2; bez powtórzeń (000000) i ciągów (123456, 654321),
- ustawiany przy pierwszym logowaniu i po resecie przez Administratora; Kierownik może go zmienić,
- 5 błędnych PIN-ów → PIN zablokowany do resetu przez Administratora (konto działa dalej),
- Kierownik potwierdza PIN-em dane kontaktowe swoje i każdego Kierownika / Pracownika.
"""

from datetime import datetime

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services.deadlines import to_utc

PIN_LENGTH = 6
MAX_PIN_ATTEMPTS = 5
VERIFIABLE_ROLES = (Role.KIEROWNIK, Role.PRACOWNIK)  # osoby do raportów (art. 12 ust. 1 pkt 2–3)

_hasher = PasswordHasher()


class PinError(ValueError):
    """PIN odrzucony. Komunikat jest bezpieczny do pokazania użytkownikowi."""


def check_pin_policy(pin: str) -> None:
    if len(pin) != PIN_LENGTH or not all(c in "0123456789" for c in pin):
        raise ValueError(f"PIN to dokładnie {PIN_LENGTH} cyfr")
    steps = {int(b) - int(a) for a, b in zip(pin, pin[1:], strict=False)}
    if steps in ({0}, {1}, {-1}):
        raise ValueError("PIN jest zbyt prosty (te same cyfry albo kolejne cyfry po sobie)")


def _require_manager(user: User) -> None:
    if user.role is not Role.KIEROWNIK:
        raise PermissionError("PIN ma tylko Kierownik")


def set_pin(db: Session, user: User, pin: str) -> None:
    """Pierwszy PIN albo nowy po resecie przez Administratora."""
    _require_manager(user)
    if user.pin_hash is not None:
        raise ValueError("PIN jest już ustawiony – użyj „Zmień PIN”")
    check_pin_policy(pin)
    user.pin_hash, user.pin_failed_attempts = _hasher.hash(pin), 0
    db.flush()


def check_pin(db: Session, user: User, pin: str) -> None:
    """Sprawdza PIN Kierownika; liczy błędne próby, po 5 blokuje PIN."""
    _require_manager(user)
    if user.pin_hash is None:
        raise PinError("Najpierw ustaw PIN")
    if user.pin_failed_attempts >= MAX_PIN_ATTEMPTS:
        raise PinError("PIN zablokowany po błędnych próbach – poproś Administratora o reset PIN-u")
    try:
        _hasher.verify(user.pin_hash, pin)
    except VerificationError:
        user.pin_failed_attempts += 1
        db.flush()
        left = MAX_PIN_ATTEMPTS - user.pin_failed_attempts
        if left == 0:
            raise PinError("Błędny PIN – PIN zablokowany, poproś Administratora o reset") from None
        raise PinError(f"Błędny PIN (pozostało prób: {left})") from None
    user.pin_failed_attempts = 0
    db.flush()


def change_pin(db: Session, user: User, current_pin: str, new_pin: str) -> None:
    check_pin(db, user, current_pin)
    if new_pin == current_pin:
        raise ValueError("Nowy PIN musi być inny niż obecny")
    check_pin_policy(new_pin)
    user.pin_hash = _hasher.hash(new_pin)
    db.flush()


def verify_user(db: Session, manager: User, user: User, pin: str, *, now: datetime) -> None:
    """Kierownik potwierdza PIN-em dane kontaktowe użytkownika (także swoje)."""
    verify_users(db, manager, [user], pin, now=now)


def verify_users(db: Session, manager: User, users: list[User], pin: str, *, now: datetime) -> None:
    """Kilka osób jednym PIN-em (ocena F26): najpierw sprawdzenie wszystkich, potem PIN raz –
    potwierdza wszystkich albo nikogo."""
    if not users:
        raise ValueError("Zaznacz osoby, których dane potwierdzasz")
    for user in users:
        if user.role not in VERIFIABLE_ROLES:
            raise ValueError("Weryfikuje się tylko Kierowników i Pracowników")
        if not user.is_active:
            raise ValueError("Konto nieaktywne – najpierw je aktywuj")
    check_pin(db, manager, pin)
    moment = to_utc(now, "Moment weryfikacji")
    for user in users:
        user.verified_at, user.verified_by_id = moment, manager.id
    db.flush()
