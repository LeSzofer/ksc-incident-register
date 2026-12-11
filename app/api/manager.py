"""Strony Kierownika: PIN, weryfikacja danych użytkowników, odblokowanie kont (FR-13, FR-17; 4c2).

Wszystkie strony tylko dla roli Kierownik. PIN ustawia się przy pierwszym logowaniu i po resecie
przez Administratora – do tego czasu inne strony przekierowują na ustawienie PIN-u (deps.py).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import check_csrf, current_session, get_now, render, require_role
from app.db import get_db
from app.models import Role, User, UserSession
from app.services.auth import unlock
from app.services.verification import (
    VERIFIABLE_ROLES,
    change_pin,
    set_pin,
    verify_users,
)

router = APIRouter(
    prefix="/kierownik",
    include_in_schema=False,
    dependencies=[Depends(require_role(Role.KIEROWNIK))],
)

Db = Annotated[Session, Depends(get_db)]
Sess = Annotated[UserSession, Depends(current_session)]
Now = Annotated[datetime, Depends(get_now)]
Text = Annotated[str, Form()]


# --- PIN ------------------------------------------------------------------------------------------


@router.get("/pin")
def pin_page(request: Request, session: Sess):
    return render(request, "manager/pin.html", session, first=session.user.pin_hash is None)


@router.post("/pin", dependencies=[Depends(check_csrf)])
def pin_submit(
    request: Request,
    db: Db,
    session: Sess,
    new_pin: Text,
    repeat_pin: Text,
    current_pin: Annotated[str, Form()] = "",
):
    user, first = session.user, session.user.pin_hash is None
    try:
        if new_pin != repeat_pin:
            raise ValueError("Nowy PIN i jego powtórzenie się różnią")
        if first:
            set_pin(db, user, new_pin)
        else:
            change_pin(db, user, current_pin, new_pin)
    except ValueError as error:  # w tym PinError
        db.commit()  # licznik błędnych PIN-ów
        return render(
            request,
            "manager/pin.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            first=first,
            error=str(error),
        )
    db.commit()
    return RedirectResponse("/kierownik/uzytkownicy?info=pin", status.HTTP_303_SEE_OTHER)


# --- użytkownicy: weryfikacja i odblokowanie ------------------------------------------------------


def _users_page(request: Request, db: Session, session: UserSession, now: datetime, **context):
    users = db.scalars(
        select(User).where(User.is_active.is_(True)).order_by(User.role, User.last_name)
    ).all()
    return render(
        request,
        "manager/users.html",
        session,
        users=users,
        now=now,
        verifiable=VERIFIABLE_ROLES,
        **context,
    )


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nie ma takiego konta")
    return user


@router.get("/uzytkownicy")
def users_page(request: Request, db: Db, session: Sess, now: Now, info: str = ""):
    return _users_page(request, db, session, now, info=info)


@router.post("/uzytkownicy/potwierdz", dependencies=[Depends(check_csrf)])
def verify_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    pin: Text,
    user_ids: Annotated[list[int], Form()] = [],  # noqa: B006 – FastAPI kopiuje domyślną listę
):
    """Zaznaczone osoby potwierdzone jednym PIN-em (ocena F26)."""
    users = [_get_user(db, user_id) for user_id in user_ids]
    try:
        verify_users(db, session.user, users, pin, now=now)
    except ValueError as error:  # w tym PinError
        db.commit()  # licznik błędnych PIN-ów (potwierdzenia jeszcze nie zapisane)
        return _users_page(
            request, db, session, now, status_code=status.HTTP_400_BAD_REQUEST, error=str(error)
        )
    db.commit()
    return RedirectResponse("/kierownik/uzytkownicy?info=potwierdzono", status.HTTP_303_SEE_OTHER)


@router.post("/uzytkownicy/{user_id}/odblokuj", dependencies=[Depends(check_csrf)])
def unlock_submit(request: Request, db: Db, session: Sess, now: Now, user_id: int, reason: Text):
    user = _get_user(db, user_id)
    try:
        unlock(db, session.user, user, reason=reason)
    except ValueError as error:
        return _users_page(
            request, db, session, now, status_code=status.HTTP_400_BAD_REQUEST, error=str(error)
        )
    db.commit()
    return RedirectResponse("/kierownik/uzytkownicy?info=odblokowano", status.HTTP_303_SEE_OTHER)
