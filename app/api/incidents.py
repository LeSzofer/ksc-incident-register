"""Rejestracja incydentu i strona szczegółów (FR-01; moduł 5c). Kierownik i Pracownik.

Decyzje autora (DECYZJE-MODUL5.md, 11–12): formularz – minimum (tytuł, moment wykrycia,
opcjonalnie wystąpienie i opis), opiekun = osoba rejestrująca; zakładki: podstawowe, analiza,
raporty, historia. Moduł 5d (decyzje 13–14): zmiana statusu i klasyfikacja – Kierownik i Pracownik;
oznaczenie raportu jako przekazanego – tylko użytkownik zweryfikowany (FR-17).
"""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import check_csrf, current_session, get_now, render, require_role
from app.config import get_settings
from app.db import get_db
from app.models import (
    AuditLog,
    ClassificationAssessment,
    Entity,
    Incident,
    IncidentNote,
    Report,
    Role,
    User,
    UserSession,
)
from app.services.breach import EXEMPTIONS, RISK_LABELS, record_breach, record_subjects_notice
from app.services.deadlines import ReportType, local_to_utc
from app.services.display import history_rows, people_names, person_ids
from app.services.incident_workflow import IncidentStatus, TransitionRequest, allowed_transitions
from app.services.incidents import (
    EDITABLE_STATUSES,
    can_change_owner,
    change_status,
    classify,
    mark_submitted,
    register_incident,
    update_incident,
)
from app.services.notes import NOTE_KINDS, add_note, record_users_notice
from app.services.register import (
    REPORT_NAMES,
    next_deadline,
    report_deadlines,
    report_groups,
    state_of,
    time_left,
)
from app.services.report_content import (
    FORMS,
    add_interim_request,
    add_progress_report,
    can_add_interim,
    can_add_progress,
    current_content,
    eligible_people,
    fields_for,
    has_form,
    missing_fields,
    missing_items,
    save_content,
    suggestions,
)
from app.services.report_rules import CSIRT_NOTICES
from app.services.thresholds import thresholds_pointer

router = APIRouter(
    prefix="/incydenty",
    include_in_schema=False,
    dependencies=[Depends(require_role(Role.KIEROWNIK, Role.PRACOWNIK))],
)

Db = Annotated[Session, Depends(get_db)]
Sess = Annotated[UserSession, Depends(current_session)]
Now = Annotated[datetime, Depends(get_now)]
TABS = {
    "podstawowe": "Podstawowe",
    "analiza": "Analiza",
    "raporty": "Raporty",
    "notatki": "Notatki",
    "historia": "Historia",
}
FUTURE_TOLERANCE = timedelta(minutes=1)  # różnica zegarów przeglądarki i serwera
FINAL_TARGETS = {"ZAMKNIETY", "ODRZUCONY"}  # statusy końcowe – zmiana wymaga potwierdzenia


def _local_input(value: str, name: str) -> datetime | None:
    """Pole datetime-local (czas polski, bez strefy) → UTC; puste → None."""
    if not value.strip():
        return None
    try:
        local = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{name}: nieprawidłowa data i godzina") from None
    # shortcut: godzina dwuznaczna (zmiana czasu w październiku) jest odrzucana z komunikatem;
    # wybór „letni / zimowy” w formularzu dodać, gdyby był potrzebny
    try:
        return local_to_utc(local)
    except OverflowError:  # rok 1 – po przeliczeniu na UTC poza zakresem dat
        raise ValueError(f"{name}: nieprawidłowa data i godzina") from None


def _now_input(now: datetime) -> str:
    return now.astimezone(get_settings().tz).strftime("%Y-%m-%dT%H:%M")


@router.get("/nowy")
def new_page(request: Request, session: Sess, now: Now):
    form = {"detected_at": _now_input(now)}  # decyzja autora nr 11: domyślnie „teraz”
    return render(request, "incidents/new.html", session, form=form, max_time=_now_input(now))


