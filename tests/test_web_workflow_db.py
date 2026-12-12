"""Zmiana statusu, klasyfikacja i przekazanie raportu na stronie incydentu (moduł 5d). Fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Entity, Incident, Report, User
from app.services.deadlines import ReportType
from app.services.incident_workflow import IncidentStatus as S
from app.services.incidents import mark_submitted, register_incident
from tests.test_register_db import DETECTED, _profile
from tests.web import NOW as VERIFIED_AT
from tests.web import csrf_of, login, make_user

NOW = DETECTED + timedelta(hours=2)


@pytest.fixture
def web_user(web, db, clock):
    _profile(db)
    make_user(db, verified_at=VERIFIED_AT)  # zweryfikowany Pracownik
    login(web)
    clock.now = NOW
    return web


@pytest.fixture
def incident(db):
    return register_incident(db, title="Ransomware SCADA", detected_at=DETECTED)


def _post(web, incident, path, **data):
    token = csrf_of(web.get(f"/incydenty/{incident.id}"))
    return web.post(f"/incydenty/{incident.id}/{path}", data={"csrf_token": token} | data)


def _status(web, incident, target, **data):
    return _post(web, incident, "status", target=target, **data)


def _classify(web, incident, **data):
    fields = {"is_serious": "tak", "justification": "20 000 odbiorców bez prądu"}
    return _post(web, incident, "klasyfikacja", **(fields | data))


def _report(db, incident, report_type) -> Report:
    return db.scalars(
        select(Report).where(Report.incident_id == incident.id, Report.report_type == report_type)
    ).one()


def test_cala_sciezka_obslugi(web_user, db, incident):
    assert _status(web_user, incident, "ANALIZA").headers["location"].endswith("info=status")
    response = _classify(web_user, incident, affected_users="20000", impact_duration_minutes="90")
    assert response.headers["location"].endswith("zakladka=raporty&info=klasyfikacja")
    assert incident.status is S.SKLASYFIKOWANY and incident.is_serious

    early = _report(db, incident, ReportType.EARLY_WARNING)
    submit = {"submitted_at": "2026-12-04T10:00", "reference_number": "EW-2026-001"}
    response = _post(web_user, incident, f"raporty/{early.id}/przekazany", **submit)
    assert response.status_code == 400 and "Raport niekompletny" in response.text  # FR-07

    # treść wczesnego ostrzeżenia (art. 12 ust. 1) – dane podmiotu, wystąpienie, osoby, odpowiedzi
    db.get(Entity, 1).registry_number = "KRS 0000123456"
    incident.occurred_at = DETECTED - timedelta(minutes=30)
    db.flush()
    pracownik = db.scalars(select(User).where(User.login == "pracownik")).one()
    content = {
        "reporter": str(pracownik.id),
        "contact": str(pracownik.id),
        "duration": "trwa",
        "unlawful": "nie_mozna",
        "other_states": "nie",
    }
    assert _post(web_user, incident, f"raporty/{early.id}", **content).status_code == 303
    # pierwszy krok: podsumowanie z wynikiem, nic nie zapisane
    response = _post(web_user, incident, f"raporty/{early.id}/przekazany", **submit)
    assert response.status_code == 200 and "Sprawdź przed zapisem" in response.text
    assert "w terminie" in response.text and 'name="confirm" value="tak"' in response.text
    assert early.submitted_at is None
    response = _post(web_user, incident, f"raporty/{early.id}/przekazany", **submit, confirm="tak")
    assert response.headers["location"].endswith("info=przekazany")
    assert early.reference_number == "EW-2026-001"

    _status(web_user, incident, "OBSLUGA")
    assert _status(web_user, incident, "ZAMKNIETY").status_code == 400  # brak wniosków
    response = _status(web_user, incident, "ZAMKNIETY", lessons_learned="Segmentacja sieci OT")
    assert "Zamknąć incydent? Tego nie można cofnąć." in response.text
    assert 'value="Segmentacja sieci OT"' in response.text
    assert incident.status is S.OBSLUGA
    _status(web_user, incident, "ZAMKNIETY", lessons_learned="Segmentacja sieci OT", confirm="tak")
    assert incident.status is S.ZAMKNIETY and incident.closed_at == NOW


def test_odrzucenie_najpierw_podsumowanie(web_user, incident):
    response = _status(web_user, incident, "ODRZUCONY", rejection_reason="Test penetracyjny")
    assert response.status_code == 200 and "Odrzucić jako fałszywy alarm?" in response.text
    assert incident.status is S.ZAREJESTROWANY  # nic nie zapisane bez potwierdzenia


def test_przyciski_wg_statusu(web_user, incident):
    page = web_user.get(f"/incydenty/{incident.id}").text
    assert "Rozpocznij analizę" in page and "Odrzuć jako fałszywy alarm" in page
    assert "Zamknij incydent" not in page


def test_cofniecie_wymaga_komentarza(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident, is_serious="nie")
    response = _status(web_user, incident, "ANALIZA")
    assert response.status_code == 400 and "Cofnięcie statusu wymaga komentarza" in response.text
    _status(web_user, incident, "ANALIZA", comment="Nowe informacje od dostawcy")
    assert incident.status is S.ANALIZA


def test_odrzucenie_po_przekazaniu_wymaga_informacji_dla_csirt(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident)
    mark_submitted(
        db, _report(db, incident, ReportType.EARLY_WARNING), at=NOW, reference_number="EW-1"
    )
    page = web_user.get(f"/incydenty/{incident.id}").text
    assert "Informacja przekazana CSIRT" in page
    response = _status(web_user, incident, "ODRZUCONY", rejection_reason="Test penetracyjny")
    assert response.status_code == 400 and "art. 12 ust. 5" in response.text
    _status(
        web_user,
        incident,
        "ODRZUCONY",
        rejection_reason="Test penetracyjny",
        csirt_notice="Uzupełnienie: fałszywy alarm",
        confirm="tak",
    )
    assert incident.status is S.ODRZUCONY


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"is_serious": ""}, "Wybierz wynik oceny"),
        ({"justification": " "}, "Uzasadnienie klasyfikacji jest wymagane"),
        ({"affected_users": "20 tys."}, "podaj liczbę całkowitą"),
    ],
)
def test_bledy_klasyfikacji(web_user, incident, data, message):
    _status(web_user, incident, "ANALIZA")
    response = _classify(web_user, incident, **data)
    assert response.status_code == 400 and message in response.text
    assert incident.status is S.ANALIZA and incident.is_serious is None


def test_klasyfikacja_tylko_w_analizie(web_user, incident):
    response = _classify(web_user, incident)  # status Zarejestrowany
    assert response.status_code == 400 and "niedozwolone" in response.text


def test_nieznany_status(web_user, incident):
    assert _status(web_user, incident, "COKOLWIEK").status_code == 400


def test_niezweryfikowany_nie_oznacza_przekazania(web, db, clock, incident):
    _profile(db)
    make_user(db)  # bez weryfikacji Kierownika
    login(web)
    clock.now = NOW
    _status(web, incident, "ANALIZA")
    _classify(web, incident)
    early = _report(db, incident, ReportType.EARLY_WARNING)
    # formularz przekazania – na stronie raportu
    page = web.get(f"/incydenty/{incident.id}/raporty/{early.id}").text
    assert "Oznaczyć może tylko osoba zweryfikowana" in page
    response = _post(
        web,
        incident,
        f"raporty/{early.id}/przekazany",
        submitted_at="2026-12-04T10:00",
        reference_number="EW-1",
    )
    assert response.status_code == 400 and "zweryfikowany przez Kierownika" in response.text
    assert early.submitted_at is None


def test_przekazanie_w_przyszlosci_i_cudzy_raport(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident)
    early = _report(db, incident, ReportType.EARLY_WARNING)
    response = _post(
        web_user,
        incident,
        f"raporty/{early.id}/przekazany",
        submitted_at="2026-12-05T10:00",
        reference_number="EW-1",
    )
    assert response.status_code == 400 and "w przyszłości" in response.text
    other = register_incident(db, title="Inny", detected_at=DETECTED)
    response = _post(
        web_user,
        other,
        f"raporty/{early.id}/przekazany",
        submitted_at="2026-12-04T10:00",
        reference_number="EW-1",
    )
    assert response.status_code == 404


def test_usluga_odmawia_niezweryfikowanemu(db, incident):
    _profile(db)
    unverified = make_user(db, "niezweryfikowany")
    incident.status, incident.is_serious = S.SKLASYFIKOWANY, True
    report = Report(incident_id=incident.id, report_type=ReportType.EARLY_WARNING)
    db.add(report)
    db.flush()
    with pytest.raises(PermissionError, match="zweryfikowany"):
        mark_submitted(db, report, at=NOW, reference_number="EW-1", by=unverified)
    assert db.get(Incident, incident.id).status is S.SKLASYFIKOWANY


# --- poprawki po ocenie wyglądu 28/40 (11.12.2026) ----------------------------------------------


def test_zarejestrowany_prowadzi_do_rozpoczecia_analizy(web_user, db, incident):
    page = web_user.get(f"/incydenty/{incident.id}").text
    assert f'href="/incydenty/{incident.id}#zmien-status">Rozpocznij analizę' in page
    tab = web_user.get(f"/incydenty/{incident.id}?zakladka=analiza").text
    assert 'name="target" value="ANALIZA"' in tab  # przycisk w pustym stanie zakładki
    response = _status(web_user, incident, "ANALIZA")
    assert "zakladka=analiza" in response.headers["location"]  # od razu do oceny


def test_alternatywy_statusu_zwiniete(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident)
    page = web_user.get(f"/incydenty/{incident.id}").text
    actions = page.split('<div class="status-actions">')[1]
    assert actions.index("Rozpocznij obsługę") < actions.index("<details")  # naprzód pierwsze
    assert "<summary>Cofnij do analizy…</summary>" in actions
    assert "<summary>Odrzuć jako fałszywy alarm…</summary>" in actions


def test_braki_raportu_z_odnosnikami(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident)
    early = _report(db, incident, ReportType.EARLY_WARNING)
    page = web_user.get(f"/incydenty/{incident.id}/raporty/{early.id}").text
    assert '<a href="#pole-duration">Czas trwania</a>' in page  # odnośnik, nagłówek pierwszy
    assert 'href="#przekazanie">Przejdź do oznaczenia' in page
    assert 'aria-describedby="basis-duration"' in page
    assert 'class="menu-logout"' in page  # „Wyloguj” w menu na telefonie


def test_gdzie_szukac_progow_wg_sektora(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    tab = web_user.get(f"/incydenty/{incident.id}?zakladka=analiza").text
    assert "Uzupełnij sektor" in tab  # profil bez sektora
    entity = db.get(Entity, 1)
    entity.annex, entity.sector, entity.subsector = 1, "Energia", "Energia elektryczna"
    db.flush()
    tab = web_user.get(f"/incydenty/{incident.id}?zakladka=analiza").text
    assert "Dz. U. poz. 2180" in tab and "art. 32 pkt 1" in tab
    assert "smart metering" not in tab  # bez ściągi z wartościami (decyzja autora 12.12)
    assert 'name="justification"' in tab  # ocena nadal ręczna


def test_po_bledzie_zapisu_tresc_oznaczona_jako_niezapisana(web_user, db, incident):
    _status(web_user, incident, "ANALIZA")
    _classify(web_user, incident)
    early = _report(db, incident, ReportType.EARLY_WARNING)
    response = _post(web_user, incident, f"raporty/{early.id}", duration="x" * 10_001)
    assert response.status_code == 400 and 'data-dirty="1"' in response.text
    page = web_user.get(f"/incydenty/{incident.id}/raporty/{early.id}").text
    assert 'data-dirty="1"' not in page  # zwykłe wejście – bez znacznika
