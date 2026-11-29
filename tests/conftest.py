"""Wspólne fixture'y testów. Testy jednostkowe nie wymagają działającej bazy."""

import os

import pytest
from fastapi.testclient import TestClient

# Fikcyjne hasło tylko dla testów – ustawiane przed importem aplikacji,
# żeby Settings dało się zbudować bez pliku .env.
os.environ.setdefault("POSTGRES_PASSWORD", "test-only-password")

from app.main import create_app  # noqa: E402


@pytest.fixture
def app():
    application = create_app()
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app):
    return TestClient(app)
