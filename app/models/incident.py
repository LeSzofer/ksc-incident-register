"""Incydent i historia zmian statusu (docs/PLAN.md: FR-01, FR-05, model danych; moduł 3b).

Wszystkie momenty w czasie są zapisywane jako timestamptz (UTC), wyświetlane w czasie polskim.
Raporty, klasyfikacja, użytkownicy i dziennik zmian – kolejne porcje (3c, 3d).
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base
from app.services.breach import BreachRisk
from app.services.incident_workflow import IncidentStatus
from app.services.notes import NoteKind


def _status(name: str) -> Enum:
    # osobna nazwa na kolumnę – inaczej dwa ograniczenia CHECK w jednej tabeli miałyby tę samą nazwę
    return Enum(IncidentStatus, native_enum=False, create_constraint=True, name=name)


class IncidentCounter(Base):
    """Licznik numerów INC-RRRR-NNNN – osobno dla każdego roku."""

    __tablename__ = "incident_counter"

    year: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    last_number: Mapped[int]


class Incident(Base):
    __tablename__ = "incident"
    __table_args__ = (
        CheckConstraint(
            "occurred_at IS NULL OR occurred_at <= detected_at", name="occurred_before_detected"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(13), unique=True)  # INC-RRRR-NNNN
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[IncidentStatus] = mapped_column(
        _status("status"), default=IncidentStatus.ZAREJESTROWANY
    )

    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # wystąpienie
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )  # wykrycie – start 24/72 h
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # T_zak (art. 12b)

    # None = jeszcze nie oceniono (przed klasyfikacją)
    is_serious: Mapped[bool | None]  # incydent poważny (art. 2 pkt 7 UKSC)
    is_unlawful: Mapped[bool | None]  # działanie bezprawne / w złej wierze (art. 12 ust. 1 pkt 5)
    affects_other_member_states: Mapped[bool | None]  # art. 12 ust. 1 pkt 6
    is_critical_by_csirt: Mapped[bool] = mapped_column(default=False)  # art. 2 pkt 6 – nadaje CSIRT

    lessons_learned: Mapped[str | None] = mapped_column(Text)  # wymagane przy zamknięciu
    rejection_reason: Mapped[str | None] = mapped_column(Text)  # wymagane przy ODRZUCONY
    related_incident_id: Mapped[int | None] = mapped_column(ForeignKey("incident.id"))  # nawrót
    # opiekun zgłoszenia – zmienia go Kierownik (zastępstwo, decyzja P4)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))

    # art. 11 ust. 2b UKSC (FR-12): niekorzystny wpływ na usługi – None = jeszcze nie oceniono
    users_adverse_impact: Mapped[bool | None]
    users_informed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    users_notice: Mapped[str | None] = mapped_column(Text)  # jak poinformowano albo uzasadnienie

    # tor RODO (decyzje autora 31–33): naruszenie ochrony danych osobowych – None = nie wiadomo
    personal_data_breach: Mapped[bool | None]
    breach_found_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 72 h
    breach_risk: Mapped[BreachRisk | None] = mapped_column(
        Enum(BreachRisk, native_enum=False, create_constraint=True, name="breach_risk")
    )
    breach_justification: Mapped[str | None] = mapped_column(Text)
    # art. 34 RODO – zawiadomienie osób albo wyjątek z ust. 3 (lit. a, b, c)
    subjects_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subjects_exemption: Mapped[str | None] = mapped_column(String(1))
    subjects_notice: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    transitions: Mapped[list["StatusTransition"]] = relationship(
        back_populates="incident", order_by="StatusTransition.id"
    )


class StatusTransition(Base):
    """Historia zmian statusu – czytelny przebieg obsługi (uzupełnia dziennik zmian, FR-10)."""

    __tablename__ = "status_transition"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident.id"), index=True)
    from_status: Mapped[IncidentStatus] = mapped_column(_status("from_status"))
    to_status: Mapped[IncidentStatus] = mapped_column(_status("to_status"))
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    incident: Mapped[Incident] = relationship(back_populates="transitions")


class IncidentNote(Base):
    """Notatka do incydentu (FR-18) – bez edycji i usuwania."""

    __tablename__ = "incident_note"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident.id"), index=True)
    kind: Mapped[NoteKind] = mapped_column(
        Enum(NoteKind, native_enum=False, create_constraint=True, name="kind")
    )
    text: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
