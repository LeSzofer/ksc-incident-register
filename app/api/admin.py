"""Panel Administratora: konta użytkowników i podstawowe dane podmiotu (FR-13; moduł 4c1).

Wszystkie strony tylko dla roli Administrator; każda zmiana trafia do dziennika zmian.
Administrator nie ma wglądu w incydenty, notatki ani raporty.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import check_csrf, current_session, get_now, render, require_role
from app.db import get_db
from app.models import Entity, Role, User, UserSession
from app.services.auth import reset_password
from app.services.sessions import end_user_sessions
from app.services.users import create_user, reset_pin, save_entity_basics, set_active, update_user

router = APIRouter(
    prefix="/admin", include_in_schema=False, dependencies=[Depends(require_role(Role.ADMIN))]
)

Db = Annotated[Session, Depends(get_db)]
Sess = Annotated[UserSession, Depends(current_session)]
Text = Annotated[str, Form()]


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nie ma takiego konta")
    return user


def _back(user_id: int, message: str) -> RedirectResponse:
    url = f"/admin/uzytkownicy/{user_id}?info={message}"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


# --- lista i nowe konto ---------------------------------------------------------------------------


@router.get("/uzytkownicy")
def users_page(request: Request, db: Db, session: Sess, now: Annotated[datetime, Depends(get_now)]):
    users = db.scalars(select(User).order_by(User.is_active.desc(), User.last_name)).all()
    return render(request, "admin/users.html", session, users=users, now=now)


@router.get("/uzytkownicy/nowy")
def new_user_page(request: Request, session: Sess):
    return render(request, "admin/user_form.html", session, edited=None, form={})


@router.post("/uzytkownicy/nowy", dependencies=[Depends(check_csrf)])
def new_user_submit(
    request: Request,
    db: Db,
    session: Sess,
    login: Text,
    role: Annotated[Role, Form()],
    first_name: Text,
    last_name: Text,
    phone: Text,
    email: Text,
):
    form = {"login": login, "role": role, "first_name": first_name, "last_name": last_name}
    form |= {"phone": phone, "email": email}
    try:
        user, password = create_user(db, **form)
    except ValueError as error:
        return render(
            request,
            "admin/user_form.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            edited=None,
            form=form,
            error=str(error),
        )
    db.commit()
    return render(request, "admin/password_once.html", session, shown_for=user, password=password)


# --- edycja konta ---------------------------------------------------------------------------------


@router.get("/uzytkownicy/{user_id}")
def edit_user_page(request: Request, db: Db, session: Sess, user_id: int, info: str = ""):
    user = _get_user(db, user_id)
    return render(request, "admin/user_form.html", session, edited=user, form=user, info=info)


@router.post("/uzytkownicy/{user_id}", dependencies=[Depends(check_csrf)])
def edit_user_submit(
    request: Request,
    db: Db,
    session: Sess,
    user_id: int,
    role: Annotated[Role, Form()],
    first_name: Text,
    last_name: Text,
    phone: Text,
    email: Text,
):
    user = _get_user(db, user_id)
    form = {"role": role, "first_name": first_name, "last_name": last_name}
    form |= {"phone": phone, "email": email}
    try:
        update_user(db, user, **form)
    except ValueError as error:
        db.rollback()
        return render(
            request,
            "admin/user_form.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            edited=user,
            form=form | {"login": user.login},
            error=str(error),
        )
    db.commit()
    return _back(user_id, "zapisano")


@router.post("/uzytkownicy/{user_id}/reset-hasla", dependencies=[Depends(check_csrf)])
def reset_password_submit(request: Request, db: Db, session: Sess, user_id: int):
    user = _get_user(db, user_id)
    password = reset_password(db, user)
    if user.id != session.user_id:  # np. po przejęciu konta – stara sesja nie może działać dalej
        end_user_sessions(db, user)
    db.commit()
    return render(request, "admin/password_once.html", session, shown_for=user, password=password)


@router.post("/uzytkownicy/{user_id}/reset-pinu", dependencies=[Depends(check_csrf)])
def reset_pin_submit(db: Db, user_id: int):
    user = _get_user(db, user_id)
    try:
        reset_pin(db, user)
    except ValueError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    db.commit()
    return _back(user_id, "pin")


@router.post("/uzytkownicy/{user_id}/aktywnosc", dependencies=[Depends(check_csrf)])
def activity_submit(db: Db, user_id: int, active: Annotated[bool, Form()]):
    user = _get_user(db, user_id)
    try:
        set_active(db, user, active)
    except ValueError:  # jedyny przypadek: ostatni aktywny Administrator / Kierownik
        return _back(user_id, "ostatni")
    db.commit()
    return _back(user_id, "aktywne" if active else "nieaktywne")


# --- podstawowe dane podmiotu ---------------------------------------------------------------------


@router.get("/podmiot")
def entity_page(request: Request, db: Db, session: Sess, info: str = ""):
    return render(request, "admin/entity.html", session, entity=db.get(Entity, 1), info=info)


@router.post("/podmiot", dependencies=[Depends(check_csrf)])
def entity_submit(request: Request, db: Db, session: Sess, name: Text, address: Text, nip: Text):
    try:
        save_entity_basics(db, name=name, address=address, nip=nip)
    except ValueError as error:
        db.rollback()
        form = {"name": name, "address": address, "nip": nip}
        return render(
            request,
            "admin/entity.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            entity=form,
            error=str(error),
        )
    db.commit()
    return RedirectResponse("/admin/podmiot?info=zapisano", status.HTTP_303_SEE_OTHER)
