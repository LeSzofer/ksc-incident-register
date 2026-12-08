"""Klasyfikacja, raporty i ich skutki w bazie (moduł 3c) – na PostgreSQL."""

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import ClassificationAssessment, Entity, Report
from app.services.deadlines import EntityType, ReportType, local_to_utc
from app.services.incident_workflow import IncidentStatus, TransitionError, TransitionRequest
from app.services.incidents import change_status, classify, mark_submitted, register_incident
from app.services.report_rules import ReportRuleError

S = IncidentStatus
R = ReportType


def _t(text: str) -> datetime:
    return local_to_utc(datetime.fromisoformat(text))


def _profile(db, entity_type=EntityType.KLUCZOWY):
    db.add(
        Entity(
            name="EnergoSieć Testowa sp. z o.o.",
            address="ul. Przykładowa 1",
            nip="1234563218",
            entity_type=entity_type,
        )
    )
    db.flush()


def _in_analysis(db):
    incident = register_incident(db, title="Ransomware SCADA", detected_at=_t("2026-12-04 08:15"))
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=_t("2026-12-04 09:00"))
    return incident


def _serious(db):
    incident = _in_analysis(db)
    classify(
        db,
        incident,
        is_serious=True,
        justification="20 000 odbiorców bez prądu",
        affected_users=20000,
        at=_t("2026-12-04 10:00"),
    )
    return incident


def _reports(db, incident) -> dict[ReportType, Report]:
    rows = db.scalars(select(Report).where(Report.incident_id == incident.id)).all()
    return {r.report_type: r for r in rows}


# --- klasyfikacja ---------------------------------------------------------------------------------


def test_klasyfikacja_jako_powazny_tworzy_raporty(db):
    _profile(db)
    incident = _serious(db)
    assert incident.status is S.SKLASYFIKOWANY
    assert incident.is_serious is True
    assert set(_reports(db, incident)) == {R.EARLY_WARNING, R.NOTIFICATION}
    (assessment,) = db.scalars(select(ClassificationAssessment)).all()
    assert assessment.affected_users == 20000


def test_klasyfikacja_jako_zwykly_bez_raportow(db):
    _profile(db)
    incident = _in_analysis(db)
    classify(
        db,
        incident,
        is_serious=False,
        justification="5 stacji roboczych",
        at=_t("2026-12-04 10:00"),
    )
    assert incident.is_serious is False
    assert _reports(db, incident) == {}


def test_podmiot_wazny_publiczny_tylko_zgloszenie(db):
    _profile(db, EntityType.WAZNY_PUBLICZNY)
    assert set(_reports(db, _serious(db))) == {R.NOTIFICATION}


def test_klasyfikacja_wymaga_profilu_podmiotu(db):
    incident = _in_analysis(db)
    with pytest.raises(ValueError, match="typ podmiotu"):
        classify(db, incident, is_serious=True, justification="x", at=_t("2026-12-04 10:00"))
    assert incident.is_serious is None  # nieudana klasyfikacja nie zostawia śladu
    assert incident.status is S.ANALIZA


def test_klasyfikacja_wymaga_uzasadnienia(db):
    _profile(db)
    with pytest.raises(ValueError, match="Uzasadnienie"):
        classify(
            db, _in_analysis(db), is_serious=True, justification=" ", at=_t("2026-12-04 10:00")
        )


# --- przekazanie raportu --------------------------------------------------------------------------


def test_przekazanie_wczesnego_ostrzezenia(db):
    _profile(db)
    incident = _serious(db)
    report = _reports(db, incident)[R.EARLY_WARNING]
    mark_submitted(db, report, at=_t("2026-12-04 12:30"), reference_number=" S46/2026/123 ")
    assert report.submitted_at == _t("2026-12-04 12:30")
    assert report.reference_number == "S46/2026/123"


