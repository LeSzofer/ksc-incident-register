"""Rejestracja incydentu i strona szczegółów (FR-01; moduł 5c). Kierownik i Pracownik.

Decyzje autora (DECYZJE-MODUL5.md, 11–12): formularz – minimum (tytuł, moment wykrycia,
opcjonalnie wystąpienie i opis), opiekun = osoba rejestrująca; zakładki: podstawowe, raporty,
historia (statusy i dziennik zmian).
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
from app.models import AuditLog, Entity, Incident, Report, Role, User, UserSession
from app.services.deadlines import local_to_utc
from app.services.incidents import register_incident
from app.services.register import report_deadlines, state_of

router = APIRouter(
    prefix="/incydenty",
    include_in_schema=False,
    dependencies=[Depends(require_role(Role.KIEROWNIK, Role.PRACOWNIK))],
)

Db = Annotated[Session, Depends(get_db)]
Sess = Annotated[UserSession, Depends(current_session)]
Now = Annotated[datetime, Depends(get_now)]
TABS = {"podstawowe": "Podstawowe", "raporty": "Raporty", "historia": "Historia"}
FUTURE_TOLERANCE = timedelta(minutes=1)  # różnica zegarów przeglądarki i serwera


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
    return local_to_utc(local)


def _now_input(now: datetime) -> str:
    return now.astimezone(get_settings().tz).strftime("%Y-%m-%dT%H:%M")


@router.get("/nowy")
def new_page(request: Request, session: Sess, now: Now):
    form = {"detected_at": _now_input(now)}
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
    return RedirectResponse(f"/incydenty/{incident.id}?nowy=1", status.HTTP_303_SEE_OTHER)


@router.get("/{incident_id}")
def detail_page(
    request: Request,
    db: Db,
    session: Sess,
    now: Now,
    incident_id: int,
    zakladka: str = "podstawowe",
    nowy: bool = False,
):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nie ma takiego incydentu")
    tab = zakladka if zakladka in TABS else "podstawowe"
    reports = list(db.scalars(select(Report).where(Report.incident_id == incident.id)))
    entity = db.get(Entity, 1)
    context = {
        "incident": incident,
        "state": state_of(incident.status),
        "owner": db.get(User, incident.owner_id) if incident.owner_id else None,
        "tabs": TABS,
        "tab": tab,
        "created": nowy,
        "reports": report_deadlines(entity.entity_type if entity else None, incident, reports, now),
    }
    if tab == "historia":
        report_ids = [r.id for r in reports]
        context["log"] = db.execute(
            select(AuditLog, User)
            .outerjoin(User, AuditLog.user_id == User.id)
            .where(
                or_(
                    and_(AuditLog.table_name == "incident", AuditLog.record_id == incident.id),
                    and_(AuditLog.table_name == "report", AuditLog.record_id.in_(report_ids)),
                )
            )
            .order_by(AuditLog.id.desc())
        ).all()
    return render(request, "incidents/detail.html", session, **context)