@router.post("/nowy", dependencies=[Depends(check_csrf)])
def new_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    title: Annotated[str, Form()],
    detected_at: Annotated[str, Form()],
    occurred_at: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
):
    form = {"title": title, "detected_at": detected_at, "occurred_at": occurred_at}
    form["description"] = description
    try:
        detected = _local_input(detected_at, "Moment wykrycia")
        if detected is None:
            raise ValueError("Podaj moment wykrycia")
        if detected > now + FUTURE_TOLERANCE:
            raise ValueError("Moment wykrycia nie może być w przyszłości")
        incident = register_incident(
            db,
            title=title.strip(),
            detected_at=detected,
            occurred_at=_local_input(occurred_at, "Moment wystąpienia"),
            description=description.strip(),
            owner_id=session.user_id,  # decyzja autora: opiekun = osoba rejestrująca
        )
    except ValueError as error:
        db.rollback()
        return render(
            request,
            "incidents/new.html",
            session,
            status_code=status.HTTP_400_BAD_REQUEST,
            form=form,
            max_time=_now_input(now),
            error=str(error),
        )
    db.commit()
    return RedirectResponse(f"/incydenty/{incident.id}?info=nowy", status.HTTP_303_SEE_OTHER)


def _incident(db: Session, incident_id: int, *, lock: bool = False) -> Incident:
    """Incydent albo 404. `lock` – przy zmianie stanu: blokada wiersza do końca transakcji
    (SELECT … FOR UPDATE), żeby dwie równoczesne zmiany statusu nie przeszły obie."""
    incident = db.get(Incident, incident_id, with_for_update=lock, populate_existing=lock)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nie ma takiego incydentu")
    return incident


def _detail(request, db, session, now, incident, tab, *, status_code=200, **extra):
    """Strona incydentu; `extra` – np. błąd formularza i wpisane dane do ponownego pokazania."""
    tab = tab if tab in TABS else "podstawowe"
    reports = list(db.scalars(select(Report).where(Report.incident_id == incident.id)))
    entity = db.get(Entity, 1)
    deadlines = report_deadlines(entity.entity_type if entity else None, incident, reports, now)
    context = {
        "incident": incident,
        "state": state_of(incident.status),
        "owner": db.get(User, incident.owner_id) if incident.owner_id else None,
        "tabs": TABS,
        "tab": tab,
        "reports": deadlines,
        "next_due": next_deadline(entity.entity_type if entity else None, incident, reports, now),
        "groups": report_groups(incident, deadlines),
        "time_left": lambda due: time_left(due, now),
        # obowiązek raportowy nie kończy się z zamknięciem obsługi (scenariusz S1) – przypominamy
        "pending": [
            r for r in deadlines if r.report.submitted_at is None and not r.report.not_applicable
        ],
        "targets": sorted(allowed_transitions(incident.status), key=list(IncidentStatus).index),
        "submitted_any": any(r.report_type in CSIRT_NOTICES and r.submitted_at for r in reports),
        "now": now,
        "note_kinds": NOTE_KINDS,
        "risk_labels": RISK_LABELS,
        "breach_found_input": _now_input(incident.breach_found_at)
        if incident.breach_found_at
        else "",
        "subjects_at_input": (
            _now_input(incident.subjects_notified_at) if incident.subjects_notified_at else ""
        ),
        "exemptions": EXEMPTIONS,
        "uodo_report": next(
            (r for r in reports if r.report_type is ReportType.UODO and not r.not_applicable),
            None,
        ),
        # przypomnienie, gdzie szukać progów – wg sektora z „Danych o firmie” (bez ściągi)
        "thresholds": thresholds_pointer(entity.sector if entity else None),
        "now_input": _now_input(now),
        "forms": {t.value for t in FORMS},
        "missing_of": lambda r: missing_fields(r, current_content(db, r), fields_for(db, r)),
        "can_add_progress": can_add_progress(db, incident),
        "can_add_interim": can_add_interim(db, incident),
        "assessment": db.scalars(
            select(ClassificationAssessment)
            .where(ClassificationAssessment.incident_id == incident.id)
            .order_by(ClassificationAssessment.id.desc())
        ).first(),
    } | extra
    if tab == "notatki":
        context["notes"] = db.execute(
            select(IncidentNote, User)
            .join(User, IncidentNote.author_id == User.id)
            .where(IncidentNote.incident_id == incident.id)
            .order_by(IncidentNote.id.desc())
        ).all()
    if tab == "historia":
        report_ids = [r.id for r in reports]
        note_ids = db.scalars(
            select(IncidentNote.id).where(IncidentNote.incident_id == incident.id)
        )
        log = db.execute(
            select(AuditLog, User)
            .outerjoin(User, AuditLog.user_id == User.id)
            .where(
                or_(
                    and_(AuditLog.table_name == "incident", AuditLog.record_id == incident.id),
                    and_(AuditLog.table_name == "report", AuditLog.record_id.in_(report_ids)),
                    and_(
                        AuditLog.table_name == "incident_note",
                        AuditLog.record_id.in_(list(note_ids)),
                    ),
                )
            )
            .order_by(AuditLog.id.desc())
        ).all()
        people = people_names(db, person_ids(log))
        names = {r.id: REPORT_NAMES[r.report_type] for r in reports}
        context["history"] = history_rows(log, names, people)
        # kto zmienił status / zarejestrował – z dziennika zmian (przejście nie ma pola osoby)
        context["actors"] = {
            ("rejestracja" if table == "incident" else record_id): f"{u.first_name} {u.last_name}"
            for record_id, table, u in db.execute(
                select(AuditLog.record_id, AuditLog.table_name, User)
                .join(User, AuditLog.user_id == User.id)
                .where(
                    AuditLog.action == "INSERT",
                    or_(
                        and_(AuditLog.table_name == "incident", AuditLog.record_id == incident.id),
                        and_(
                            AuditLog.table_name == "status_transition",
                            AuditLog.record_id.in_([t.id for t in incident.transitions]),
                        ),
                    ),
                )
            )
        }
    return render(request, "incidents/detail.html", session, status_code=status_code, **context)


