"""Pierwsze konto Administratora przy instalacji (FR-16): python -m app.admin

W Dockerze:  docker compose exec app python -m app.admin
Działa tylko, gdy w bazie nie ma jeszcze żadnego Administratora – kolejne konta zakłada
Administrator w aplikacji. Hasło wpisuje się bez wyświetlania (getpass) i nie trafia nigdzie
poza skrót argon2 w bazie.
"""

from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role, User
from app.services.auth import hash_password


def create_first_admin(session: Session, **fields: str) -> User:
    """Zakłada pierwszego Administratora (bez commit). Pola: login, password, dane kontaktowe."""
    if session.scalars(select(User).where(User.role == Role.ADMIN)).first():
        raise RuntimeError("Administrator już istnieje – kolejne konta zakłada się w aplikacji")
    password = fields.pop("password")
    user = User(role=Role.ADMIN, password_hash=hash_password(password), **fields)
    session.add(user)
    session.flush()
    return user


def _ask(prompt: str) -> str:
    value = input(prompt).strip()
    while not value:
        value = input(f"(wymagane) {prompt}").strip()
    return value


if __name__ == "__main__":
    from app.db import get_sessionmaker

    print("Zakładanie pierwszego konta Administratora")
    fields = {
        "login": _ask("Login: "),
        "first_name": _ask("Imię: "),
        "last_name": _ask("Nazwisko: "),
        "phone": _ask("Telefon służbowy: "),
        "email": _ask("E-mail służbowy: "),
    }
    while True:
        password = getpass("Hasło (min. 15 znaków, w tym znak specjalny): ")
        if password != getpass("Powtórz hasło: "):
            print("Hasła się różnią – spróbuj ponownie.")
            continue
        try:
            with get_sessionmaker()() as db:
                create_first_admin(db, password=password, **fields)
                db.commit()
        except ValueError as error:  # polityka haseł – można spróbować jeszcze raz
            print(error)
            continue
        except RuntimeError as error:  # Administrator już jest
            raise SystemExit(str(error)) from None
        break
    print(f"Konto Administratora „{fields['login']}” utworzone.")