def test_raportu_nie_mozna_przekazac_dwa_razy(db):
    _profile(db)
    report = _reports(db, _serious(db))[R.EARLY_WARNING]
    mark_submitted(db, report, at=_t("2026-12-04 12:30"), reference_number="A1")
    with pytest.raises(ReportRuleError):
        mark_submitted(db, report, at=_t("2026-12-04 13:00"), reference_number="A2")


def test_przekazanie_wymaga_numeru_referencyjnego(db):
    _profile(db)
    report = _reports(db, _serious(db))[R.EARLY_WARNING]
    with pytest.raises(ValueError, match="numer referencyjny"):
        mark_submitted(db, report, at=_t("2026-12-04 12:30"), reference_number="")


# --- skutki zmian statusu -------------------------------------------------------------------------


def test_obnizenie_klasy_po_wyslaniu_ostrzezenia(db):
    _profile(db)
    incident = _serious(db)
    reports = _reports(db, incident)
    mark_submitted(db, reports[R.EARLY_WARNING], at=_t("2026-12-04 12:30"), reference_number="A1")

    change_status(
        db,
        incident,
        S.ANALIZA,
        TransitionRequest(comment="Zasięg 20, nie 20 000"),
        at=_t("2026-12-04 15:00"),
    )
    classify(
        db, incident, is_serious=False, justification="20 odbiorców", at=_t("2026-12-04 15:30")
    )

    after = _reports(db, incident)
    assert after[R.NOTIFICATION].not_applicable is True
    assert after[R.EARLY_WARNING].not_applicable is False  # przekazany zostaje
    assert after[R.SUPPLEMENT].submitted_at is None  # wymagane uzupełnienie dla CSIRT


def test_ponowne_uznanie_za_powazny_przywraca_raporty(db):
    _profile(db)
    incident = _in_analysis(db)
    classify(db, incident, is_serious=True, justification="a", at=_t("2026-12-04 10:00"))
    change_status(
        db, incident, S.ANALIZA, TransitionRequest(comment="b"), at=_t("2026-12-04 11:00")
    )
    classify(db, incident, is_serious=False, justification="c", at=_t("2026-12-04 11:30"))
    assert all(r.not_applicable for r in _reports(db, incident).values())
    change_status(
        db, incident, S.ANALIZA, TransitionRequest(comment="d"), at=_t("2026-12-04 12:00")
    )
    classify(db, incident, is_serious=True, justification="e", at=_t("2026-12-04 12:30"))
    assert not any(r.not_applicable for r in _reports(db, incident).values())
    assert len(_reports(db, incident)) == 2  # bez duplikatów


def test_odrzucenie_po_wyslaniu_wymaga_uzupelnienia(db):
    _profile(db)
    incident = _serious(db)
    mark_submitted(
        db,
        _reports(db, incident)[R.EARLY_WARNING],
        at=_t("2026-12-04 12:30"),
        reference_number="A1",
    )
    change_status(
        db,
        incident,
        S.ODRZUCONY,
        TransitionRequest(
            rejection_reason="Test UPS",
            has_submitted_reports=True,
            csirt_notice="Uzupełnienie: test",
        ),
        at=_t("2026-12-04 14:00"),
    )
    after = _reports(db, incident)
    assert after[R.NOTIFICATION].not_applicable is True
    supplement = after[R.SUPPLEMENT]
    mark_submitted(db, supplement, at=_t("2026-12-04 14:30"), reference_number="A2")
    assert supplement.parent_report_id == after[R.EARLY_WARNING].id


def test_zamkniecie_nie_znosi_zgloszenia(db):
    _profile(db)
    incident = _serious(db)
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=_t("2026-12-04 11:00"))
    change_status(
        db,
        incident,
        S.ZAMKNIETY,
        TransitionRequest(lessons_learned="Kopie offline"),
        at=_t("2026-12-05 09:00"),
    )
    notification = _reports(db, incident)[R.NOTIFICATION]
    assert notification.not_applicable is False
    mark_submitted(db, notification, at=_t("2026-12-05 10:00"), reference_number="Z1")


