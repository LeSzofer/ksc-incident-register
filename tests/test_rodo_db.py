"""Tor RODO: naruszenie ochrony danych osobowych (art. 33 i 34 RODO; decyzje autora 31–33).
Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Entity, Report
from app.services.breach import record_breach, record_subjects_notice
from app.services.deadlines import ReportType, uodo_deadline
from app.services.incident_workflow import IncidentStatus as S
from app.services.incident_workflow import TransitionRequest
from app.services.incidents import change_status, classify, mark_submitted, register_incident
from app.services.register import next_deadline
from app.services.report_content import save_content
from tests.test_register_db import DETECTED, _profile
from tests.test_web_workflow_db import NOW, _post, web_user  # noqa: F401 – fixture
from tests.web import make_user

FOUND = DETECTED + timedelta(minutes=30)


@pytest.fixture
def case(db):
    _profile(db)
    entity = db.get(Entity, 1)
    entity.dpo_name, entity.dpo_email = "Anna Testowa", "iod@energosiec.example"
    user = make_user(db, verified_at=DETECTED)
    incident = register_incident(db, title="Wyciek bazy klientów", detected_at=DETECTED)
    db.flush()
    return {"incident": incident, "user": user}


def _uodo(db, incident):
    return db.scalars(
        select(Report).where(
            Report.incident_id == incident.id, Report.report_type == ReportType.UODO
        )
    ).first()


def _breach(db, incident, risk="ryzyko", **extra):
    data = {"breach": "tak", "found_at": FOUND, "risk": risk, "justification": "", "now": NOW}
    record_breach(db, incident, **(data | extra))


def test_termin_72_godziny_od_stwierdzenia():
    deadline = uodo_deadline(FOUND)
    assert deadline.due_at - deadline.starts_at == timedelta(hours=72)
    assert deadline.legal_basis == "art. 33 ust. 1 RODO"


def test_ocena_tworzy_i_wylacza_zgloszenie(db, case):
    incident = case["incident"]
    with pytest.raises(ValueError, match="72 godziny"):
        _breach(db, incident, found_at=None)
    with pytest.raises(ValueError, match="Uzasadnij"):
        _breach(db, incident, risk="brak")
    _breach(db, incident)
    report = _uodo(db, incident)
    assert report is not None and not report.not_applicable
    # niezależnie od klasyfikacji UKSC: przed klasyfikacją termin UODO też jest na liście
    # incydent niepoważny w rozumieniu UKSC – termin zgłoszenia do UODO nadal biegnie
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=NOW)
    classify(db, incident, is_serious=False, justification="Brak wpływu na usługę", at=NOW)
    reports = list(db.scalars(select(Report).where(Report.incident_id == incident.id)))
    upcoming = next_deadline(db.get(Entity, 1).entity_type, incident, reports, NOW)
    assert upcoming.report_name == "Zgłoszenie do Prezesa UODO"
    assert upcoming.due_at == FOUND + timedelta(hours=72)
    _breach(db, incident, risk="brak", justification="Dane zaszyfrowane")
    assert report.not_applicable


def test_odrzucenie_incydentu_nie_wylacza_zgloszenia_uodo(db, case):
    incident = case["incident"]
    _breach(db, incident)
    change_status(db, incident, S.ODRZUCONY, TransitionRequest(rejection_reason="test"), at=NOW)
    assert not _uodo(db, incident).not_applicable


def test_przekazanie_po_terminie_wymaga_przyczyn(db, case):
    incident, user = case["incident"], case["user"]
    _breach(db, incident)
    report = _uodo(db, incident)
    content = {
        "breach_nature": "Kopia bazy 1000 klientów",
        "breach_consequences": "Ryzyko phishingu",
        "breach_measures": "Zmiana haseł, komunikat",
    }
    save_content(db, report, by=user, data=content)
    late = FOUND + timedelta(hours=80)
    with pytest.raises(ValueError, match="przyczyn opóźnienia"):
        mark_submitted(db, report, at=late, reference_number="UODO-1", by=user)
    save_content(db, report, by=user, data=content | {"delay_reasons": "Analiza zakresu"})
    mark_submitted(db, report, at=late, reference_number="UODO-1", by=user)
    assert report.submitted_at == late
    with pytest.raises(ValueError, match="już przekazane"):
        _breach(db, incident, breach="nie")


def test_zawiadomienie_osob_przy_wysokim_ryzyku(db, case):
    incident = case["incident"]
    _breach(db, incident)
    with pytest.raises(ValueError, match="wysokim ryzykiem"):
        record_subjects_notice(
            db, incident, notified=True, exemption="", notified_at=NOW, note="e-mail", now=NOW
        )
    _breach(db, incident, risk="wysokie")
    with pytest.raises(ValueError, match="wyjątek"):
        record_subjects_notice(
            db, incident, notified=False, exemption="", notified_at=None, note="x", now=NOW
        )
    record_subjects_notice(
        db, incident, notified=False, exemption="a", notified_at=None, note="Szyfrowanie", now=NOW
    )
    assert incident.subjects_exemption == "a" and incident.subjects_notified_at is None


def test_strona_analizy_i_zgloszenia(web_user, db):  # noqa: F811
    entity = db.get(Entity, 1)
    entity.dpo_name, entity.dpo_phone = "Anna Testowa", "600100200"
    incident = register_incident(db, title="Wyciek bazy klientów", detected_at=DETECTED)
    db.flush()
    tab = web_user.get(f"/incydenty/{incident.id}?zakladka=analiza").text
    assert "Naruszenie ochrony danych osobowych (RODO)" in tab and "Nie oceniono" in tab
    response = _post(
        web_user, incident, "rodo", breach="tak", found_at="2026-12-04T08:45", risk="ryzyko"
    )
    assert response.headers["location"].endswith("zakladka=analiza&info=rodo")
    report = _uodo(db, incident)
    page = web_user.get(f"/incydenty/{incident.id}/raporty/{report.id}").text
    assert "Zgłoszenie do Prezesa UODO" in page and "art. 33 ust. 3 lit. a RODO" in page
    assert "Anna Testowa" in page and "600 100 200" in page  # IOD z profilu
    assert "systemem z art. 46" not in page


def test_termin_uodo_bez_typu_podmiotu(db, case):
    """Audyt 12.12: tor RODO nie zależy od typu podmiotu z profilu (UKSC)."""
    incident = case["incident"]
    db.get(Entity, 1).entity_type = None
    _breach(db, incident)
    reports = list(db.scalars(select(Report).where(Report.incident_id == incident.id)))
    upcoming = next_deadline(None, incident, reports, NOW)
    assert upcoming.report_name == "Zgłoszenie do Prezesa UODO"
    assert upcoming.due_at == FOUND + timedelta(hours=72)
