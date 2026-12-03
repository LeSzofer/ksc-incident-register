"""Rejestracja incydentu i zmiana jego statusu – zapis w bazie (moduł 3b).

Reguły przejść są w incident_workflow (czysta logika); tu tylko ich zastosowanie do danych.
"""

from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Incident, IncidentCounter, StatusTransition
from app.services.deadlines import WARSAW
from app.services.incident_workflow import (
    IncidentStatus,
    TransitionKind,
    TransitionRequest,
    validate_transition,
)


def _utc(value: datetime, name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{name} podano bez strefy czasowej (użyj local_to_utc)")
    return value.astimezone(UTC)


def _next_number(session: Session, year: int) -> str:
    """Kolejny numer w roku – jedno polecenie SQL, więc dwa zgłoszenia naraz mają różne numery."""
    stmt = (
        insert(IncidentCounter)
        .values(year=year, last_number=1)
        .on_conflict_do_update(
            index_elements=[IncidentCounter.year],
            set_={"last_number": IncidentCounter.last_number + 1},
        )
        .returning(IncidentCounter.last_number)
    )
    return f"INC-{year}-{session.execute(stmt).scalar_one():04d}"


def register_incident(
    session: Session,
    *,
    title: str,
    detected_at: datetime,
    occurred_at: datetime | None = None,
    description: str = "",
) -> Incident:
    """Rejestruje incydent (status ZAREJESTROWANY). Rok w numerze = rok wykrycia (czas polski)."""
    if not title or not title.strip():
        raise ValueError("Tytuł incydentu jest wymagany")
    detected = _utc(detected_at, "Moment wykrycia")
    occurred = _utc(occurred_at, "Moment wystąpienia") if occurred_at else None
    if occurred and occurred > detected:
        raise ValueError("Moment wystąpienia nie może być późniejszy niż moment wykrycia")

    incident = Incident(
        number=_next_number(session, detected.astimezone(WARSAW).year),
        title=title.strip(),
        description=description,
        detected_at=detected,
        occurred_at=occurred,
        status=IncidentStatus.ZAREJESTROWANY,
    )
    session.add(incident)
    session.flush()
    return incident


def change_status(
    session: Session,
    incident: Incident,
    target: IncidentStatus,
    request: TransitionRequest,
    *,
    at: datetime,
) -> TransitionKind:
    """Zmienia status po sprawdzeniu w maszynie stanów (TransitionError, gdy niedozwolone).

    shortcut: skutki dla raportów (report_rules.transition_effects) – podłączane, gdy powstanie
    tabela raportów (moduł 3c).
    """
    moment = _utc(at, "Moment zmiany statusu")
    kind = validate_transition(incident.status, target, request)

    if target is IncidentStatus.ZAMKNIETY:
        incident.closed_at = moment
        incident.lessons_learned = request.lessons_learned
    if target is IncidentStatus.ODRZUCONY:
        incident.rejection_reason = request.rejection_reason

    session.add(
        StatusTransition(
            incident=incident,
            from_status=incident.status,
            to_status=target,
            comment=request.comment or request.rejection_reason,
            at=moment,
        )
    )
    incident.status = target
    session.flush()
    return kind
