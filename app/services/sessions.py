"""Sesje logowania (FR-13; moduł 4b). Decyzje autora: KSC-notatki/DECYZJE-MODUL4.md.

- 1 h bez działania → przeglądarka pyta „Czy nadal pracujesz?”, 5 min na odpowiedź;
  po 65 min serwer i tak uznaje sesję za wygasłą (decyzja autora 05.12: 1 h zamiast 30 min),
- nowe logowanie kończy poprzednią sesję tego użytkownika,
- konto nieaktywne traci sesję od razu.
"""

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, UserSession
from app.services.deadlines import to_utc

IDLE_TIME = timedelta(hours=1)
CONFIRM_TIME = timedelta(minutes=5)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, user: User, *, now: datetime) -> str:
    """Zakłada sesję po udanym logowaniu; zwraca identyfikator do ciasteczka (tylko teraz)."""
    now = to_utc(now, "Moment logowania")
    end_user_sessions(db, user)  # jedna sesja na użytkownika (unikalny user_id)
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=_hash(token),
            csrf_token=secrets.token_urlsafe(32),
            created_at=now,
            last_activity=now,
        )
    )
    db.flush()
    return token


def end_user_sessions(db: Session, user: User) -> None:
    """Kończy sesję użytkownika: nowe logowanie albo reset hasła przez Administratora."""
    for old in db.scalars(select(UserSession).where(UserSession.user_id == user.id)):
        db.delete(old)
    db.flush()


def active_session(db: Session, token: str, *, now: datetime) -> UserSession | None:
    """Sesja dla identyfikatora z ciasteczka albo None; ważna sesja dostaje nowy czas działania."""
    now = to_utc(now, "Moment żądania")
    # blokada wiersza – wylogowanie w innej karcie w tej samej chwili to brak sesji, nie awaria
    query = select(UserSession).where(UserSession.token_hash == _hash(token)).with_for_update()
    found = db.scalars(query).first()
    if found is None:
        return None
    if now - found.last_activity >= IDLE_TIME + CONFIRM_TIME or not found.user.is_active:
        db.delete(found)
        db.flush()
        return None
    found.last_activity = now
    db.flush()
    return found


def end_session(db: Session, token: str) -> None:
    """Wylogowanie (przez ORM, żeby trafiło do dziennika zmian)."""
    found = db.scalars(select(UserSession).where(UserSession.token_hash == _hash(token))).first()
    if found is not None:
        db.delete(found)
        db.flush()