# --- ograniczenia bazy ----------------------------------------------------------------------------


def test_drugie_wczesne_ostrzezenie_odrzucone_przez_baze(db):
    _profile(db)
    incident = _serious(db)
    db.add(Report(incident_id=incident.id, report_type=R.EARLY_WARNING))
    with pytest.raises(IntegrityError):
        db.flush()


def test_wiele_uzupelnien_dozwolone(db):
    _profile(db)
    incident = _serious(db)
    db.add_all([Report(incident_id=incident.id, report_type=R.SUPPLEMENT) for _ in range(2)])
    db.flush()


def test_odrzucenie_po_wyslaniu_wymaga_informacji_dla_csirt_nawet_bez_flagi(db):
    # fakt „raport poszedł do CSIRT” aplikacja bierze z bazy, nie z żądania
    _profile(db)
    incident = _serious(db)
    mark_submitted(
        db,
        _reports(db, incident)[R.EARLY_WARNING],
        at=_t("2026-12-04 12:30"),
        reference_number="A1",
    )
    with pytest.raises(TransitionError, match="informację przekazaną CSIRT"):
        change_status(
            db,
            incident,
            S.ODRZUCONY,
            TransitionRequest(rejection_reason="Test UPS"),
            at=_t("2026-12-04 14:00"),
        )


def test_kolejne_sprawozdanie_okresowe_po_przekazaniu_pierwszego(db):
    _profile(db)
    incident = _serious(db)
    mark_submitted(
        db, _reports(db, incident)[R.NOTIFICATION], at=_t("2026-12-05 10:00"), reference_number="Z1"
    )
    first, second = (Report(incident_id=incident.id, report_type=R.INTERIM) for _ in range(2))
    db.add_all([first, second])
    db.flush()
    mark_submitted(db, first, at=_t("2026-12-10 10:00"), reference_number="O1")
    mark_submitted(db, second, at=_t("2026-12-20 10:00"), reference_number="O2")
    assert second.submitted_at == _t("2026-12-20 10:00")


def test_po_zgloszeniu_powstaje_sprawozdanie_koncowe(db):
    _profile(db)
    incident = _serious(db)
    notification = _reports(db, incident)[R.NOTIFICATION]
    mark_submitted(db, notification, at=_t("2026-12-05 10:00"), reference_number="Z1")
    final = _reports(db, incident)[R.FINAL]
    assert final.submitted_at is None
    with pytest.raises(ValueError, match="po zakończeniu obsługi"):  # obsługa trwa (art. 12b)
        mark_submitted(db, final, at=_t("2026-12-20 10:00"), reference_number="K1")
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=_t("2026-12-06 10:00"))
    lessons = TransitionRequest(lessons_learned="kopie offline")
    change_status(db, incident, S.ZAMKNIETY, lessons, at=_t("2026-12-15 10:00"))
    mark_submitted(db, final, at=_t("2026-12-20 10:00"), reference_number="K1")


def test_podmiot_wazny_publiczny_bez_sprawozdania_koncowego(db):
    _profile(db, EntityType.WAZNY_PUBLICZNY)
    incident = _serious(db)
    notification = _reports(db, incident)[R.NOTIFICATION]
    mark_submitted(db, notification, at=_t("2026-12-05 10:00"), reference_number="Z1")
    assert R.FINAL not in _reports(db, incident)


@pytest.mark.parametrize("moment", ["2020-01-01 10:00", "2026-12-04 08:14"])
def test_daty_sprzed_wykrycia_sa_odrzucane(db, moment):
    # wykrycie 04.12.2026 08:15 – np. literówka w roku
    _profile(db)
    incident = _serious(db)
    with pytest.raises(ValueError, match="wcześniejszy niż wykrycie"):
        mark_submitted(
            db, _reports(db, incident)[R.EARLY_WARNING], at=_t(moment), reference_number="A1"
        )
    with pytest.raises(ValueError, match="wcześniejszy niż wykrycie"):
        change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=_t(moment))