def _back(incident: Incident, tab: str, info: str) -> RedirectResponse:
    url = f"/incydenty/{incident.id}?zakladka={tab}&info={info}"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


@router.get("/{incident_id}")
def detail_page(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    zakladka: str = "podstawowe",
    info: str = "",
):
    incident = _incident(db, incident_id)
    return _detail(request, db, session, now, incident, zakladka, info=info)


# --- zmiana statusu (decyzja autora 13: Kierownik i Pracownik) ------------------------------------


@router.post("/{incident_id}/status", dependencies=[Depends(check_csrf)])
def status_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    target: Annotated[str, Form()],
    comment: Annotated[str, Form()] = "",
    lessons_learned: Annotated[str, Form()] = "",
    rejection_reason: Annotated[str, Form()] = "",
    csirt_notice: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    form = {"target": target, "comment": comment, "lessons_learned": lessons_learned}
    form |= {"rejection_reason": rejection_reason, "csirt_notice": csirt_notice}
    try:
        if target not in IncidentStatus.__members__:
            raise ValueError("Nieznany status")
        change_status(
            db,
            incident,
            IncidentStatus(target),
            TransitionRequest(
                comment=comment.strip() or None,
                lessons_learned=lessons_learned.strip() or None,
                rejection_reason=rejection_reason.strip() or None,
                csirt_notice=csirt_notice.strip() or None,
            ),
            at=now,
        )
    except ValueError as error:  # TransitionError, ReportRuleError – komunikat dla użytkownika
        db.rollback()
        incident = _incident(db, incident_id)
        return _detail(
            request,
            db,
            session,
            now,
            incident,
            "podstawowe",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            status_form=form,
        )
    if target in FINAL_TARGETS and confirm != "tak":
        # zamknięcia i odrzucenia nie da się cofnąć: najpierw podsumowanie, nic nie zapisane
        db.rollback()
        return _detail(
            request,
            db,
            session,
            now,
            _incident(db, incident_id),
            "podstawowe",
            status_form=form,
            status_confirm=target,
        )
    db.commit()
    # po przejściu do Analizy od razu zakładka oceny – kolejny krok to klasyfikacja
    return _back(incident, "analiza" if target == "ANALIZA" else "podstawowe", "status")


# --- klasyfikacja wg art. 11 ust. 4 UKSC ----------------------------------------------------------


def _optional_int(value: str, name: str) -> int | None:
    if not value.strip():
        return None
    if not value.strip().isdecimal():
        raise ValueError(f"{name}: podaj liczbę całkowitą (bez spacji i znaków)")
    if len(value.strip()) > 9:  # kolumna INTEGER – do ok. 2 mld
        raise ValueError(f"{name}: zbyt duża liczba")
    return int(value)


