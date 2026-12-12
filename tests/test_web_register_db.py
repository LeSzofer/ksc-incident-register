"""Lista incydentów w przeglądarce (moduł 5b). Dane fikcyjne."""

from datetime import timedelta

import pytest

from app.models import Role
from app.services.incident_workflow import IncidentStatus
from app.services.incidents import register_incident
from tests.test_register_db import DETECTED, _profile, _serious
from tests.web import login, make_user


@pytest.fixture
def employee_web(web, db, clock):
    _profile(db)
    make_user(db)
    login(web)
    clock.now = DETECTED + timedelta(hours=2)
    return web


def test_pusty_rejestr(employee_web):
    page = employee_web.get("/").text
    assert "Rejestr jest pusty" in page


def test_wiersz_z_kolorem_stanu_i_terminem(employee_web, db):
    incident = _serious(db)
    page = employee_web.get("/").text
    assert incident.number in page and "Ransomware SCADA" in page
    assert 'class="st-w-toku' in page and "Sklasyfikowany" in page
    assert 'aria-label="Najbliższy termin"' in page and "zostało" in page  # pasek wokandy
    assert "Wczesne ostrzeżenie" in page and "05.12.2026 08:15" in page  # 04.12 08:15 + 24 h
    assert "termin biegnie" in page  # nie „w toku” – to nazwa stanu incydentu
    assert 'class="own" data-label="Opiekun"' in page  # podpis pola w karcie na telefonie (F23)


def test_przekroczony_termin_wyrozniony(employee_web, db, clock):
    _serious(db)
    clock.now = DETECTED + timedelta(hours=25)
    page = employee_web.get("/").text
    assert "dl-przekroczony" in page and "przekroczony" in page


def test_filtry_w_adresie(employee_web, db):
    rejected = register_incident(db, title="Fałszywy alarm IDS", detected_at=DETECTED)
    rejected.status = IncidentStatus.ODRZUCONY
    register_incident(db, title="DDoS portalu", detected_at=DETECTED)
    db.flush()
    page = employee_web.get("/?stan=odrzucone").text
    assert "Fałszywy alarm IDS" in page and "DDoS portalu" not in page
    tab = 'href="/?stan=odrzucone" aria-current="page">Odrzucone <span class="count">(1)</span>'
    assert tab in page
    page = employee_web.get("/?q=ddos").text
    assert "DDoS portalu" in page and "Fałszywy alarm" not in page
    assert "Brak incydentów spełniających filtry" in employee_web.get("/?opiekun=ja").text
    assert "Brak incydentów spełniających filtry" in employee_web.get("/?moje=true").text  # dawny
    assert "DDoS portalu" in employee_web.get("/?stan=cokolwiek").text  # zły filtr = wszystkie
    page = employee_web.get("/?q=ddos&opiekun=brak").text  # zakładki zachowują filtry
    assert 'href="/?stan=w-toku&amp;q=ddos&amp;opiekun=brak"' in page
    assert "DDoS portalu" in page and "bez opiekuna" in page  # F12


def test_zakladka_zalegle_raporty(employee_web, db):
    incident = _serious(db)
    incident.status = IncidentStatus.ZAMKNIETY  # zamknięty, wczesne ostrzeżenie nieprzekazane
    register_incident(db, title="DDoS portalu", detected_at=DETECTED)
    db.flush()
    page = employee_web.get("/?stan=zalegle").text
    assert "Ransomware SCADA" in page and "DDoS portalu" not in page
    assert "Zamknięty – raport czeka" in page
    assert 'aria-current="page">Zamknięte – raport czeka <span class="count">(1)</span>' in page


def test_kierownik_widzi_caly_rejestr(web, db, clock):
    _profile(db)
    make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")
    register_incident(db, title="DDoS portalu", detected_at=DETECTED)
    login(web, "kierownik")
    clock.now = DETECTED
    assert "DDoS portalu" in web.get("/").text


def test_tytul_jest_tekstem_nie_kodem(employee_web, db):
    register_incident(db, title="<script>alert(1)</script>", detected_at=DETECTED)
    page = employee_web.get("/").text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
