"""Dziennik zmian dla całej aplikacji (FR-10, art. 10 ust. 4 i 6 UKSC; decyzja autora nr 30).

Kierownik widzi obsługę incydentów i dane o firmie, Administrator – konta, logowania i dane
o firmie. Wpisy od najnowszego, po 50 na stronę.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_session, render, require_role
from app.db import get_db
from app.models import (
    AuditLog,
    ClassificationAssessment,
    IncidentNote,
    Report,
    Role,
    StatusTransition,
    User,
    UserSession,
)
from app.services.display import history_rows, people_names, person_ids
from app.services.register import REPORT_NAMES

router = APIRouter(
    prefix="/dziennik",
    include_in_schema=False,
    dependencies=[Depends(require_role(Role.KIEROWNIK, Role.ADMIN))],
)

PAGE = 50
SCOPES = {
    Role.KIEROWNIK: (
        "incident",
        "report",
        "status_transition",
        "classification_assessment",
        "incident_note",
        "entity",
    ),
    Role.ADMIN: ("app_user", "user_session", "entity"),
}
KIND_LABELS = {  # filtr „Rodzaj”
    "incident": "incydenty",
    "report": "raporty",
    "status_transition": "zmiany statusu",
    "classification_assessment": "oceny klasyfikacji",
    "incident_note": "notatki",
    "entity": "dane o firmie",
    "app_user": "konta",
    "user_session": "logowania",
}
# tabele z polem incident_id – odnośnik do incydentu przy wpisie
_BY_INCIDENT = {
    "report": Report,
    "status_transition": StatusTransition,
    "classification_assessment": ClassificationAssessment,
    "incident_note": IncidentNote,
}


@router.get("")
def audit_page(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    session: Annotated[UserSession, Depends(current_session)],
    rodzaj: str = "",
    strona: int = 1,
):
    tables = SCOPES[session.user.role]
    chosen = (rodzaj,) if rodzaj in tables else tables
    page = max(strona, 1)
    log = db.execute(
        select(AuditLog, User)
        .outerjoin(User, AuditLog.user_id == User.id)
        .where(AuditLog.table_name.in_(chosen))
        .order_by(AuditLog.id.desc())
        .offset((page - 1) * PAGE)
        .limit(PAGE + 1)  # jeden więcej – czy jest następna strona
    ).all()
    more = len(log) > PAGE
    log = log[:PAGE]

    incident_of: dict[tuple[str, int], int] = {}
    for table, model in _BY_INCIDENT.items():
        ids = [e.record_id for e, _ in log if e.table_name == table and e.record_id]
        for record_id, incident_id in db.execute(
            select(model.id, model.incident_id).where(model.id.in_(ids))
        ):
            incident_of[(table, record_id)] = incident_id
    report_ids = [e.record_id for e, _ in log if e.table_name == "report" and e.record_id]
    names = {
        r.id: REPORT_NAMES[r.report_type]
        for r in db.scalars(select(Report).where(Report.id.in_(report_ids)))
    }
    rows = history_rows(log, names, people_names(db, person_ids(log)))
    for row in rows:
        if row["table"] == "incident":
            row["incident_id"] = row["record_id"]
        else:
            row["incident_id"] = incident_of.get((row["table"], row["record_id"]))
    return render(
        request,
        "audit.html",
        session,
        rows=rows,
        kinds=[(t, KIND_LABELS[t]) for t in tables],
        rodzaj=rodzaj if rodzaj in tables else "",
        page=page,
        more=more,
    )
