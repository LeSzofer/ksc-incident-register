"""Rejestr incydentów: filtry i najbliższy termin (moduł 5b). Dane fikcyjne."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Entity, Report
from app.services.deadlines import DeadlineStatus, EntityType, ReportType, local_to_utc
from app.services.incident_workflow import IncidentStatus, TransitionRequest
from app.services.incidents import change_status, classify, mark_submitted, register_incident
from app.services.register import in_tab, list_incidents
from tests.web import make_user

S = IncidentStatus
R = ReportType


def _t(text: str) -> datetime:
    return local_to_utc(datetime.fromisoformat(text))


DETECTED = _t("2026-12-04 08:15")


def _profile(db, entity_type=EntityType.KLUCZOWY):
    entity = Entity(name="EnergoSieć Testowa", address="ul. Przykładowa 1", nip="1234563218")
    entity.entity_type = entity_type
    db.add(entity)
    db.flush()


def _serious(db, title="Ransomware SCADA", detected=DETECTED):
    incident = register_incident(db, title=title, detected_at=detected)
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=detected + timedelta(minutes=30))
    classify(
        db,
        incident,
        is_serious=True,
        justification="20 000 odbiorców",
        at=detected + timedelta(hours=1),
    )
    return incident


def _report(db, incident, report_type) -> Report:
    return db.scalars(
        select(Report).where(Report.incident_id == incident.id, Report.report_type == report_type)
    ).one()


def _only(db, now):
    (row,) = list_incidents(db, now=now)
    return row


# --- najbliższy termin ---------------------------------------------------------------------------


def test_najpierw_wczesne_ostrzezenie_24h(db):
    _profile(db)
    _serious(db)
    deadline = _only(db, DETECTED + timedelta(hours=2)).next_deadline
    assert deadline.report_name == "Wczesne ostrzeżenie"
    assert deadline.due_at == DETECTED + timedelta(hours=24)
    assert deadline.status is DeadlineStatus.W_TOKU


def test_stan_terminu_zbliza_sie_i_przekroczony(db):
    _profile(db)
    _serious(db)
    assert _only(db, DETECTED + timedelta(hours=19)).next_deadline.status is (
        DeadlineStatus.ZBLIZAJACY  # zostało mniej niż 25% z 24 h
    )
    assert _only(db, DETECTED + timedelta(hours=25)).next_deadline.status is (
        DeadlineStatus.PRZEKROCZONY
    )


def test_po_wczesnym_ostrzezeniu_zgloszenie_72h(db):
    _profile(db)
    incident = _serious(db)
    mark_submitted(
        db,
        _report(db, incident, R.EARLY_WARNING),
        at=DETECTED + timedelta(hours=3),
        reference_number="EW-1",
    )
    deadline = _only(db, DETECTED + timedelta(hours=4)).next_deadline
    assert deadline.report_name == "Zgłoszenie"
    assert deadline.due_at == DETECTED + timedelta(hours=72)


def test_po_zgloszeniu_sprawozdanie_koncowe_miesiac(db):
    _profile(db)
    incident = _serious(db)
    for report_type, hours in ((R.EARLY_WARNING, 3), (R.NOTIFICATION, 30)):
        mark_submitted(
            db,
            _report(db, incident, report_type),
            at=DETECTED + timedelta(hours=hours),
            reference_number=f"{report_type}-1",
        )
    deadline = _only(db, DETECTED + timedelta(days=2)).next_deadline
    assert deadline.report_name == "Sprawozdanie końcowe"
    assert deadline.due_at == _t("2027-01-05 23:59:59.999999")  # zgłoszenie 05.12 → do 05.01


def test_niesklasyfikowany_ostrzega_o_mozliwym_terminie(db):
    _profile(db)
    register_incident(db, title="Skan portów", detected_at=DETECTED)
    deadline = _only(db, DETECTED + timedelta(hours=20)).next_deadline
    assert deadline.tentative
    assert deadline.report_name == "Klasyfikacja – ew. wczesne ostrzeżenie"
    assert deadline.due_at == DETECTED + timedelta(hours=24)
    assert deadline.status is DeadlineStatus.ZBLIZAJACY


def test_odrzucony_bez_klasyfikacji_bez_terminu(db):
    _profile(db)
    incident = register_incident(db, title="Fałszywy alarm", detected_at=DETECTED)
    incident.status = S.ODRZUCONY
    db.flush()
    assert _only(db, DETECTED).next_deadline is None


def test_niesklasyfikowany_wazny_publiczny_od_razu_zgloszenie(db):
    _profile(db, EntityType.WAZNY_PUBLICZNY)  # art. 12c – bez wczesnego ostrzeżenia
    register_incident(db, title="Skan portów", detected_at=DETECTED)
    assert _only(db, DETECTED).next_deadline.report_name == "Klasyfikacja – ew. zgłoszenie"


def test_bez_terminu_gdy_brak_typu_podmiotu(db):
    _profile(db)
    _serious(db)
    db.get(Entity, 1).entity_type = None  # np. Kierownik wyczyścił typ w profilu
    db.flush()
    assert _only(db, DETECTED).next_deadline is None


# --- filtry i kolejność --------------------------------------------------------------------------


@pytest.fixture
def three(db):
    _profile(db)
    owner = make_user(db, "opiekun")
    open_ = register_incident(db, title="DDoS portalu klienta", detected_at=_t("2026-12-01 10:00"))
    open_.owner_id = owner.id
    rejected = register_incident(db, title="Fałszywy alarm IDS", detected_at=_t("2026-12-02 10:00"))
    rejected.status = S.ODRZUCONY
    closed = register_incident(db, title="Phishing 100%_test", detected_at=_t("2026-12-03 10:00"))
    closed.status = S.ZAMKNIETY
    db.flush()
    return {"open": open_, "rejected": rejected, "closed": closed, "owner": owner}


def _titles(rows):
    return [row.incident.title for row in rows]


def test_wokanda_najpierw_terminy_potem_najnowsze(db, three):
    # DDoS (otwarty, niesklasyfikowany) ma termin – na górze; reszta od najnowszego wykrycia
    rows = list_incidents(db, now=DETECTED)
    assert _titles(rows) == ["DDoS portalu klienta", "Phishing 100%_test", "Fałszywy alarm IDS"]
    assert rows[0].owner.login == "opiekun"


def test_wokanda_przekroczone_przed_biegnacymi(db):
    _profile(db)
    _serious(db, title="Później", detected=DETECTED + timedelta(hours=10))
    _serious(db, title="Wcześniej", detected=DETECTED)
    rows = list_incidents(db, now=DETECTED + timedelta(hours=30))  # wcześniejszy już po 24 h
    assert _titles(rows) == ["Wcześniej", "Później"]
    assert rows[0].next_deadline.report_id is not None and rows[0].next_deadline.basis


@pytest.mark.parametrize(
    ("tab", "titles"),
    [
        ("w-toku", ["DDoS portalu klienta"]),
        ("zamkniete", ["Phishing 100%_test"]),
        ("odrzucone", ["Fałszywy alarm IDS"]),
        ("zalegle", []),  # zamknięty niesklasyfikowany – nic do przekazania
    ],
)
def test_zakladka_stanu(db, three, tab, titles):
    rows = list_incidents(db, now=DETECTED)
    assert _titles(r for r in rows if in_tab(r, tab)) == titles


def test_szukaj_po_numerze_i_tytule(db, three):
    assert _titles(list_incidents(db, now=DETECTED, search="ddos")) == ["DDoS portalu klienta"]
    number = three["rejected"].number
    assert _titles(list_incidents(db, now=DETECTED, search=number)) == ["Fałszywy alarm IDS"]
    # % i _ to zwykłe znaki, nie symbole wieloznaczne SQL
    assert _titles(list_incidents(db, now=DETECTED, search="100%_")) == ["Phishing 100%_test"]
    assert list_incidents(db, now=DETECTED, search="%") == list_incidents(
        db, now=DETECTED, search="100%"
    )


def test_tylko_moje(db, three):
    rows = list_incidents(db, now=DETECTED, owner_id=three["owner"].id)
    assert _titles(rows) == ["DDoS portalu klienta"]
