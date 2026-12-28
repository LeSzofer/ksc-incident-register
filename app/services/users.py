"""Konta użytkowników i podstawowe dane podmiotu – część Administratora (FR-13, FR-16; moduł 4c1).

Decyzje autora (KSC-notatki/DECYZJE-MODUL4.md, 9–12):
- Administrator zakłada konta, zmienia dane kontaktowe i rolę, dezaktywuje / aktywuje; login stały,
- hasło startowe i po resecie – generowane, pokazane raz Administratorowi,
- wielu Administratorów i Kierowników, ale zawsze co najmniej jeden aktywny Administrator
  i jeden aktywny Kierownik (gdy już jest – świeża instalacja zaczyna bez Kierownika),
- zmiana danych kontaktowych albo roli kasuje weryfikację Kierownika (FR-17).
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Entity, Role, User
from app.services.auth import generate_one_time_password, hash_password

# role, których ostatniej aktywnej osoby nie można dezaktywować ani przenieść do innej roli
_KEEP_ONE = {Role.ADMIN: "Administrator", Role.KIEROWNIK: "Kierownik"}
_CONTACT_LABELS = {
    "first_name": "imię",
    "last_name": "nazwisko",
    "phone": "telefon",
    "email": "e-mail",
}


def _check_contact(**fields: str) -> None:
    """Dane do raportów (art. 12 ust. 1 pkt 2–3 UKSC) – wszystkie wymagane."""
    missing = [_CONTACT_LABELS[k] for k, v in fields.items() if not v.strip()]
    if missing:
        raise ValueError("Uzupełnij: " + ", ".join(missing))
    if "@" not in fields["email"]:
        raise ValueError("Nieprawidłowy adres e-mail")


def create_user(
    db: Session,
    *,
    login: str,
    role: Role,
    first_name: str,
    last_name: str,
    phone: str,
    email: str,
) -> tuple[User, str]:
    """Nowe konto z hasłem jednorazowym (zwracanym tylko teraz) i wymuszoną zmianą hasła."""
    login = login.strip()
    if not login:
        raise ValueError("Podaj login")
    _check_contact(first_name=first_name, last_name=last_name, phone=phone, email=email)
    if db.scalars(select(User).where(func.lower(User.login) == login.lower())).first():
        raise ValueError(f"Login „{login}” jest już zajęty")
    password = generate_one_time_password()
    user = User(
        login=login,
        role=role,
        password_hash=hash_password(password),
        must_change_password=True,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        email=email,
    )
    db.add(user)
    db.flush()
    return user, password


def update_user(
    db: Session,
    user: User,
    *,
    role: Role,
    first_name: str,
    last_name: str,
    phone: str,
    email: str,
) -> None:
    """Dane kontaktowe i rola (login się nie zmienia)."""
    _check_contact(first_name=first_name, last_name=last_name, phone=phone, email=email)
    if role is not user.role:
        _keep_one(db, user)
        user.role = role
        user.verified_at = user.verified_by_id = None  # nowa rola – ponowna weryfikacja
        if role is not Role.KIEROWNIK:
            user.pin_hash, user.pin_failed_attempts = None, 0
    user.first_name, user.last_name, user.phone, user.email = first_name, last_name, phone, email
    db.flush()


def set_active(db: Session, user: User, active: bool) -> None:
    """Dezaktywacja (sesja wygasa przy następnym żądaniu) albo ponowna aktywacja."""
    if not active:
        _keep_one(db, user)
    user.is_active = active
    db.flush()


def reset_pin(db: Session, user: User) -> None:
    """Kierownik ustawi nowy PIN przy następnym logowaniu (FR-17)."""
    if user.role is not Role.KIEROWNIK:
        raise ValueError("PIN ma tylko Kierownik")
    user.pin_hash, user.pin_failed_attempts = None, 0
    db.flush()


def _keep_one(db: Session, leaving: User) -> None:
    if leaving.role not in _KEEP_ONE or not leaving.is_active:
        return
    # blokada w stałej kolejności – dwie osoby nie dezaktywują się nawzajem w tej samej chwili
    active = (
        select(User.id)
        .where(User.role == leaving.role, User.is_active.is_(True))
        .order_by(User.id)
        .with_for_update()
    )
    if not set(db.scalars(active)) - {leaving.id}:
        raise ValueError(f"Musi zostać co najmniej jeden aktywny {_KEEP_ONE[leaving.role]}")


def save_entity_basics(db: Session, *, name: str, address: str, nip: str) -> Entity:
    """Nazwa, adres siedziby, NIP (część Administratora); reszta profilu – Kierownik."""
    entity = db.get(Entity, 1) or Entity(id=1)
    if not name.strip() or not address.strip():
        raise ValueError("Podaj nazwę i adres siedziby")
    entity.name, entity.address, entity.nip = name.strip(), address.strip(), nip
    db.add(entity)
    db.flush()
    return entity
