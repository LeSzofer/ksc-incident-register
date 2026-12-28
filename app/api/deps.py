"""Wspólne elementy stron HTML: zalogowany użytkownik, role, CSRF, szablony (moduł 4b).

- `current_session` – ważna sesja z ciasteczka (każde żądanie odświeża czas działania),
- `current_user` – jak wyżej, ale z wymuszoną zmianą hasła przed innymi stronami,
- `require_role(...)` – strona tylko dla wskazanych ról,
- `check_csrf` – formularz/żądanie musi nieść token sesji (pole `csrf_token`
  albo nagłówek `X-CSRF-Token`); NFR-05.
"""

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, object_session

from app.config import get_settings
from app.db import get_db
from app.help_texts import HELP, HELP_NAMES
from app.models import Entity, Role, User, UserSession
from app.services.display import audit_value, display_email, display_phone, local_time
from app.services.register import state_of
from app.services.sessions import CONFIRM_TIME, IDLE_TIME, active_session

SESSION_COOKIE = "ksc_session"
LOGIN_CSRF_COOKIE = "ksc_login_csrf"  # przed zalogowaniem nie ma sesji, więc token w ciasteczku
PASSWORD_CHANGE_PATHS = {"/zmiana-hasla", "/logout", "/sesja/przedluz"}
PIN_SETUP_PATH = "/kierownik/pin"
ENTITY_SETUP_PATH = "/admin/podmiot"

templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
templates.env.globals["ROLE_NAMES"] = {
    Role.ADMIN: "Administrator",
    Role.KIEROWNIK: "Kierownik",
    Role.PRACOWNIK: "Pracownik",
}


templates.env.filters["local"] = local_time
templates.env.filters["audit_value"] = audit_value
templates.env.filters["email"] = display_email  # domena z polskimi znakami
templates.env.filters["phone"] = display_phone  # jeden zapis numeru
templates.env.globals["HELP"] = HELP  # wyjaśnienia pól – ikonka (i), szablon _info.html
templates.env.globals["HELP_NAMES"] = HELP_NAMES  # nazwa pola w opisie ikonki
templates.env.globals["state_of"] = state_of  # kolor wiersza listy incydentów (moduł 5b)


class LoginRequired(Exception):  # noqa: N818 – to sygnał przekierowania, nie błąd
    def __init__(self, expired: bool) -> None:
        self.expired = expired


class SetupRequired(Exception):  # noqa: N818
    """Najpierw zmiana hasła albo ustawienie PIN-u – przekierowanie na `url`."""

    def __init__(self, url: str) -> None:
        self.url = url


def get_now() -> datetime:
    """Bieżący czas (UTC); w testach podmieniany."""
    return datetime.now(UTC)


def current_session(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    now: Annotated[datetime, Depends(get_now)],
) -> UserSession:
    token = request.cookies.get(SESSION_COOKIE)
    found = active_session(db, token, now=now) if token else None
    db.commit()  # nowy czas działania albo usunięta wygasła sesja
    if found is None:
        raise LoginRequired(expired=token is not None)
    db.info["user_id"] = found.user_id  # autor zmian w dzienniku
    return found


def current_user(
    request: Request, session: Annotated[UserSession, Depends(current_session)]
) -> User:
    user, path = session.user, request.url.path
    if user.must_change_password and path not in PASSWORD_CHANGE_PATHS:
        raise SetupRequired("/zmiana-hasla")
    needs_pin = user.role is Role.KIEROWNIK and user.pin_hash is None  # FR-17: PIN na starcie
    if needs_pin and path not in PASSWORD_CHANGE_PATHS | {PIN_SETUP_PATH}:
        raise SetupRequired(PIN_SETUP_PATH)
    # czysta instalacja: nazwa podmiotu na stronie logowania – Administrator wpisuje ją najpierw
    if (
        user.role is Role.ADMIN
        and path not in PASSWORD_CHANGE_PATHS | {ENTITY_SETUP_PATH}
        and object_session(session).get(Entity, 1) is None
    ):
        raise SetupRequired(ENTITY_SETUP_PATH)
    return user


def require_role(*roles: Role):
    """Zależność: strona tylko dla podanych ról (np. panel – tylko Administrator)."""

    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Brak uprawnień do tej strony")
        return user

    return check


def same_token(sent: object, expected: str) -> bool:
    return isinstance(sent, str) and secrets.compare_digest(sent.encode(), expected.encode())


async def check_csrf(
    request: Request, session: Annotated[UserSession, Depends(current_session)]
) -> None:
    sent = request.headers.get("X-CSRF-Token") or (await request.form()).get("csrf_token")
    if not same_token(sent, session.csrf_token):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Formularz wygasł lub jest nieprawidłowy – odśwież stronę"
        )


def set_cookie(response: Response, name: str, value: str) -> None:
    """Ciasteczko niedostępne dla JavaScriptu, tylko z tej witryny; bez daty – do zamknięcia
    przeglądarki (o wygaśnięciu sesji decyduje serwer)."""
    secure = get_settings().session_cookie_secure
    response.set_cookie(name, value, httponly=True, secure=secure, samesite="lax")


def delete_cookie(response: Response, name: str) -> None:
    """Te same atrybuty co w set_cookie – inaczej przeglądarka może zostawić ciasteczko Secure."""
    secure = get_settings().session_cookie_secure
    response.delete_cookie(name, httponly=True, secure=secure, samesite="lax")


def render(
    request: Request,
    name: str,
    session: UserSession | None = None,
    status_code: int = 200,
    **context,
):
    """Strona HTML; dla zalogowanego – dane do nagłówka, wylogowania i okna „1 h + 5 min”."""
    if session is not None:
        context.setdefault("entity", object_session(session).get(Entity, 1))
        context |= {
            "user": session.user,
            "csrf_token": session.csrf_token,
            "session_idle": int(IDLE_TIME.total_seconds()),
            "session_confirm": int(CONFIRM_TIME.total_seconds()),
        }
    return templates.TemplateResponse(request, name, context, status_code=status_code)
