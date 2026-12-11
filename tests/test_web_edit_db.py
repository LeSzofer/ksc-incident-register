"""Edycja danych incydentu (moduł 5e, decyzje autora 16–18). Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Report, Role
from app.services.deadlines import ReportType
from app.services.incident_workflow import IncidentStatus as S
from app.services.incident_workflow import TransitionRequest
from app.services.incidents import change_status, mark_submitted, register_incident
from app.services.register import list_incidents
from tests.test_register_db import DETECTED, _profile, _serious, _t
from tests.web import csrf_of, login, make_user

NOW = DETECTED + timedelta(hours=2)  # 04.12.2026 10:15


@pytest.fixture
def owner(db):
    _profile(db)
    return make_user(db, "opiekun")


@pytest.fixture
def incident(db, owner):
    return register_incident(
        db, title="Skan portów", detected_at=DETECTED, description="Opis", owner_id=owner.id
    )


@pytest.fixture
def owner_web(web, owner, clock):
    login(web, "opiekun")
    clock.now = NOW
    return web


def _edit(web, incident, **fields):
    token = csrf_of(web.get(f"/incydenty/{incident.id}/edycja"))
    data = {
        "csrf_token": token,
        "title": "Skan portów",
        "description": "Opis",
        "detected_at": "2026-12-04T08:15",
        "occurred_at": "",
        "owner_id": str(incident.owner_id or ""),
    }
    return web.post(f"/incydenty/{incident.id}/edycja", data=data | fields)


def _last_log(db, incident) -> AuditLog:
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == "incident", AuditLog.record_id == incident.id)
        .order_by(AuditLog.id.desc())
    ).first()


def test_edycja_tytulu_opisu_i_wystapienia(owner_web, db, incident, owner):
    response = _edit(
        owner_web,
        incident,
        title="Skan portów VPN",
        description="Nowy",
        occurred_at="2026-12-04T08:00",
    )
    assert response.headers["location"].endswith("zakladka=podstawowe&info=zapisano")
    assert incident.title == "Skan portów VPN" and incident.description == "Nowy"
    assert incident.occurred_at == _t("2026-12-04 08:00")
    assert _last_log(db, incident).user_id == owner.id


def test_zmiana_wykrycia_wymaga_powodu_i_przesuwa_termin(owner_web, db, incident):
    response = _edit(owner_web, incident, detected_at="2026-12-04T07:15")
    assert response.status_code == 400 and "wymaga powodu" in response.text
    assert incident.detected_at == DETECTED
    _edit(owner_web, incident, detected_at="2026-12-04T07:15", reason="Literówka w godzinie")
    assert incident.detected_at == _t("2026-12-04 07:15")
    assert _last_log(db, incident).comment == "Literówka w godzinie"
    (row,) = list_incidents(db, now=NOW)
    assert row.next_deadline.due_at == _t("2026-12-05 07:15")  # 24 h od nowego wykrycia


def test_wykrycie_zablokowane_po_przekazaniu_do_csirt(web, db, clock):
    _profile(db)
    make_user(db)
    incident = _serious(db)
    report = db.scalars(
        select(Report).where(
            Report.incident_id == incident.id, Report.report_type == ReportType.EARLY_WARNING
        )
    ).one()
    mark_submitted(db, report, at=NOW, reference_number="EW-1")
    login(web)
    clock.now = NOW
    response = _edit(web, incident, detected_at="2026-12-04T07:15", reason="Korekta")
    assert response.status_code == 400 and "poszedł już do CSIRT" in response.text


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"title": " "}, "Tytuł incydentu jest wymagany"),
        ({"detected_at": "2026-12-04T11:00", "reason": "x"}, "w przyszłości"),
        ({"occurred_at": "2026-12-04T09:00"}, "późniejszy niż moment wykrycia"),
        ({"owner_id": "abc"}, "Nieprawidłowy opiekun"),
    ],
)
def test_bledy_edycji(owner_web, incident, fields, message):
    response = _edit(owner_web, incident, **fields)
    assert response.status_code == 400 and message in response.text


def test_wykrycie_nie_pozniej_niz_pierwsza_zmiana_statusu(owner_web, db, incident):
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=_t("2026-12-04 09:00"))
    response = _edit(owner_web, incident, detected_at="2026-12-04T09:30", reason="Korekta")
    assert response.status_code == 400 and "pierwsza zmiana statusu" in response.text


def test_zamkniety_tylko_do_odczytu(owner_web, db, incident):
    incident.status = S.ZAMKNIETY
    db.flush()
    assert owner_web.get(f"/incydenty/{incident.id}/edycja").status_code == 403
    assert "Edytuj dane" not in owner_web.get(f"/incydenty/{incident.id}").text


# --- opiekun (decyzja 17: Kierownik i obecny opiekun) ---------------------------------------------


def test_opiekun_przekazuje_sprawe(owner_web, db, incident):
    colleague = make_user(db, "kolega")
    _edit(owner_web, incident, owner_id=str(colleague.id))
    assert incident.owner_id == colleague.id


def test_inny_pracownik_nie_zmienia_opiekuna(web, db, clock, incident):
    other = make_user(db, "inny")
    login(web, "inny")
    clock.now = NOW
    assert (
        "Opiekuna zmienia Kierownik albo obecny opiekun"
        in web.get(f"/incydenty/{incident.id}/edycja").text
    )
    response = _edit(web, incident, owner_id=str(other.id))
    assert response.status_code == 400 and "obecny opiekun" in response.text


def test_kierownik_przydziela_incydent(web, db, clock, incident):
    manager = make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")
    login(web, "kierownik")
    clock.now = NOW
    _edit(web, incident, owner_id=str(manager.id))
    assert incident.owner_id == manager.id


@pytest.mark.parametrize("kind", ["admin", "nieaktywny"])
def test_opiekunem_tylko_aktywny_kierownik_lub_pracownik(owner_web, db, incident, kind):
    if kind == "admin":
        candidate = make_user(db, "admin", Role.ADMIN)
    else:
        candidate = make_user(db, "nieaktywny", is_active=False)
    response = _edit(owner_web, incident, owner_id=str(candidate.id))
    assert response.status_code == 400 and "aktywny Kierownik albo Pracownik" in response.text


# --- „Przejmij opiekę” (ocena F37, decyzja autora nr 17) -------------------------------------


def _take_over(web, incident):
    token = csrf_of(web.get(f"/incydenty/{incident.id}"))
    return web.post(f"/incydenty/{incident.id}/opieka", data={"csrf_token": token})


def test_kierownik_przejmuje_opieke(web, db, clock, incident):
    manager = make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")
    login(web, "kierownik")
    clock.now = NOW
    assert "Przejmij opiekę" in web.get(f"/incydenty/{incident.id}").text
    response = _take_over(web, incident)
    assert response.headers["location"].endswith("info=opieka")
    assert incident.owner_id == manager.id
    page = web.get(f"/incydenty/{incident.id}?zakladka=historia").text
    assert "opiekun: Jan Kowalski → Jan Kowalski" in page  # obie osoby testowe: Jan Kowalski
    assert "Przejmij opiekę" not in web.get(f"/incydenty/{incident.id}").text  # już opiekun


def test_pracownik_nie_przejmuje_cudzego(web, db, clock, incident, owner):
    make_user(db, "inny")
    login(web, "inny")
    clock.now = NOW
    assert "Przejmij opiekę" not in web.get(f"/incydenty/{incident.id}").text
    response = _take_over(web, incident)
    assert response.status_code == 400 and "Opiekuna zmienia Kierownik" in response.text
    assert incident.owner_id == owner.id


def test_historia_z_osoba_i_od_najnowszego(owner_web, db, incident, owner):
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=NOW)
    db.flush()
    page = owner_web.get(f"/incydenty/{incident.id}?zakladka=historia").text
    statuses = page.split("<h2>Statusy</h2>")[1].split("</ol>")[0]
    assert statuses.index("Zarejestrowany → Analiza") < statuses.index(
        "<strong>Zarejestrowany</strong>"
    )
