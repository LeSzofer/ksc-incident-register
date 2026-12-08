"""Testy healthchecku: liveness bez bazy, readiness z podmienioną sesją."""

from sqlalchemy.exc import OperationalError

from app.db import get_db


class _OkSession:
    def execute(self, _statement):
        return None

    def get(self, _model, _id):  # strona logowania pyta o profil podmiotu
        return None


class _BrokenSession:
    def execute(self, _statement):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_liveness_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_ok_when_database_responds(app, client):
    app.dependency_overrides[get_db] = lambda: _OkSession()
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_readiness_503_when_database_down(app, client):
    app.dependency_overrides[get_db] = lambda: _BrokenSession()
    response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body == {"status": "unavailable", "database": "error"}
    # szczegóły błędu nie wyciekają do odpowiedzi
    assert "connection refused" not in response.text


def test_login_page_renders(app, client):
    app.dependency_overrides[get_db] = lambda: _OkSession()
    response = client.get("/login")
    assert response.status_code == 200
    assert "Logowanie" in response.text
