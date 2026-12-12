"""Incydent w bazie: rejestracja, klasyfikacja, zmiana statusu, przekazanie raportu (moduły 3b, 3c).

Reguły są w czystej logice (incident_workflow, report_rules, deadlines); tu tylko ich zastosowanie
do danych. Funkcje robią `flush`, a zatwierdzenie transakcji (`commit`) należy do wywołującego.
"""

from dataclasses import replace
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    ClassificationAssessment,
    Entity,
    Incident,
    IncidentCounter,
    Report,
    Role,
    StatusTransition,
    User,
)
from app.services.deadlines import WARSAW, EntityType, ReportType, to_utc, uodo_deadline
from app.services.incident_workflow import (
    IncidentStatus,
    TransitionKind,
    TransitionRequest,
    validate_transition,
)
from app.services.report_content import finalize_before_submit
from app.services.report_rules import CSIRT_NOTICES, ReportState, can_submit, transition_effects

_SINGLE_EXEMPT = (ReportType.INTERIM, ReportType.SUPPLEMENT)  # tych może być wiele


def _not_before_detection(incident: Incident, moment: datetime, name: str) -> datetime:
    """Moment zdarzenia w obsłudze nie może być wcześniejszy niż wykrycie (np. literówka w roku)."""
    moment = to_utc(moment, name)
    if moment < incident.detected_at:
        raise ValueError(f"{name} nie może być wcześniejszy niż wykrycie incydentu")
    return moment


def _entity_type(session: Session) -> EntityType | None:
    entity = session.get(Entity, 1)
    return entity.entity_type if entity else None


def _reports(session: Session, incident: Incident) -> list[Report]:
    return list(session.scalars(select(Report).where(Report.incident_id == incident.id)))


