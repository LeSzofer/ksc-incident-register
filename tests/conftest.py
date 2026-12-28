"""Wspólne fixture'y testów.

Testy jednostkowe nie wymagają bazy. Testy z fixture `db` używają prawdziwego PostgreSQL
w osobnej bazie testowej (domyślnie `ksc_test`) – lokalnie są pomijane, gdy baza nie działa,
a w CI (zmienna CI) brak bazy jest błędem.
"""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Ustawiane przed importem aplikacji, bo Settings czyta je raz na proces.
# Hasło fikcyjne tylko wtedy, gdy nie ma .env (np. w CI hasło przychodzi ze zmiennej środowiska).
if not Path(".env").exists():
    os.environ.setdefault("POSTGRES_PASSWORD", "test-only-password")
# testy nigdy nie pracują na bazie roboczej
os.environ["ALLOWED_HOSTS"] = "localhost,127.0.0.1,testserver"  # testserver – klient testowy
os.environ["POSTGRES_DB"] = os.environ.get("TEST_POSTGRES_DB", "ksc_test")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.deps import get_now  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.web import NOW, browser  # noqa: E402


@pytest.fixture
def app():
    application = create_app()
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app):
    return TestClient(app)


@pytest.fixture(scope="session")
def db_engine():
    """Silnik bazy testowej z aktualnym schematem (migracje Alembic)."""
    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
    try:
        engine.connect().close()
    except OperationalError as exc:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Brak bazy testowej PostgreSQL ({get_settings().postgres_db}): {exc.orig}")
    command.upgrade(Config("alembic.ini"), "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(db_engine):
    """Sesja w transakcji wycofywanej po teście – baza testowa zostaje czysta."""
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


class _Clock:
    now = NOW


@pytest.fixture
def clock():
    """Czas aplikacji w testach stron – przesuwany ręcznie (clock.now = ...)."""
    return _Clock()


@pytest.fixture
def web_app(app, db, clock):
    """Aplikacja na bazie testowej i zegarze testowym."""
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_now] = lambda: clock.now
    return app


@pytest.fixture
def web(web_app):
    return browser(web_app)
