"""Pomocnicze funkcje testów stron (przeglądarka testowa, logowanie, konta). Dane fikcyjne."""

import html
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api.deps import LOGIN_CSRF_COOKIE
from app.models import Entity, Role, User
from app.services.auth import hash_password

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
GOOD = "Bardzo-dlugie-haslo-1"


def make_user(db, login="pracownik", role=Role.PRACOWNIK, **extra) -> User:
    user = User(
        login=login,
        password_hash=hash_password(GOOD),
        role=role,
        first_name="Jan",
        last_name="Kowalski",
        phone="+48 22 000 00 01",
        email=f"{login}@energosiec.example",
        **extra,
    )
    db.add(user)
    db.flush()
    return user


def make_entity(db) -> Entity:
    """Profil podmiotu – bez niego Administrator najpierw trafia na „Dane podmiotu”."""
    entity = Entity(
        name="EnergoSieć Testowa sp. z o.o.", address="ul. Przykładowa 1", nip="1234563218"
    )
    db.add(entity)
    db.flush()
    return entity


def browser(app) -> TestClient:
    """Klient jak przeglądarka: HTTPS (ciasteczka Secure), HTML, bez śledzenia przekierowań."""
    return TestClient(
        app, base_url="https://testserver", follow_redirects=False, headers={"accept": "text/html"}
    )


def login(web, user_login="pracownik", password=GOOD):
    web.get("/login")
    data = {"login": user_login, "password": password, "csrf_token": web.cookies[LOGIN_CSRF_COOKIE]}
    return web.post("/login", data=data)


def csrf_of(response) -> str:
    return response.text.split('data-csrf="')[1].split('"')[0]


def shown_password(response) -> str:
    """Hasło jednorazowe ze strony – odkodowane jak w przeglądarce (np. &amp; → &)."""
    return html.unescape(response.text.split("<code>")[1].split("</code>")[0])
