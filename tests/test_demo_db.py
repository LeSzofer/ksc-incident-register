"""Dane demonstracyjne (moduł 3e) – ładują się do pustej bazy i pokazują stany terminów."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.demo import load_demo
from app.models import Incident, Report, User
from app.services.deadlines import (
    DeadlineStatus,
    EntityType,
    ReportType,
    deadline_status,
    initial_deadlines,
)
from app.services.incident_workflow import IncidentStatus

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _status(db, incident: Incident, report_type: ReportType) -> DeadlineStatus:
    report = db.scalars(
        select(Report).where(Report.incident_id == incident.id, Report.report_type == report_type)
    ).one()
    (deadline,) = [
        d
        for d in initial_deadlines(EntityType.KLUCZOWY, incident.detected_at)
        if d.report_type is report_type
    ]
    return deadline_status(deadline, as_of=NOW, submitted_at=report.submitted_at)


def test_dane_demonstracyjne(db):
    load_demo(db, NOW)
    plc, scada, ups = db.scalars(select(Incident).order_by(Incident.id)).all()

    assert [i.status for i in (plc, scada, ups)] == [
        IncidentStatus.OBSLUGA,
        IncidentStatus.OBSLUGA,
        IncidentStatus.ODRZUCONY,
    ]
    assert _status(db, plc, ReportType.EARLY_WARNING) is DeadlineStatus.PRZEKROCZONY
    assert _status(db, scada, ReportType.EARLY_WARNING) is DeadlineStatus.PRZEKAZANY
    assert _status(db, scada, ReportType.NOTIFICATION) is DeadlineStatus.W_TOKU
    assert sum(u.is_verified for u in db.scalars(select(User))) == 2  # Kierownik i Pracownik


def test_tylko_do_pustej_bazy(db):
    load_demo(db, NOW)
    with pytest.raises(RuntimeError, match="nie jest pusta"):
        load_demo(db, NOW)


def test_nie_laduje_gdy_sa_juz_uzytkownicy(db):
    # np. po python -m app.admin – dane demo tylko do pustej bazy (kolizja loginu „admin”)
    db.add(
        User(
            login="admin",
            password_hash="!",
            role="ADMIN",
            first_name="A",
            last_name="B",
            phone="1",
            email="a@b.example",
        )
    )
    db.flush()
    with pytest.raises(RuntimeError, match="nie jest pusta"):
        load_demo(db, NOW)