@router.post("/{incident_id}/klasyfikacja", dependencies=[Depends(check_csrf)])
def classify_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    is_serious: Annotated[str, Form()] = "",
    justification: Annotated[str, Form()] = "",
    affected_users: Annotated[str, Form()] = "",
    impact_duration_minutes: Annotated[str, Form()] = "",
    geographic_scope: Annotated[str, Form()] = "",
    sector_factors: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    form = {"is_serious": is_serious, "justification": justification}
    form |= {"affected_users": affected_users, "impact_duration_minutes": impact_duration_minutes}
    form |= {"geographic_scope": geographic_scope, "sector_factors": sector_factors}
    try:
        if is_serious not in ("tak", "nie"):
            raise ValueError("Wybierz wynik oceny: incydent poważny – tak albo nie")
        classify(
            db,
            incident,
            is_serious=is_serious == "tak",
            justification=justification,
            at=now,
            affected_users=_optional_int(affected_users, "Liczba użytkowników"),
            impact_duration_minutes=_optional_int(impact_duration_minutes, "Czas oddziaływania"),
            geographic_scope=geographic_scope.strip() or None,
            sector_factors=sector_factors.strip() or None,
        )
    except ValueError as error:
        db.rollback()
        incident = _incident(db, incident_id)
        return _detail(
            request,
            db,
            session,
            now,
            incident,
            "analiza",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            classify_form=form,
        )
    db.commit()
    return _back(incident, "raporty" if incident.is_serious else "analiza", "klasyfikacja")


# --- przekazanie raportu (system z art. 46 ust. 1 UKSC) -------------------------------------------


@router.post("/{incident_id}/raporty/{report_id}/przekazany", dependencies=[Depends(check_csrf)])
def submitted_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    report_id: int,
    submitted_at: Annotated[str, Form()],
    reference_number: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)  # najpierw incydent, potem raport
    report = _report_of(db, incident, report_id, lock=True)
    try:
        moment = _local_input(submitted_at, "Moment przekazania")
        if moment is None:
            raise ValueError("Podaj moment przekazania")
        if moment > now + FUTURE_TOLERANCE:
            raise ValueError("Moment przekazania nie może być w przyszłości")
        mark_submitted(db, report, at=moment, reference_number=reference_number, by=session.user)
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        return _report_page(
            request,
            db,
            session,
            now,
            incident,
            _report_of(db, incident, report_id),
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            submit_form={"submitted_at": submitted_at, "reference_number": reference_number},
        )
    if confirm != "tak":
        # nie do cofnięcia: najpierw podsumowanie z wynikiem „w terminie”, nic nie zapisane
        db.rollback()
        incident = _incident(db, incident_id)
        return _report_page(
            request,
            db,
            session,
            now,
            incident,
            _report_of(db, incident, report_id),
            submit_form={"submitted_at": submitted_at, "reference_number": reference_number},
            submit_confirm=moment,
        )
    db.commit()
    url = f"/incydenty/{incident.id}/raporty/{report.id}?info=przekazany"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


# --- edycja danych podstawowych (decyzje autora 16–18) --------------------------------------------


def _local_value(moment: datetime | None) -> str:
    return moment.astimezone(get_settings().tz).strftime("%Y-%m-%dT%H:%M") if moment else ""


def _edit_page(request, db, session, now, incident, *, form, status_code=200, error=None):
    owners = db.scalars(
        select(User)
        .where(User.is_active.is_(True), User.role.in_([Role.KIEROWNIK, Role.PRACOWNIK]))
        .order_by(User.last_name, User.first_name)
    ).all()
    return render(
        request,
        "incidents/edit.html",
        session,
        status_code=status_code,
        incident=incident,
        form=form,
        owners=owners,
        owner_editable=can_change_owner(session.user, incident),
        original_detected=_now_input(incident.detected_at),
        max_time=_now_input(now),
        error=error,
    )


def _editable(incident: Incident) -> Incident:
    if incident.status not in EDITABLE_STATUSES:
        detail = "Incydent zamknięty albo odrzucony – dane są tylko do odczytu"
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail)
    return incident


