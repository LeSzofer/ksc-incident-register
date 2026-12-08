"""Rejestracja incydentu i strona szczegółów (moduł 5c). Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Incident, Role, User
from tests.test_register_db import DETECTED, _profile, _serious
from tests.web import csrf_of, login, make_entity, make_user

NOW = DETECTED + timedelta(hours=2)  # 04.12.2026 10:15 czasu polskiego


@pytest.fixture
def employee_web(web, db, clock):
    _profile(db)
    make_user(db)
    login(web)
    clock.now = NOW
    return web


def _form(web, **fields):
    page = web.get("/incydenty/nowy")
    data = {
        "csrf_token": csrf_of(page),
        "title": "Ransomware SCADA",
        "detected_at": "2026-12-04T09:00",
    }
    return web.post("/incydenty/nowy", data=data | fields)


def test_formularz_podpowiada_teraz(employee_web):
    page = employee_web.get("/incydenty/nowy").text
    assert 'value="2026-12-04T10:15"' in page  # „teraz” w czasie polskim


def test_rejestracja_i_opiekun(employee_web, db):
    response = _form(employee_web, occurred_at="2026-12-04T08:30", description="Szyfrowanie plików")
    incident = db.scalars(select(Incident)).one()
    assert response.headers["location"] == f"/incydenty/{incident.id}?info=nowy"
    assert incident.number == "INC-2026-0001"
    assert db.get(User, incident.owner_id).login == "pracownik"  # opiekun = rejestrujący
    page = employee_web.get(response.headers["location"]).text
    assert "Jesteś jego opiekunem" in page and "Szyfrowanie plików" in page
    assert "04.12.2026 09:00" in page and "04.12.2026 08:30" in page


def test_rejestracja_jeden_wpis_w_dzienniku(employee_web, db):
    _form(employee_web)
    incident = db.scalars(select(Incident)).one()
    logs = db.scalars(
        select(AuditLog).where(AuditLog.table_name == "incident", AuditLog.record_id == incident.id)
    ).all()
    assert [log.action for log in logs] == ["INSERT"]
    assert logs[0].changes["owner_id"][1] == incident.owner_id


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"title": "  "}, "Tytuł incydentu jest wymagany"),
        ({"detected_at": "2026-12-04T11:00"}, "w przyszłości"),
        ({"occurred_at": "2026-12-04T09:30"}, "późniejszy niż moment wykrycia"),
        ({"detected_at": "wczoraj"}, "nieprawidłowa data"),
        ({"detected_at": "2026-03-29T02:30"}, "nie istnieje"),  # zmiana czasu na letni
    ],
)
def test_bledy_formularza(employee_web, db, fields, message):
    response = _form(employee_web, **fields)
    assert response.status_code == 400
    assert message in response.text
    assert db.scalars(select(Incident)).first() is None


def test_rejestracja_wymaga_tokenu(employee_web, db):
    data = {"title": "X", "detected_at": "2026-12-04T09:00"}
    assert employee_web.post("/incydenty/nowy", data=data).status_code == 403


def test_administrator_nie_ma_dostepu_do_incydentow(web, db):
    make_entity(db)
    make_user(db, "admin", Role.ADMIN)
    login(web, "admin")
    assert web.get("/incydenty/nowy").status_code == 403


def test_zakladka_raporty_z_terminami(employee_web, db):
    incident = _serious(db)
    page = employee_web.get(f"/incydenty/{incident.id}?zakladka=raporty").text
    assert "Wczesne ostrzeżenie" in page and "05.12.2026 08:15" in page
    assert "Zgłoszenie" in page and "07.12.2026 08:15" in page
    assert page.index("Wczesne ostrzeżenie") < page.index("Zgłoszenie")  # według terminu
    assert 'href="?zakladka=raporty" aria-current="page"' in page


def test_zakladka_historia(employee_web, db):
    _form(employee_web)
    incident = db.scalars(select(Incident)).one()
    page = employee_web.get(f"/incydenty/{incident.id}?zakladka=historia").text
    assert "utworzono incydent" in page and "Jan Kowalski" in page
    assert "tytuł: Ransomware SCADA" in page and "wykryto: 04.12.2026 09:00" in page


def test_historia_z_klasyfikacja_i_raportami(employee_web, db):
    """Błąd z przeglądarki: treść raportu (JSON) w dzienniku wywracała stronę (500)."""
    incident = _serious(db)
    page = employee_web.get(f"/incydenty/{incident.id}?zakladka=historia")
    assert page.status_code == 200
    assert "Zarejestrowany → Analiza" in page.text and "Analiza → Sklasyfikowany" in page.text
    assert "utworzono raport" in page.text
    assert "rodzaj raportu: Wczesne ostrzeżenie" in page.text
    assert "status: Zarejestrowany → Analiza" in page.text  # nazwy statusów po polsku


def test_nieznana_zakladka_i_brak_incydentu(employee_web, db):
    incident = _serious(db)
    page = employee_web.get(f"/incydenty/{incident.id}?zakladka=cokolwiek").text
    assert 'href="?zakladka=podstawowe" aria-current="page"' in page
    assert employee_web.get("/incydenty/999999").status_code == 404


def test_lista_prowadzi_do_szczegolow(employee_web, db):
    incident = _serious(db)
    assert f'href="/incydenty/{incident.id}"' in employee_web.get("/").text
