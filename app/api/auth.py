"""Logowanie, wylogowanie, przedłużenie sesji i zmiana hasła (FR-13; moduł 4b)."""

import secrets
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    LOGIN_CSRF_COOKIE,
    SESSION_COOKIE,
    check_csrf,
    current_session,
    current_user,
    delete_cookie,
    get_now,
    render,
    same_token,
    set_cookie,
)
from app.db import get_db
from app.models import Entity, User, UserSession
from app.services.auth import AuthError, authenticate, change_password
from app.services.sessions import active_session, end_session, start_session

router = APIRouter(include_in_schema=False)

Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]


@router.get("/login")
def login_page(request: Request, db: Db, now: Now, wygasla: bool = False):
    token = request.cookies.get(SESSION_COOKIE)
    if token and active_session(db, token, now=now):  # np. druga karta – już zalogowany
        db.commit()
        return RedirectResponse("/", status.HTTP_303_SEE_OTHER)
    csrf = secrets.token_urlsafe(32)
    entity = db.get(Entity, 1)
    response = render(request, "login.html", csrf_token=csrf, expired=wygasla, entity=entity)
    set_cookie(response, LOGIN_CSRF_COOKIE, csrf)
    return response


@router.post("/login")
def login_submit(
    request: Request,
    db: Db,
    now: Now,
    login: Annotated[str, Form()],
    password: Annotated[str, Form()],
    csrf_token: Annotated[str, Form()],
):
    expected = request.cookies.get(LOGIN_CSRF_COOKIE, "")
    if not expected or not same_token(csrf_token, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Formularz wygasł – odśwież stronę")
    try:
        user = authenticate(db, login, password, now=now)
    except AuthError as error:
        db.commit()  # licznik nieudanych prób i ewentualna blokada
        return render(
            request,
            "login.html",
            status_code=status.HTTP_401_UNAUTHORIZED,
            csrf_token=expected,
            error=str(error),
            login=login,
            entity=db.get(Entity, 1),
        )
    db.info["user_id"] = user.id
    token = start_session(db, user, now=now)  # nowy identyfikator przy każdym logowaniu
    db.commit()
    target = "/zmiana-hasla" if user.must_change_password else "/"
    response = RedirectResponse(target, status.HTTP_303_SEE_OTHER)
    set_cookie(response, SESSION_COOKIE, token)
    delete_cookie(response, LOGIN_CSRF_COOKIE)
    return response


@router.post("/logout", dependencies=[Depends(check_csrf)])
def logout(request: Request, db: Db):
    end_session(db, request.cookies[SESSION_COOKIE])
    db.commit()
    response = RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    delete_cookie(response, SESSION_COOKIE)
    return response


@router.post("/sesja/przedluz", dependencies=[Depends(check_csrf)])
def extend_session() -> Response:
    """„Tak, pracuję dalej” – samo żądanie odświeża czas działania sesji."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/zmiana-hasla")
def password_page(
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[UserSession, Depends(current_session)],
):
    return render(request, "password_change.html", session, forced=user.must_change_password)


@router.post("/zmiana-hasla", dependencies=[Depends(check_csrf)])
def password_submit(
    request: Request,
    db: Db,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[UserSession, Depends(current_session)],
    current_password: Annotated[str, Form()],
    new_password: Annotated[str, Form()],
    repeat_password: Annotated[str, Form()],
):
    try:
        if new_password != repeat_password:
            raise ValueError("Nowe hasło i jego powtórzenie się różnią")
        change_password(db, user, current_password, new_password)
    except ValueError as error:  # w tym AuthError – złe obecne hasło; nic nie zostało zmienione
        return render(
            request,
            "password_change.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            forced=user.must_change_password,
            error=str(error),
        )
    db.commit()
    return RedirectResponse("/", status.HTTP_303_SEE_OTHER)