@router.get("/{incident_id}/edycja")
def edit_page(request: Request, db: Db, session: Sess, now: Now, incident_id: int):
    incident = _editable(_incident(db, incident_id))
    form = {
        "title": incident.title,
        "description": incident.description,
        "detected_at": _local_value(incident.detected_at),
        "occurred_at": _local_value(incident.occurred_at),
        "owner_id": incident.owner_id,
    }
    return _edit_page(request, db, session, now, incident, form=form)


@router.post("/{incident_id}/edycja", dependencies=[Depends(check_csrf)])
def edit_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    title: Annotated[str, Form()],
    detected_at: Annotated[str, Form()],
    description: Annotated[str, Form()] = "",
    occurred_at: Annotated[str, Form()] = "",
    owner_id: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
):
    incident = _editable(_incident(db, incident_id, lock=True))
    form = {"title": title, "description": description, "detected_at": detected_at}
    form |= {"occurred_at": occurred_at, "reason": reason}
    try:
        if owner_id and not owner_id.isdecimal():
            raise ValueError("Nieprawidłowy opiekun")
        form["owner_id"] = int(owner_id) if owner_id else incident.owner_id
        detected = _local_input(detected_at, "Moment wykrycia")
        if detected is None:
            raise ValueError("Podaj moment wykrycia")
        update_incident(
            db,
            incident,
            by=session.user,
            now=now,
            title=title,
            description=description,
            detected_at=detected,
            occurred_at=_local_input(occurred_at, "Moment wystąpienia"),
            owner_id=form["owner_id"],
            reason=reason,
        )
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        return _edit_page(
            request,
            db,
            session,
            now,
            incident,
            form=form,
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
        )
    db.commit()
    return _back(incident, "podstawowe", "zapisano")


@router.post("/{incident_id}/opieka", dependencies=[Depends(check_csrf)])
def take_over_submit(request: Request, db: Db, session: Sess, now: Now, incident_id: int):
    """„Przejmij opiekę” jednym kliknięciem – ta sama ścieżka co edycja, więc te same
    zasady: Kierownik albo obecny opiekun (decyzja autora nr 17), incydent w toku."""
    incident = _incident(db, incident_id, lock=True)
    try:
        update_incident(
            db,
            incident,
            by=session.user,
            now=now,
            title=incident.title,
            description=incident.description or "",
            detected_at=incident.detected_at,
            occurred_at=incident.occurred_at,
            owner_id=session.user_id,
        )
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        return _detail(
            request,
            db,
            session,
            now,
            incident,
            "podstawowe",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
        )
    db.commit()
    return _back(incident, "podstawowe", "opieka")


# --- notatki (FR-18) i informowanie użytkowników usług (art. 11 ust. 2b UKSC) --------------------


@router.post("/{incident_id}/notatki", dependencies=[Depends(check_csrf)])
def note_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    kind: Annotated[str, Form()] = "",
    text: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id)
    try:
        add_note(db, incident, kind=kind, text=text, by=session.user, at=now)
    except ValueError as error:
        db.rollback()
        return _detail(
            request,
            db,
            session,
            now,
            _incident(db, incident_id),
            "notatki",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            note_form={"kind": kind, "text": text},
        )
    db.commit()
    return _back(incident, "notatki", "notatka")


@router.post("/{incident_id}/uzytkownicy", dependencies=[Depends(check_csrf)])
def users_notice_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    adverse: Annotated[str, Form()] = "",
    informed_at: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    form = {"adverse": adverse, "informed_at": informed_at, "note": note}
    try:
        if adverse not in ("tak", "nie"):
            raise ValueError("Wybierz, czy incydent ma niekorzystny wpływ na świadczenie usług")
        record_users_notice(
            db,
            incident,
            adverse=adverse == "tak",
            note=note,
            informed_at=_local_input(informed_at, "Moment poinformowania"),
            now=now,
        )
    except ValueError as error:
        db.rollback()
        return _detail(
            request,
            db,
            session,
            now,
            _incident(db, incident_id),
            "podstawowe",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            users_form=form,
        )
    db.commit()
    return _back(incident, "podstawowe", "uzytkownicy")


