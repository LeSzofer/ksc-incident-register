"""Rejestr incydentów – lista z filtrami i najbliższym terminem (FR-01; moduł 5b).

Decyzje autora (KSC-notatki/DECYZJE-MODUL5.md, 6–8): kolumny numer, tytuł, status, wykryto,
opiekun, najbliższy termin; wszyscy (Kierownik, Pracownik) widzą cały rejestr; filtry: stan,
szukaj po numerze i tytule, tylko moje.

Najbliższy termin = najwcześniejszy termin raportu, który nie został przekazany i nie jest
„nie dotyczy”. Terminy liczy silnik z modułu 1 – w bazie są tylko fakty (wykrycie, przekazanie,
zakończenie obsługi).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Entity, Incident, Report, User
from app.services.deadlines import (
    Deadline,
    DeadlineStatus,
    EntityType,
    ReportType,
    deadline_status,
    initial_deadlines,
    reports_after_notification,
)
from app.services.incident_workflow import IncidentStatus

REPORT_NAMES = {
    ReportType.EARLY_WARNING: "Wczesne ostrzeżenie",
    ReportType.NOTIFICATION: "Zgłoszenie",
    ReportType.INTERIM: "Sprawozdanie okresowe",
    ReportType.PROGRESS: "Sprawozdanie z postępu",
    ReportType.FINAL: "Sprawozdanie końcowe",
    ReportType.SUPPLEMENT: "Uzupełnienie",
}


class State(StrEnum):
    """Filtr „stan” – grupy statusów, w tych samych kolorach co na liście (decyzja autora)."""

    W_TOKU = "w-toku"
    ZAMKNIETE = "zamkniete"
    ODRZUCONE = "odrzucone"


S = IncidentStatus
STATE_STATUSES = {
    State.W_TOKU: {S.ZAREJESTROWANY, S.ANALIZA, S.SKLASYFIKOWANY, S.OBSLUGA},
    State.ZAMKNIETE: {S.ZAMKNIETY},
    State.ODRZUCONE: {S.ODRZUCONY},
}


def state_of(status: IncidentStatus) -> State:
    return next(state for state, statuses in STATE_STATUSES.items() if status in statuses)


@dataclass(frozen=True)
class NextDeadline:
    report_name: str
    due_at: datetime
    status: DeadlineStatus


@dataclass(frozen=True)
class Row:
    incident: Incident
    owner: User | None
    next_deadline: NextDeadline | None


def _deadlines(
    entity_type: EntityType, incident: Incident, reports: list[Report], now: datetime
) -> dict[ReportType, Deadline]:
    deadlines = {d.report_type: d for d in initial_deadlines(entity_type, incident.detected_at)}
    notification = next(
        (r for r in reports if r.report_type is ReportType.NOTIFICATION and r.submitted_at), None
    )
    if notification is not None:
        after = reports_after_notification(
            entity_type, notification.submitted_at, incident.closed_at, as_of=now
        )
        deadlines |= {d.report_type: d for d in after}
    # shortcut: sprawozdanie okresowe (termin z wniosku CSIRT) pomijane – aplikacja nie zapisuje
    # jeszcze wniosku CSIRT; do uzupełnienia razem z formularzem wniosku (moduł 6/7)
    return deadlines


def next_deadline(
    entity_type: EntityType | None, incident: Incident, reports: list[Report], now: datetime
) -> NextDeadline | None:
    """Najbliższy termin raportu do przekazania (None – nic nie czeka albo brak typu podmiotu)."""
    if entity_type is None:
        return None
    deadlines = _deadlines(entity_type, incident, reports, now)
    open_ = [
        (deadlines[r.report_type], r)
        for r in reports
        if r.report_type in deadlines and r.submitted_at is None and not r.not_applicable
    ]
    if not open_:
        return None
    deadline, report = min(open_, key=lambda pair: pair[0].due_at)
    return NextDeadline(
        REPORT_NAMES[report.report_type], deadline.due_at, deadline_status(deadline, now)
    )


def list_incidents(
    db: Session,
    *,
    now: datetime,
    state: State | None = None,
    search: str = "",
    owner_id: int | None = None,
) -> list[Row]:
    """Incydenty od najnowszego wykrycia, z opiekunem i najbliższym terminem."""
    query = select(Incident, User).outerjoin(User, Incident.owner_id == User.id)
    if state is not None:
        query = query.where(Incident.status.in_(STATE_STATUSES[state]))
    if search.strip():
        text = search.strip()
        query = query.where(
            or_(
                Incident.number.icontains(text, autoescape=True),
                Incident.title.icontains(text, autoescape=True),
            )
        )
    if owner_id is not None:
        query = query.where(Incident.owner_id == owner_id)
    rows = db.execute(query.order_by(Incident.detected_at.desc(), Incident.id.desc())).all()

    reports: dict[int, list[Report]] = defaultdict(list)
    ids = [incident.id for incident, _ in rows]
    if ids:
        for report in db.scalars(select(Report).where(Report.incident_id.in_(ids))):
            reports[report.incident_id].append(report)
    entity = db.get(Entity, 1)
    entity_type = entity.entity_type if entity else None
    return [
        Row(incident, owner, next_deadline(entity_type, incident, reports[incident.id], now))
        for incident, owner in rows
    ]
