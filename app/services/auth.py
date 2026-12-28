"""Hasła i logowanie (FR-13, NFR-04; moduł 4a). Decyzje autora: KSC-notatki/DECYZJE-MODUL4.md.

- hasło: min. 15 znaków i co najmniej jeden znak specjalny; przechowywany tylko skrót argon2id,
- 5 nieudanych prób → blokada na 30 min; wcześniej odblokowuje tylko Kierownik (z komentarzem),
- konto od Administratora i hasło po resecie – wymuszona zmiana przy pierwszym logowaniu.
"""

import secrets
import string
import threading
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services.deadlines import to_utc

MIN_PASSWORD_LENGTH = 15
MAX_FAILED_LOGINS = 5
LOCK_TIME = timedelta(minutes=30)

MAX_PARALLEL_HASHES = 4  # jedno sprawdzenie argon2 zajmuje 64 MB pamięci

_hash_slots = threading.BoundedSemaphore(MAX_PARALLEL_HASHES)
_hasher = PasswordHasher()  # argon2id z zalecanymi parametrami biblioteki
# skrót porównywany, gdy loginu nie ma – odpowiedź trwa tyle samo, więc czas nie zdradza kont
_DUMMY_HASH = _hasher.hash("konto-nie-istnieje-" + secrets.token_hex(8))


class AuthError(ValueError):
    """Logowanie odrzucone. Komunikat jest bezpieczny do pokazania użytkownikowi."""


def check_password_policy(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Hasło musi mieć co najmniej {MIN_PASSWORD_LENGTH} znaków")
    if all(c.isalnum() for c in password):
        raise ValueError("Hasło musi zawierać co najmniej jeden znak specjalny (np. ! ? # %)")


def hash_password(password: str) -> str:
    check_password_policy(password)
    return _hasher.hash(password)


def generate_one_time_password() -> str:
    """Hasło jednorazowe przy resecie przez Administratora – spełnia politykę haseł."""
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(MIN_PASSWORD_LENGTH))
    return core + secrets.choice("!?#%&*+-=@")


def authenticate(session: Session, login: str, password: str, *, now: datetime) -> User:
    """Sprawdza login i hasło; liczy nieudane próby i blokuje konto po 5.

    Wiersz konta jest zablokowany do końca transakcji – próby wysłane naraz liczą się po kolei,
    więc nie da się nimi ominąć limitu.
    """
    now = to_utc(now, "Moment logowania")
    user = session.scalars(
        select(User)
        .where(User.login == login.strip())
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if user is None or not user.is_active:
        _verify(_DUMMY_HASH, password)
        raise AuthError("Nieprawidłowy login lub hasło")
    if user.locked_until and user.locked_until > now:
        raise AuthError(
            "Konto zablokowane po nieudanych próbach logowania – spróbuj później "
            "albo zgłoś się osobiście do Kierownika"
        )
    if not _verify(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.failed_logins, user.locked_until = 0, now + LOCK_TIME
        session.flush()
        raise AuthError("Nieprawidłowy login lub hasło")

    user.failed_logins, user.locked_until = 0, None
    if _hasher.check_needs_rehash(user.password_hash):  # np. po zmianie parametrów argon2
        user.password_hash = _hasher.hash(password)
    session.flush()
    return user


def _verify(password_hash: str, password: str) -> bool:
    try:
        with _hash_slots:
            return _hasher.verify(password_hash, password)
    except VerificationError:
        return False


def change_password(session: Session, user: User, old_password: str, new_password: str) -> None:
    if not _verify(user.password_hash, old_password):
        raise AuthError("Obecne hasło jest nieprawidłowe")
    if new_password == old_password:
        raise ValueError("Nowe hasło musi być inne niż obecne")
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    session.flush()


def reset_password(session: Session, user: User) -> str:
    """Administrator resetuje hasło: zwraca hasło jednorazowe (pokazać raz), wymusza jego zmianę."""
    password = generate_one_time_password()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    session.flush()
    return password


def unlock(session: Session, actor: User, user: User, *, reason: str) -> None:
    """Odblokowanie przed upływem 30 min – tylko Kierownik, z powodem (trafia do dziennika)."""
    if actor.role is not Role.KIEROWNIK:
        raise PermissionError("Konto może odblokować tylko Kierownik")
    if not reason or not reason.strip():
        raise ValueError("Podaj powód odblokowania (np. osobiste stawiennictwo pracownika)")
    user.failed_logins, user.locked_until = 0, None
    session.info["audit_comment"] = reason.strip()
    try:
        session.flush()
    finally:
        session.info.pop("audit_comment", None)