# --- tor RODO: naruszenie ochrony danych osobowych (decyzje autora 31–33) ---------------------


@router.post("/{incident_id}/rodo", dependencies=[Depends(check_csrf)])
def breach_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    breach: Annotated[str, Form()] = "",
    found_at: Annotated[str, Form()] = "",
    risk: Annotated[str, Form()] = "",
    justification: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    form = {"breach": breach, "found_at": found_at, "risk": risk, "justification": justification}
    try:
        record_breach(
            db,
            incident,
            breach=breach,
            found_at=_local_input(found_at, "Moment stwierdzenia naruszenia"),
            risk=risk,
            justification=justification,
            now=now,
        )
    except ValueError as error:
        db.rollback()
        return _detail(
            request,
            db,
            session,
            now,
            _incident(db, incident_id),
            "analiza",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            breach_form=form,
        )
    db.commit()
    return _back(incident, "analiza", "rodo")


@router.post("/{incident_id}/rodo-osoby", dependencies=[Depends(check_csrf)])
def subjects_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    notified: Annotated[str, Form()] = "",
    exemption: Annotated[str, Form()] = "",
    notified_at: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    form = {"notified": notified, "exemption": exemption, "notified_at": notified_at, "note": note}
    try:
        if notified not in ("tak", "nie"):
            raise ValueError(
                "Wybierz: zawiadomiono osoby albo stosuje się wyjątek z art. 34 ust. 3"
            )
        record_subjects_notice(
            db,
            incident,
            notified=notified == "tak",
            exemption=exemption,
            notified_at=_local_input(notified_at, "Moment zawiadomienia"),
            note=note,
            now=now,
        )
    except ValueError as error:
        db.rollback()
        return _detail(
            request,
            db,
            session,
            now,
            _incident(db, incident_id),
            "analiza",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            subjects_form=form,
        )
    db.commit()
    return _back(incident, "analiza", "rodo-osoby")


# --- treść raportu (moduł 6b – pola wg ustawy) --------------------------------------------------


def _report_of(db: Session, incident: Incident, report_id: int, *, lock: bool = False) -> Report:
    """Raport incydentu albo 404. `lock` – przy zapisie: blokada wiersza do końca transakcji
    (SELECT … FOR UPDATE), żeby zapis szkicu i oznaczenie „przekazany” nie przeplotły się."""
    report = db.get(Report, report_id, with_for_update=lock, populate_existing=lock)
    if report is None or report.incident_id != incident.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nie ma takiego raportu")
    return report


def _report_page(
    request,
    db,
    session,
    now,
    incident,
    report,
    *,
    form=None,
    error=None,
    info="",
    status_code=200,
    submit_form=None,
    submit_confirm=None,
    unsaved=False,
):
    content = current_content(db, report) if has_form(report) else report.content or {}
    entity = db.get(Entity, 1)
    siblings = list(db.scalars(select(Report).where(Report.incident_id == incident.id)))
    own = next(
        r
        for r in report_deadlines(entity.entity_type if entity else None, incident, siblings, now)
        if r.report.id == report.id
    )
    suggested: set[str] = set()  # pola wypełnione podpowiedzią – jeszcze niezapisane
    if form is None:
        form = {k: v for k, v in content.items() if isinstance(v, str)}
        for key in ("reporter", "contact"):
            form[key] = str((content.get(key) or {}).get("user_id") or "")
        form["secret"] = content.get("secret") or {}
        for key, value in suggestions(db, report).items():
            if not form.get(key):  # podpowiedź tylko do pustego pola
                form[key] = value
                suggested.add(key)
    return render(
        request,
        "incidents/report.html",
        session,
        status_code=status_code,
        incident=incident,
        report=report,
        report_name=REPORT_NAMES[report.report_type],
        fields=fields_for(db, report),
        content=content,
        form=form,
        people=eligible_people(db),
        missing=missing_items(report, content, fields_for(db, report)) if has_form(report) else [],
        editable=has_form(report) and report.submitted_at is None,
        error=error,
        info=info,
        now_input=_now_input(now),
        submit_form=submit_form or {},
        submit_confirm=submit_confirm,
        suggested=suggested,
        unsaved=unsaved,
        own=own,
        time_left=lambda due: time_left(due, now),
    )


