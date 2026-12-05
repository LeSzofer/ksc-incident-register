"""Użytkownik (docs/PLAN.md: FR-13, FR-17; moduł 3d).

Dane kontaktowe to dane osoby zgłaszającej / do wyjaśnień z art. 12 ust. 1 pkt 2–3 UKSC.
Zmiana któregokolwiek z nich kasuje weryfikację Kierownika (FR-17).
Hasło i PIN – tylko jako skróty (argon2, moduł 4); jawnych wartości nie przechowujemy.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, String, false, func
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.models import Base

CONTACT_FIELDS = ("first_name", "last_name", "phone", "email")


class Role(StrEnum):
    ADMIN = "ADMIN"  # tylko konta i podstawowe dane podmiotu – bez wglądu w incydenty
    KIEROWNIK = "KIEROWNIK"
    PRACOWNIK = "PRACOWNIK"


class User(Base):
    __tablename__ = "app_user"  # „user” to słowo zastrzeżone w PostgreSQL

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, create_constraint=True))
    is_active: Mapped[bool] = mapped_column(default=True)
    # konto od Administratora / po resecie – najpierw zmiana hasła (decyzja autora 05.12)
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default=false())

    # art. 12 ust. 1 pkt 2–3 UKSC – dane służbowe
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(30))
    email: Mapped[str] = mapped_column(String(254))

    # FR-17 – potwierdzenie danych PIN-em Kierownika
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    pin_hash: Mapped[str | None] = mapped_column(String(255))  # tylko Kierownik
    pin_failed_attempts: Mapped[int] = mapped_column(default=0)

    # FR-13 – blokada po 5 nieudanych logowaniach
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    @validates(*CONTACT_FIELDS)
    def _contact_changed(self, key: str, value: str) -> str:
        value = value.strip()
        if getattr(self, key) != value:  # nowe dane wymagają ponownego potwierdzenia
            self.verified_at = None
            self.verified_by_id = None
        return value
