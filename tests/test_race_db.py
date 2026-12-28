"""Równoczesne operacje na prawdziwej bazie: liczniki prób, sesje, ostatni Administrator.

Te testy muszą zatwierdzać transakcje, więc działają we własnej, tymczasowej bazie. Dane fikcyjne.
"""

import threading

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Base, Role, User, UserSession
from app.services.auth import authenticate
from app.services.sessions import start_session
from app.services.users import set_active
from app.services.verification import check_pin, set_pin
from tests.web import GOOD, NOW, make_user


@pytest.fixture(scope="module")
def race_engine(db_engine):
    name = f"{get_settings().postgres_db}_wyscigi"
    with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(get_settings().database_url.set(database=name))
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()
    with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE "{name}"'))


def _parallel(engine, *jobs) -> list[Exception]:
    """Uruchamia zadania naraz, każde we własnej transakcji; zwraca błędy."""
    start, errors = threading.Barrier(len(jobs)), []

    def run(job):
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            start.wait()
            try:
                job(db)
            except Exception as error:  # zbierane do sprawdzenia w teście
                errors.append(error)
            db.commit() if not errors or isinstance(errors[-1], ValueError) else db.rollback()

    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors


def _user(engine, login, role=Role.PRACOWNIK, pin=None) -> int:
    with Session(engine) as db:
        user = make_user(db, login, role)
        if pin:
            set_pin(db, user, pin)
        db.commit()
        return user.id


def test_piec_rownoczesnych_zlych_hasel_blokuje_konto(race_engine):
    user_id = _user(race_engine, "haslo")
    _parallel(race_engine, *[lambda db: authenticate(db, "haslo", "Zle-haslo-123456", now=NOW)] * 5)
    with Session(race_engine) as db:
        assert db.get(User, user_id).locked_until is not None


def test_piec_rownoczesnych_zlych_pinow_blokuje_pin(race_engine):
    user_id = _user(race_engine, "pin", Role.KIEROWNIK, pin="482915")
    _parallel(race_engine, *[lambda db: check_pin(db, db.get(User, user_id), "111112")] * 5)
    with Session(race_engine) as db:
        assert db.get(User, user_id).pin_failed_attempts == 5


def test_rownoczesne_logowania_jedna_sesja_bez_awarii(race_engine):
    user_id = _user(race_engine, "sesja")

    def job(db):
        start_session(db, authenticate(db, "sesja", GOOD, now=NOW), now=NOW)

    assert _parallel(race_engine, *[job] * 5) == []
    with Session(race_engine) as db:
        count = select(func.count()).where(UserSession.user_id == user_id)
        assert db.scalar(count) == 1


def test_dwaj_administratorzy_nie_dezaktywuja_sie_nawzajem(race_engine):
    first, second = (_user(race_engine, n, Role.ADMIN) for n in ("admin1", "admin2"))
    errors = _parallel(
        race_engine,
        lambda db: set_active(db, db.get(User, first), False),
        lambda db: set_active(db, db.get(User, second), False),
    )
    assert [type(e) for e in errors] == [ValueError]
    with Session(race_engine) as db:
        active = select(func.count()).where(User.role == Role.ADMIN, User.is_active)
        assert db.scalar(active) == 1
