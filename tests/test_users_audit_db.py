"""Użytkownicy i dziennik zmian na PostgreSQL (moduł 3d). Dane fikcyjne."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import AuditLog, Report, Role, User
from app.services.deadlines import ReportType, local_to_utc
from app.services.incident_workflow import IncidentStatus, TransitionRequest
from app.services.incidents import change_status, register_incident


def _user(login="jkowalski", role=Role.PRACOWNIK, **fields) -> User:
    data = {
        "login": login,
        "password_hash": "$argon2id$fikcyjny",
        "role": role,
        "first_name": "Jan",
        "last_name": "Kowalski",
        "phone": "+48 22 000 00 01",
        "email": "jan.kowalski@energosiec.example",
    }
    return User(**(data | fields))


def _logs(db, table):
    return db.scalars(
        select(AuditLog).where(AuditLog.table_name == table).order_by(AuditLog.id)
    ).all()


# --- użytkownicy ----------------------------------------------------------------------------------


def test_zmiana_danych_kontaktowych_kasuje_weryfikacje(db):
    manager, worker = _user("kierownik", Role.KIEROWNIK), _user()
    db.add_all([manager, worker])
    db.flush()
    worker.verified_at, worker.verified_by_id = datetime.now(UTC), manager.id
    assert worker.is_verified

    worker.phone = "  +48 22 000 00 01  "  # ten sam numer – weryfikacja zostaje
    assert worker.is_verified
    worker.phone = "+48 22 000 00 99"
    assert not worker.is_verified
    assert worker.verified_by_id is None


def test_login_unikalny(db):
    db.add_all([_user(), _user()])
    with pytest.raises(IntegrityError):
        db.flush()


def test_baza_odrzuca_nieznana_role(db):
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO app_user (login, password_hash, role, is_active, first_name, "
                "last_name, phone, email, pin_failed_attempts, failed_logins) "
                "VALUES ('x', 'h', 'GOSC', true, 'a', 'b', 'c', 'd', 0, 0)"
            )
        )


# --- dziennik zmian ------------------------------------------------------------------------------


def test_dodanie_i_zmiana_incydentu_trafiaja_do_dziennika(db):
    worker = _user()
    db.add(worker)
    db.flush()
    db.info["user_id"] = worker.id

    incident = register_incident(
        db, title="Ransomware SCADA", detected_at=local_to_utc(datetime(2026, 12, 4, 8, 15))
    )
    change_status(
        db,
        incident,
        IncidentStatus.ANALIZA,
        TransitionRequest(),
        at=local_to_utc(datetime(2026, 12, 4, 9, 0)),
    )

    insert, update = _logs(db, "incident")
    assert (insert.action, insert.record_id, insert.user_id) == ("INSERT", incident.id, worker.id)
    assert insert.changes["title"] == [None, "Ransomware SCADA"]
    assert update.action == "UPDATE"
    assert update.changes == {"status": ["ZAREJESTROWANY", "ANALIZA"]}  # tylko to, co się zmieniło
    assert _logs(db, "status_transition")[0].action == "INSERT"


def test_skroty_hasel_sa_maskowane(db):
    db.add(_user())
    db.flush()
    (log,) = _logs(db, "app_user")
    assert log.changes["password_hash"] == [None, "***"]
    assert log.changes["email"][1] == "jan.kowalski@energosiec.example"


def test_bez_zmian_nie_ma_wpisu(db):
    user = _user()
    db.add(user)
    db.flush()
    user.first_name = "Jan"
    db.flush()
    assert [log.action for log in _logs(db, "app_user")] == ["INSERT"]


def test_konta_nie_mozna_usunac(db):
    # wpisy dziennika muszą wskazywać autora – konto się dezaktywuje
    user = _user()
    db.add(user)
    db.flush()
    db.delete(user)
    with pytest.raises(PermissionError, match="dezaktywuj"):
        db.flush()


def test_usuniecie_rekordu_trafia_do_dziennika(db):
    incident = register_incident(
        db, title="X", detected_at=local_to_utc(datetime(2026, 12, 4, 8, 0))
    )
    report = Report(incident_id=incident.id, report_type=ReportType.SUPPLEMENT)
    db.add(report)
    db.flush()
    db.delete(report)
    db.flush()
    assert [log.action for log in _logs(db, "report")] == ["INSERT", "DELETE"]


def test_za_dlugi_tekst_daje_czytelny_blad(db):
    with pytest.raises(ValueError, match="„title”: maksymalnie 300 znaków"):
        register_incident(
            db, title="T" * 301, detected_at=local_to_utc(datetime(2026, 12, 4, 8, 0))
        )


def test_wpisu_w_dzienniku_nie_mozna_zmienic(db):
    db.add(_user())
    db.flush()
    (log,) = _logs(db, "app_user")
    log.action = "UPDATE"
    with pytest.raises(PermissionError, match="tylko do dopisywania"):
        db.flush()


def test_wpisu_w_dzienniku_nie_mozna_usunac(db):
    db.add(_user())
    db.flush()
    (log,) = _logs(db, "app_user")
    db.delete(log)
    with pytest.raises(PermissionError, match="tylko do dopisywania"):
        db.flush()
