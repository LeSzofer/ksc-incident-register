"""Testy rejestracji incydentu i zmiany statusu na PostgreSQL (moduł 3b)."""

from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Incident, StatusTransition
from app.services.deadlines import local_to_utc
from app.services.incident_workflow import IncidentStatus, TransitionError, TransitionRequest
from app.services.incidents import change_status, classify, register_incident

S = IncidentStatus


def _t(text: str) -> datetime:
    return local_to_utc(datetime.fromisoformat(text))


def _register(db, detected="2026-12-04 08:15", **kwargs):
    return register_incident(
        db, title="Ransomware na serwerze SCADA", detected_at=_t(detected), **kwargs
    )


# --- numer INC-RRRR-NNNN --------------------------------------------------------------------------


def test_kolejne_numery_w_roku(db):
    assert _register(db).number == "INC-2026-0001"
    assert _register(db).number == "INC-2026-0002"


def test_nowy_rok_zaczyna_numeracje_od_1(db):
    _register(db, detected="2026-12-31 10:00")
    assert _register(db, detected="2027-01-02 10:00").number == "INC-2027-0001"


def test_rok_w_numerze_wg_czasu_polskiego(db):
    # 1.01.2027 00:30 w Polsce to jeszcze 31.12.2026 w UTC – numer ma rok polski
    assert _register(db, detected="2027-01-01 00:30").number == "INC-2027-0001"


def test_numer_jest_unikalny(db):
    first = _register(db)
    db.add(Incident(number=first.number, title="Duplikat", detected_at=_t("2026-12-04 09:00")))
    with pytest.raises(IntegrityError):
        db.flush()


# --- walidacja przy rejestracji -------------------------------------------------------------------


def test_nowy_incydent_ma_status_zarejestrowany(db):
    incident = _register(db, occurred_at=_t("2026-12-04 07:50"), description="Zaszyfrowane pliki")
    db.expire_all()
    saved = db.get(Incident, incident.id)
    assert saved.status is S.ZAREJESTROWANY
    assert saved.is_serious is None  # jeszcze nie sklasyfikowany
    assert saved.occurred_at < saved.detected_at


def test_wystapienie_po_wykryciu_jest_odrzucane(db):
    with pytest.raises(ValueError, match="nie może być późniejszy"):
        _register(db, occurred_at=_t("2026-12-04 09:00"))


@pytest.mark.parametrize("title", ["", "   "])
def test_tytul_jest_wymagany(db, title):
    with pytest.raises(ValueError, match="Tytuł"):
        register_incident(db, title=title, detected_at=_t("2026-12-04 08:15"))


def test_data_bez_strefy_jest_odrzucana(db):
    with pytest.raises(ValueError, match="strefy czasowej"):
        register_incident(db, title="X", detected_at=datetime(2026, 12, 4, 8, 15))


# --- zmiana statusu -------------------------------------------------------------------------------


def test_sciezka_glowna_zapisuje_historie_i_zamkniecie(db):
    incident = _register(db)
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=_t("2026-12-04 09:00"))
    classify(
        db, incident, is_serious=False, justification="Ocena testowa", at=_t("2026-12-04 11:00")
    )
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=_t("2026-12-04 11:30"))
    change_status(
        db,
        incident,
        S.ZAMKNIETY,
        TransitionRequest(lessons_learned="Segmentacja sieci OT"),
        at=_t("2026-12-06 16:00"),
    )

    db.expire_all()
    saved = db.get(Incident, incident.id)
    assert saved.status is S.ZAMKNIETY
    assert saved.closed_at == _t("2026-12-06 16:00")
    assert saved.lessons_learned == "Segmentacja sieci OT"
    assert [(t.from_status, t.to_status) for t in saved.transitions] == [
        (S.ZAREJESTROWANY, S.ANALIZA),
        (S.ANALIZA, S.SKLASYFIKOWANY),
        (S.SKLASYFIKOWANY, S.OBSLUGA),
        (S.OBSLUGA, S.ZAMKNIETY),
    ]


def test_cofniecie_zapisuje_komentarz(db):
    incident = _register(db)
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=_t("2026-12-04 09:00"))
    classify(
        db, incident, is_serious=False, justification="Ocena testowa", at=_t("2026-12-04 10:00")
    )
    change_status(
        db,
        incident,
        S.ANALIZA,
        TransitionRequest(comment="Nowe logi z SIEM"),
        at=_t("2026-12-04 12:00"),
    )
    assert incident.transitions[-1].comment == "Nowe logi z SIEM"


def test_odrzucenie_zapisuje_uzasadnienie(db):
    incident = _register(db)
    change_status(
        db,
        incident,
        S.ODRZUCONY,
        TransitionRequest(rejection_reason="Test UPS"),
        at=_t("2026-12-04 09:00"),
    )
    assert incident.status is S.ODRZUCONY
    assert incident.rejection_reason == "Test UPS"
    assert incident.transitions[-1].comment == "Test UPS"


def test_niedozwolone_przejscie_niczego_nie_zapisuje(db):
    incident = _register(db)
    with pytest.raises(TransitionError):
        change_status(db, incident, S.ZAMKNIETY, TransitionRequest(), at=_t("2026-12-04 09:00"))
    assert incident.status is S.ZAREJESTROWANY
    assert db.scalars(select(StatusTransition)).all() == []


def test_klasyfikacja_tylko_przez_ocene(db):
    # flaga w żądaniu nie wystarcza – liczy się zapisana ocena (classify)
    incident = _register(db)
    change_status(db, incident, S.ANALIZA, TransitionRequest(), at=_t("2026-12-04 09:00"))
    with pytest.raises(TransitionError, match="oceny klasyfikacji"):
        change_status(
            db,
            incident,
            S.SKLASYFIKOWANY,
            TransitionRequest(has_classification=True),
            at=_t("2026-12-04 10:00"),
        )
