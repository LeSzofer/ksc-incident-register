"""Sesja zalogowanego użytkownika (FR-13; moduł 4b). Decyzje autora: DECYZJE-MODUL4.md.

Przeglądarka dostaje tylko losowy identyfikator (ciasteczko); w bazie jest jego skrót SHA-256,
więc wyciek bazy nie daje gotowych sesji. Jeden użytkownik = jedna sesja.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base
from app.models.user import User


class UserSession(Base):
    __tablename__ = "user_session"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))  # ochrona formularzy (NFR-05)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_activity: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()