def _states(reports: list[Report]) -> list[ReportState]:
    return [ReportState(r.report_type, r.submitted_at, r.not_applicable) for r in reports]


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
    owner_id: int | None = None,
) -> Incident:
    """Rejestruje incydent (status ZAREJESTROWANY). Rok w numerze = rok wykrycia (czas polski)."""
    if not title or not title.strip():
        raise ValueError("Tytuł incydentu jest wymagany")
    detected = to_utc(detected_at, "Moment wykrycia")
    occurred = to_utc(occurred_at, "Moment wystąpienia") if occurred_at else None
    if occurred and occurred > detected:
        raise ValueError("Moment wystąpienia nie może być późniejszy niż moment wykrycia")

    incident = Incident(
        number=_next_number(session, detected.astimezone(WARSAW).year),
        title=title.strip(),
        description=description,
        detected_at=detected,
        occurred_at=occurred,
        status=IncidentStatus.ZAREJESTROWANY,
        owner_id=owner_id,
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
    """Zmienia status po sprawdzeniu w maszynie stanów i stosuje skutki dla raportów (2b).

    Fakty o incydencie (czy jest ocena klasyfikacji, czy coś poszło do CSIRT) bierzemy z bazy,
    a nie z `request` – wywołujący nie może ich „obejść”.
    """
    moment = _not_before_detection(incident, at, "Moment zmiany statusu")
    reports = _reports(session, incident)
    request = replace(
        request,
        has_classification=incident.is_serious is not None,
        has_submitted_reports=any(
            r.report_type in CSIRT_NOTICES and r.submitted_at for r in reports
        ),
    )
    kind = validate_transition(incident.status, target, request)
    effects = transition_effects(
        _entity_type(session),
        incident.status,
        target,
        at=moment,
        is_serious_after=incident.is_serious,
        reports=_states(reports),
    )

    by_type = {r.report_type: r for r in reports if r.report_type not in _SINGLE_EXEMPT}
    for report_type in effects.activate:
        if report_type in by_type:
            by_type[report_type].not_applicable = False
        else:
            session.add(Report(incident_id=incident.id, report_type=report_type))
    for report_type in effects.mark_not_applicable:
        if report_type in by_type:
            by_type[report_type].not_applicable = True
    if effects.supplement_required and not any(
        r.report_type is ReportType.SUPPLEMENT and r.submitted_at is None for r in reports
    ):
        session.add(Report(incident_id=incident.id, report_type=ReportType.SUPPLEMENT))

    if target is IncidentStatus.ZAMKNIETY:
        incident.closed_at = effects.closed_at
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


def classify(
    session: Session,
    incident: Incident,
    *,
    is_serious: bool,
    justification: str,
    at: datetime,
    affected_users: int | None = None,
    impact_duration_minutes: int | None = None,
    geographic_scope: str | None = None,
    sector_factors: str | None = None,
) -> ClassificationAssessment:
    """Zapisuje ocenę wg art. 11 ust. 4 UKSC i przechodzi ANALIZA → SKLASYFIKOWANY."""
    if not justification or not justification.strip():
        raise ValueError("Uzasadnienie klasyfikacji jest wymagane")
    moment = _not_before_detection(incident, at, "Moment klasyfikacji")
    assessment = ClassificationAssessment(
        incident_id=incident.id,
        is_serious=is_serious,
        justification=justification.strip(),
        assessed_at=moment,
        affected_users=affected_users,
        impact_duration_minutes=impact_duration_minutes,
        geographic_scope=geographic_scope,
        sector_factors=sector_factors,
    )
    previous = incident.is_serious
    incident.is_serious = is_serious
    try:
        change_status(
            session,
            incident,
            IncidentStatus.SKLASYFIKOWANY,
            TransitionRequest(has_classification=True),
            at=moment,
        )
    except ValueError:
        incident.is_serious = previous  # przejście odrzucone – ocena nie obowiązuje
        raise
    session.add(assessment)
    session.flush()
    return assessment


def mark_submitted(
    session: Session,
    report: Report,
    *,
    at: datetime,
    reference_number: str,
    by: User | None = None,
) -> None:
    """Oznacza raport jako przekazany przez system z art. 46 ust. 1 UKSC (numer referencyjny).

    `by` – kto oznacza (strona zawsze podaje); FR-17: tylko użytkownik zweryfikowany przez
    Kierownika. None = operacja systemowa (np. ładowanie danych demonstracyjnych) – wtedy bez
    sprawdzania kompletności treści (dane demo nie mają treści raportów).
    """
    if by is not None and not by.is_verified:
        raise PermissionError(
            "Raport może oznaczyć jako przekazany tylko użytkownik zweryfikowany przez Kierownika"
        )
    if not reference_number or not reference_number.strip():
        raise ValueError("Podaj numer referencyjny z systemu, którym przekazano raport")
    incident = session.get(Incident, report.incident_id)
    moment = _not_before_detection(incident, at, "Moment przekazania")
    entity_type = _entity_type(session)
    reports = _reports(session, incident)
    can_submit(
        report.report_type,
        incident.status,
        entity_type=entity_type,
        is_serious=incident.is_serious,
        # pozostałe okresowe / uzupełnienia nie blokują tego raportu – może ich być wiele
        reports=_states(
            [r for r in reports if r.id != report.id and r.report_type not in _SINGLE_EXEMPT]
            + [report]
        ),
    )
    if report.report_type is ReportType.SUPPLEMENT:
        notices = [r for r in reports if r.report_type in CSIRT_NOTICES and r.submitted_at]
        report.parent_report_id = max(notices, key=lambda r: r.submitted_at).id
    if by is not None:  # osoba w aplikacji: aktualne dane + kompletność (FR-07, moduł 6b)
        finalize_before_submit(session, report)
    if report.report_type is ReportType.UODO and incident.breach_found_at is not None:
        late = moment > uodo_deadline(incident.breach_found_at).due_at
        if late and not (report.content or {}).get("delay_reasons"):
            raise ValueError(
                "Zgłoszenie po 72 godzinach – do zgłoszenia dołącza się wyjaśnienie przyczyn "
                "opóźnienia (art. 33 ust. 1 RODO); uzupełnij pole i zapisz treść"
            )
    report.submitted_at = moment
    report.reference_number = reference_number.strip()
    # po zgłoszeniu biegnie miesiąc na sprawozdanie końcowe (art. 11 ust. 1 pkt 4c) – poza art. 12c
    # shortcut: sprawozdanie z postępu (art. 12b ust. 1) doda pulpit terminów (moduł 7), gdy termin
    # końcowego minie przed zakończeniem obsługi
    if (
        report.report_type is ReportType.NOTIFICATION
        and entity_type is not EntityType.WAZNY_PUBLICZNY
        and not any(r.report_type is ReportType.FINAL for r in reports)
    ):
        session.add(Report(incident_id=incident.id, report_type=ReportType.FINAL))
    session.flush()


EDITABLE_STATUSES = {
    IncidentStatus.ZAREJESTROWANY,
    IncidentStatus.ANALIZA,
    IncidentStatus.SKLASYFIKOWANY,
    IncidentStatus.OBSLUGA,
}


def can_change_owner(user: User, incident: Incident) -> bool:
    """Decyzja autora (5e, nr 17): opiekuna zmienia Kierownik albo obecny opiekun."""
    return user.role is Role.KIEROWNIK or user.id == incident.owner_id


def update_incident(
    session: Session,
    incident: Incident,
    *,
    by: User,
    now: datetime,
    title: str,
    description: str,
    detected_at: datetime,
    occurred_at: datetime | None,
    owner_id: int | None,
    reason: str = "",
) -> None:
    """Edycja danych podstawowych (decyzje autora 16–18, DECYZJE-MODUL5.md).

    - zamknięty / odrzucony – tylko do odczytu,
    - moment wykrycia: wymagany powód (do dziennika zmian), tylko dopóki nic nie poszło do CSIRT,
      nie w przyszłości i nie później niż pierwsza zmiana statusu,
    - opiekun: zmienia Kierownik albo obecny opiekun; tylko aktywny Kierownik / Pracownik.
    """
    if incident.status not in EDITABLE_STATUSES:
        raise ValueError("Incydent zamknięty albo odrzucony – dane są tylko do odczytu")
    if not title or not title.strip():
        raise ValueError("Tytuł incydentu jest wymagany")
    detected = to_utc(detected_at, "Moment wykrycia")
    occurred = to_utc(occurred_at, "Moment wystąpienia") if occurred_at else None

    if detected != incident.detected_at:
        if not reason.strip():
            raise ValueError("Zmiana momentu wykrycia wymaga powodu (trafi do dziennika zmian)")
        reports = _reports(session, incident)
        if any(r.report_type in CSIRT_NOTICES and r.submitted_at for r in reports):
            raise ValueError(
                "Raport poszedł już do CSIRT – momentu wykrycia nie można zmienić "
                "(opisz korektę w uzupełnieniu, art. 12 ust. 5 UKSC)"
            )
        if detected > to_utc(now, "Moment „teraz”"):
            raise ValueError("Moment wykrycia nie może być w przyszłości")
        first_change = min((t.at for t in incident.transitions), default=None)
        if first_change is not None and detected > first_change:
            raise ValueError("Moment wykrycia nie może być późniejszy niż pierwsza zmiana statusu")
    if occurred and occurred > detected:
        raise ValueError("Moment wystąpienia nie może być późniejszy niż moment wykrycia")

    if owner_id != incident.owner_id:
        if not can_change_owner(by, incident):
            raise PermissionError("Opiekuna zmienia Kierownik albo obecny opiekun incydentu")
        owner = session.get(User, owner_id) if owner_id is not None else None
        if owner is None or not owner.is_active or owner.role is Role.ADMIN:
            raise ValueError("Opiekunem może być aktywny Kierownik albo Pracownik")

    incident.title, incident.description = title.strip(), description.strip()
    incident.detected_at, incident.occurred_at, incident.owner_id = detected, occurred, owner_id
    session.info["audit_comment"] = reason.strip() or None
    try:
        session.flush()
    finally:
        session.info.pop("audit_comment", None)
