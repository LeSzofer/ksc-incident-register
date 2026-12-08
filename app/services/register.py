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
    interim_report_deadline,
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
    tentative: bool = False  # incydent niesklasyfikowany – termin, jeśli okaże się poważny


@dataclass(frozen=True)
class Row:
    incident: Incident
    owner: User | None
    next_deadline: NextDeadline | None


@dataclass(frozen=True)
class ReportDeadline:
    """Raport z terminem i stanem (strona incydentu). Bez terminu: uzupełnienie, okresowe."""

    report: Report
    name: str
    deadline: Deadline | None
    status: DeadlineStatus | None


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
        has_progress = any(r.report_type is ReportType.PROGRESS for r in reports)
        if has_progress and ReportType.PROGRESS not in deadlines:
            # utworzone przed terminem końcowego (decyzja autora nr 8) – ten sam termin co końcowe
            final = reports_after_notification(entity_type, notification.submitted_at)[0]
            deadlines[ReportType.PROGRESS] = Deadline(
                ReportType.PROGRESS, final.starts_at, final.due_at, "art. 12b ust. 1 UKSC"
            )
    return deadlines


def _deadline_for(
    entity_type: EntityType, report: Report, deadlines: dict[ReportType, Deadline]
) -> Deadline | None:
    """Termin raportu; okresowe – z wniosku CSIRT zapisanego w treści (art. 11 ust. 1 pkt 4b)."""
    if report.report_type is ReportType.INTERIM:
        request = (report.content or {}).get("request")
        if not request:
            return None
        return interim_report_deadline(
            entity_type,
            requested_at=datetime.fromisoformat(request["requested_at"]),
            requested_due_at=datetime.fromisoformat(request["due_at"]),
        )
    return deadlines.get(report.report_type)


def report_deadlines(
    entity_type: EntityType | None, incident: Incident, reports: list[Report], now: datetime
) -> list[ReportDeadline]:
    deadlines = _deadlines(entity_type, incident, reports, now) if entity_type else {}
    own = {r.id: _deadline_for(entity_type, r, deadlines) if entity_type else None for r in reports}

    def order(report: Report):  # najpierw według terminu, raporty bez terminu na końcu
        deadline = own[report.id]
        return (deadline is None, deadline.due_at if deadline else None, report.id)

    result = []
    for report in sorted(reports, key=order):
        deadline = own[report.id]
        status = (
            deadline_status(deadline, now, report.submitted_at, report.not_applicable)
            if deadline
            else None
        )
        result.append(ReportDeadline(report, REPORT_NAMES[report.report_type], deadline, status))
    return result


def _not_classified_yet(incident: Incident) -> bool:
    return incident.is_serious is None and state_of(incident.status) is State.W_TOKU


def next_deadline(
    entity_type: EntityType | None, incident: Incident, reports: list[Report], now: datetime
) -> NextDeadline | None:
    """Najbliższy termin raportu do przekazania (None – nic nie czeka albo brak typu podmiotu).

    Decyzja autora (5c, nr 10): incydent jeszcze niesklasyfikowany pokazuje termin pierwszego
    raportu liczony od wykrycia – zegar biegnie, zanim ktoś oceni, czy incydent jest poważny.
    """
    if entity_type is None:
        return None
    if _not_classified_yet(incident):
        first = min(initial_deadlines(entity_type, incident.detected_at), key=lambda d: d.due_at)
        name = f"Klasyfikacja – ew. {REPORT_NAMES[first.report_type].lower()}"
        return NextDeadline(name, first.due_at, deadline_status(first, now), tentative=True)
    candidates = [
        NextDeadline(item.name, item.deadline.due_at, item.status)
        for item in report_deadlines(entity_type, incident, reports, now)
        if item.deadline and item.report.submitted_at is None and not item.report.not_applicable
    ]
    progress = _deadlines(entity_type, incident, reports, now).get(ReportType.PROGRESS)
    if progress and not any(r.report_type is ReportType.PROGRESS for r in reports):
        # art. 12b ust. 1 – obsługa trwa po terminie końcowego, a raportu jeszcze nie utworzono
        name = "Sprawozdanie z postępu – utwórz"
        candidates.append(NextDeadline(name, progress.due_at, deadline_status(progress, now)))
    return min(candidates, key=lambda d: d.due_at) if candidates else None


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