@router.get("/{incident_id}/raporty/{report_id}")
def report_page(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    report_id: int,
    info: str = "",
):
    incident = _incident(db, incident_id)
    report = _report_of(db, incident, report_id)
    return _report_page(request, db, session, now, incident, report, info=info)


async def _form_data(request: Request) -> dict[str, str]:
    """Pola formularza raportu (różne dla typów). Osobno, żeby sam zapis – z czekaniem na blokadę
    w bazie – szedł w wątku roboczym i nie wstrzymywał innych żądań."""
    return {k: str(v) for k, v in (await request.form()).items()}


@router.post("/{incident_id}/raporty/{report_id}", dependencies=[Depends(check_csrf)])
def report_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    report_id: int,
    data: Annotated[dict[str, str], Depends(_form_data)],
):
    incident = _incident(db, incident_id, lock=True)  # najpierw incydent, potem raport
    report = _report_of(db, incident, report_id, lock=True)
    try:
        save_content(db, report, by=session.user, data=data)
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        report = _report_of(db, incident, report_id)
        form = data | {"secret": {k[7:]: True for k, v in data.items() if k.startswith("secret_")}}
        return _report_page(
            request,
            db,
            session,
            now,
            incident,
            report,
            form=form,
            error=str(error),
            status_code=status.HTTP_400_BAD_REQUEST,
            unsaved=True,  # wpisana treść jest tylko na stronie – ostrzeżenie przy wyjściu działa
        )
    db.commit()
    url = f"/incydenty/{incident.id}/raporty/{report.id}?info=zapisano"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


# --- wniosek CSIRT, sprawozdanie z postępu, wydruk (moduł 6c; decyzje autora nr 8–9) -----------


@router.post("/{incident_id}/wniosek-csirt", dependencies=[Depends(check_csrf)])
def interim_request_submit(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    requested_at: Annotated[str, Form()],
    due_at: Annotated[str, Form()],
    scope: Annotated[str, Form()] = "",
):
    incident = _incident(db, incident_id, lock=True)
    try:
        requested, due = _local_input(requested_at, "Wpływ wniosku"), _local_input(due_at, "Termin")
        if requested is None or due is None:
            raise ValueError("Podaj datę wpływu wniosku i termin z wniosku")
        report = add_interim_request(
            db, incident, by=session.user, now=now, requested_at=requested, due_at=due, scope=scope
        )
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        form = {"requested_at": requested_at, "due_at": due_at, "scope": scope}
        return _detail(
            request,
            db,
            session,
            now,
            incident,
            "raporty",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
            interim_form=form,
        )
    db.commit()
    url = f"/incydenty/{incident.id}/raporty/{report.id}?info=utworzono"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


@router.post("/{incident_id}/sprawozdanie-z-postepu", dependencies=[Depends(check_csrf)])
def progress_submit(request: Request, db: Db, session: Sess, now: Now, incident_id: int):
    incident = _incident(db, incident_id, lock=True)
    try:
        report = add_progress_report(db, incident, by=session.user)
    except (ValueError, PermissionError) as error:
        db.rollback()
        incident = _incident(db, incident_id)
        return _detail(
            request,
            db,
            session,
            now,
            incident,
            "raporty",
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
        )
    db.commit()
    url = f"/incydenty/{incident.id}/raporty/{report.id}?info=utworzono"
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


@router.get("/{incident_id}/raporty/{report_id}/druk")
def report_print(
    request: Request, db: Db, session: Sess, now: Now, incident_id: int, report_id: int
):
    """Widok do druku / zapisu jako PDF z przeglądarki (FR-08, decyzja autora nr 2) –
    pola w brzmieniu ustawy, oznaczenie tajemnic widoczne (FR-11, art. 12 ust. 8)."""
    incident = _incident(db, incident_id)
    report = _report_of(db, incident, report_id)
    fields = fields_for(db, report)
    content = current_content(db, report)
    return render(
        request,
        "incidents/report_print.html",
        session,
        incident=incident,
        report=report,
        report_name=REPORT_NAMES[report.report_type],
        fields=fields,
        content=content,
        missing=missing_fields(report, content, fields),
        now=now,
    )
