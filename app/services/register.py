"""Rejestr incydentów – lista z filtrami i najbliższym terminem (FR-01; moduł 5b).

Decyzje autora (KSC-notatki/DECYZJE-MODUL5.md, 6–8): kolumny numer, tytuł, status, wykryto,
opiekun, najbliższy termin; wszyscy (Kierownik, Pracownik) widzą cały rejestr; filtry: stan,
szukaj po numerze i tytule, filtr opiekuna.

Najbliższy termin = najwcześniejszy termin raportu, który nie został przekazany i nie jest
„nie dotyczy”. Terminy liczy silnik z modułu 1 – w bazie są tylko fakty (wykrycie, przekazanie,
zakończenie obsługi).
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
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
    uodo_deadline,
)
from app.services.incident_workflow import IncidentStatus

REPORT_NAMES = {
    ReportType.EARLY_WARNING: "Wczesne ostrzeżenie",
    ReportType.NOTIFICATION: "Zgłoszenie",
    ReportType.INTERIM: "Sprawozdanie okresowe",
    ReportType.PROGRESS: "Sprawozdanie z postępu",
    ReportType.FINAL: "Sprawozdanie końcowe",
    ReportType.SUPPLEMENT: "Uzupełnienie",
    ReportType.UODO: "Zgłoszenie do Prezesa UODO",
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


# Zakładki listy (przegląd I19): stany plus „zamknięte – raport czeka” – zamknięte, a raport nadal
# do przekazania. Pusta wartość = wszystkie.
OWED = "zalegle"
TABS = {  # decyzja autora nr 23: nazwa jak plakietka, po „Zamknięte”
    "": "Wszystkie",
    State.W_TOKU.value: "W toku",
    State.ZAMKNIETE.value: "Zamknięte",
    OWED: "Zamknięte – raport czeka",
    State.ODRZUCONE.value: "Odrzucone",
}


@dataclass(frozen=True)
class NextDeadline:
    report_name: str
    due_at: datetime
    status: DeadlineStatus
    tentative: bool = False  # incydent niesklasyfikowany – termin, jeśli okaże się poważny
    basis: str = ""  # podstawa prawna terminu
    report_id: int | None = None  # raport do otwarcia (brak: ocena albo raport do utworzenia)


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
    deadlines: dict[ReportType, Deadline] = {}
    if incident.breach_found_at is not None:  # tor RODO – niezależny od UKSC i typu podmiotu
        deadlines[ReportType.UODO] = uodo_deadline(incident.breach_found_at)
    if entity_type is None:  # bez typu podmiotu nie da się ustalić raportów do CSIRT
        return deadlines
    deadlines |= {d.report_type: d for d in initial_deadlines(entity_type, incident.detected_at)}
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
    deadlines = _deadlines(entity_type, incident, reports, now)
    own = {
        r.id: _deadline_for(entity_type, r, deadlines)
        if entity_type or r.report_type is ReportType.UODO
        else None
        for r in reports
    }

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


@dataclass(frozen=True)
class PendingCard:
    """Raport do przekazania; `alternative` – sprawozdanie z postępu przy końcowym (art. 12b)."""

    item: ReportDeadline
    alternative: ReportDeadline | None = None


@dataclass(frozen=True)
class ReportGroups:
    """Zakładka Raporty (decyzja autora 08.12): co zostało do przekazania i co już przekazano."""

    pending: list[PendingCard]
    sent: list[ReportDeadline]  # od najwcześniej przekazanego
    not_applicable: list[ReportDeadline]


def report_groups(incident: Incident, items: list[ReportDeadline]) -> ReportGroups:
    """Dzieli raporty incydentu na „do przekazania”, „przekazane” i „nie dotyczy”.

    Końcowe i z postępu mają ten sam termin i wykluczają się (art. 12b ust. 1): dopóki obsługa
    trwa, pokazujemy je jako jedną pozycję – w terminie idzie jedno z nich.
    """
    pending = [i for i in items if i.report.submitted_at is None and not i.report.not_applicable]
    ongoing = state_of(incident.status) is State.W_TOKU

    def first(report_type: ReportType) -> ReportDeadline | None:
        return next((i for i in pending if i.report.report_type is report_type), None)

    final, progress = first(ReportType.FINAL), first(ReportType.PROGRESS)
    paired = ongoing and final is not None and progress is not None
    cards = [
        PendingCard(item, progress if paired and item is final else None)
        for item in pending
        if not (paired and item is progress)
    ]
    sent = sorted(
        (i for i in items if i.report.submitted_at is not None),
        key=lambda i: i.report.submitted_at,
    )
    skipped = [i for i in items if i.report.submitted_at is None and i.report.not_applicable]
    return ReportGroups(cards, sent, skipped)


def time_left(due: datetime, now: datetime) -> str:
    """Czas do terminu po ludzku: „zostało 3 dni”, „minął 5 godz. temu”."""
    seconds = (due - now).total_seconds()
    left = abs(seconds)
    if left >= 86_400:
        days = int(left // 86_400)
        text = "1 dzień" if days == 1 else f"{days} dni"
        hours = int(left % 86_400 // 3_600)
        if days < 7 and hours:  # przy 24 h / 72 h liczy się każda godzina (przegląd I19)
            text += f" {hours} godz."
    elif left >= 3_600:
        text = f"{int(left // 3_600)} godz."
    else:
        text = f"{max(1, int(left // 60))} min"
    return f"minął {text} temu" if seconds < 0 else f"zostało {text}"


def _not_classified_yet(incident: Incident) -> bool:
    return incident.is_serious is None and state_of(incident.status) is State.W_TOKU


def next_deadline(
    entity_type: EntityType | None, incident: Incident, reports: list[Report], now: datetime
) -> NextDeadline | None:
    """Najbliższy termin raportu do przekazania (None – nic nie czeka albo brak typu podmiotu).

    Decyzja autora (5c, nr 10): incydent jeszcze niesklasyfikowany pokazuje termin pierwszego
    raportu liczony od wykrycia – zegar biegnie, zanim ktoś oceni, czy incydent jest poważny.
    """
    tentative = []
    if entity_type is None:  # bez typu podmiotu – tylko zgłoszenie do UODO (tor RODO)
        reports = [r for r in reports if r.report_type is ReportType.UODO]
    elif _not_classified_yet(incident):
        first = min(initial_deadlines(entity_type, incident.detected_at), key=lambda d: d.due_at)
        name = f"Klasyfikacja – ew. {REPORT_NAMES[first.report_type].lower()}"
        status = deadline_status(first, now)
        tentative.append(
            NextDeadline(name, first.due_at, status, tentative=True, basis=first.legal_basis)
        )
        # przed klasyfikacją raporty CSIRT jeszcze nie istnieją – zostaje tylko zgłoszenie UODO
        reports = [r for r in reports if r.report_type is ReportType.UODO]
    candidates = tentative + [
        NextDeadline(
            item.name,
            item.deadline.due_at,
            item.status,
            basis=item.deadline.legal_basis,
            report_id=item.report.id,
        )
        for item in report_deadlines(entity_type, incident, reports, now)
        if item.deadline and item.report.submitted_at is None and not item.report.not_applicable
    ]
    progress = (
        _deadlines(entity_type, incident, reports, now).get(ReportType.PROGRESS)
        if entity_type
        else None
    )
    if progress and not any(r.report_type is ReportType.PROGRESS for r in reports):
        # art. 12b ust. 1 – obsługa trwa po terminie końcowego, a raportu jeszcze nie utworzono
        name = "Sprawozdanie z postępu – utwórz"
        status = deadline_status(progress, now)
        candidates.append(NextDeadline(name, progress.due_at, status, basis=progress.legal_basis))
    return min(candidates, key=lambda d: d.due_at) if candidates else None


def list_incidents(
    db: Session,
    *,
    now: datetime,
    search: str = "",
    owner_id: int | None = None,
    unowned: bool = False,
) -> list[Row]:
    """Wokanda: najpierw incydenty z terminem (od najwcześniejszego, więc przekroczone na górze),
    potem bez terminu – od najnowszego wykrycia (decyzja autora 08.12, kierunek „Wokanda”)."""
    query = select(Incident, User).outerjoin(User, Incident.owner_id == User.id)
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
    if unowned:  # incydenty, za które nikt nie odpowiada
        query = query.where(Incident.owner_id.is_(None))
    rows = db.execute(query.order_by(Incident.detected_at.desc(), Incident.id.desc())).all()

    reports: dict[int, list[Report]] = defaultdict(list)
    ids = [incident.id for incident, _ in rows]
    if ids:
        for report in db.scalars(select(Report).where(Report.incident_id.in_(ids))):
            reports[report.incident_id].append(report)
    entity = db.get(Entity, 1)
    entity_type = entity.entity_type if entity else None
    result = [
        Row(incident, owner, next_deadline(entity_type, incident, reports[incident.id], now))
        for incident, owner in rows
    ]
    # sort stabilny – w grupie bez terminu zostaje kolejność z zapytania (od najnowszego wykrycia)
    return sorted(result, key=lambda r: (r.next_deadline is None, _due_or_max(r.next_deadline)))


def in_tab(row: Row, tab: str) -> bool:
    state = state_of(row.incident.status)
    if tab == OWED:
        return state is State.ZAMKNIETE and row.next_deadline is not None
    return not tab or state.value == tab


def _due_or_max(deadline: NextDeadline | None) -> datetime:
    return deadline.due_at if deadline else datetime.max.replace(tzinfo=UTC)
