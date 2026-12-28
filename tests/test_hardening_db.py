"""Odporność aplikacji na złośliwe i nietypowe żądania (NFR-04, NFR-05). Dane fikcyjne."""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DBAPIError

from app.api.deps import LOGIN_CSRF_COOKIE, SESSION_COOKIE
from app.main import MAX_BODY_BYTES, SECURITY_HEADERS
from app.models import AuditLog, Role
from app.services import auth
from app.services.incidents import register_incident
from tests.test_register_db import DETECTED, _profile
from tests.test_web_workflow_db import _classify, _report, _status
from tests.web import NOW, csrf_of, login, make_entity, make_user


@pytest.fixture
def employee(web, db, clock):
    _profile(db)
    make_user(db, verified_at=NOW)
    login(web)
    return web


@pytest.fixture
def incident(db):
    return register_incident(db, title="Awaria SCADA", detected_at=DETECTED)


def _has_security_headers(response) -> bool:
    return all(response.headers.get(name) == value for name, value in SECURITY_HEADERS.items())


# --- żądania, których aplikacja nie powinna przyjąć ---


def test_obcy_host_odrzucony(app):
    """Ochrona przed DNS rebinding: obca domena wskazująca na 127.0.0.1 nie dostanie strony."""
    assert TestClient(app, base_url="http://zla-strona.example").get("/health").status_code == 400


def test_za_duze_zadanie_odrzucone_przed_zalogowaniem(web):
    web.get("/login")
    data = {"login": "a", "password": "x" * MAX_BODY_BYTES, "csrf_token": "x"}
    response = web.post("/login", data=data)
    assert response.status_code == 413
    assert "Za duże żądanie" in response.text and _has_security_headers(response)


def test_za_duze_zadanie_bez_podanej_dlugosci(web):
    def body():
        yield b"login=a&password="
        for _ in range(MAX_BODY_BYTES // 65_536 + 1):
            yield b"x" * 65_536

    headers = {"content-type": "application/x-www-form-urlencoded"}
    assert web.post("/login", content=body(), headers=headers).status_code == 413


def test_najdluzszy_raport_miesci_sie_w_limicie():
    from urllib.parse import urlencode

    from app.services.report_content import FORMS, MAX_TEXT, NOTIFICATION_PUBLIC

    for fields in (*FORMS.values(), NOTIFICATION_PUBLIC):
        texts = {f.key: "ą" * MAX_TEXT for f in fields if f.kind in ("text", "textarea", "changes")}
        assert len(urlencode(texts)) < MAX_BODY_BYTES


@pytest.mark.parametrize(
    "path", ["/incydenty/99999999999999999999", "/dziennik?strona=9" + "9" * 30]
)
def test_liczba_spoza_zakresu_bazy_to_nie_awaria(web, db, path):
    make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="x")
    login(web, "kierownik")
    response = web.get(path)
    assert response.status_code == 400 and 'role="alert"' in response.text


def test_znak_nul_to_nie_awaria(web, db):
    make_entity(db)
    response = login(web, "admin\x00")
    assert response.status_code == 400 and 'role="alert"' in response.text


def test_brak_pola_formularza_strona_zamiast_json(employee):
    token = csrf_of(employee.get("/"))
    response = employee.post("/incydenty/nowy", data={"csrf_token": token})
    assert response.status_code == 422
    assert "Niepełne lub nieprawidłowe dane" in response.text


def test_adres_z_literami_zamiast_numeru_to_404(employee):
    response = employee.get("/incydenty/abc")
    assert response.status_code == 404 and "Nie ma takiej strony" in response.text


def test_nieprzewidziany_blad_ma_strone_i_naglowki(app):
    @app.get("/awaria")
    def _crash():
        raise RuntimeError("tajny szczegół")

    web = TestClient(app, raise_server_exceptions=False, headers={"accept": "text/html"})
    response = web.get("/awaria")
    assert response.status_code == 500 and "Błąd aplikacji" in response.text
    assert "tajny szczegół" not in response.text and _has_security_headers(response)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("affected_users", "²", "podaj liczbę całkowitą"),
        ("affected_users", "99999999999", "zbyt duża liczba"),
    ],
)
def test_klasyfikacja_zle_liczby(employee, incident, field, value, message):
    _status(employee, incident, "ANALIZA")
    response = _classify(employee, incident, **{field: value})
    assert response.status_code == 400 and message in response.text


def test_data_z_roku_pierwszego(employee):
    token = csrf_of(employee.get("/"))
    data = {"csrf_token": token, "title": "X", "detected_at": "0001-01-01T00:00"}
    response = employee.post("/incydenty/nowy", data=data)
    assert response.status_code == 400 and "nieprawidłowa data i godzina" in response.text


# --- ciasteczka i sesje ---


def test_usuwane_ciasteczka_maja_te_same_atrybuty(employee):
    """Bez „Secure” przeglądarka może zignorować usunięcie ciasteczka ustawionego jako Secure."""
    token = csrf_of(employee.get("/"))
    removed = employee.post("/logout", data={"csrf_token": token}).headers["set-cookie"]
    assert removed.startswith(f"{SESSION_COOKIE}=")
    assert all(a in removed for a in ("Max-Age=0", "HttpOnly", "Secure", "SameSite=lax"))


def test_reset_hasla_konczy_sesje_uzytkownika(web, web_app, db):
    from tests.web import browser

    make_entity(db)
    user = make_user(db)
    make_user(db, "admin", Role.ADMIN)
    employee, admin = browser(web_app), web
    login(employee)
    login(admin, "admin")
    token = csrf_of(admin.get("/admin/uzytkownicy"))
    admin.post(f"/admin/uzytkownicy/{user.id}/reset-hasla", data={"csrf_token": token})
    assert employee.get("/").headers["location"].startswith("/login")


def test_reset_wlasnego_hasla_administratora_nie_wylogowuje(web, db):
    make_entity(db)
    admin = make_user(db, "admin", Role.ADMIN)
    login(web, "admin")
    token = csrf_of(web.get("/admin/uzytkownicy"))
    response = web.post(f"/admin/uzytkownicy/{admin.id}/reset-hasla", data={"csrf_token": token})
    assert response.status_code == 200 and "<code>" in response.text
    assert web.get("/").headers["location"] == "/zmiana-hasla"


# --- równoczesne żądania ---


def test_hasla_sprawdzane_najwyzej_po_kilka_naraz(monkeypatch):
    """Jedno sprawdzenie argon2 zajmuje 64 MB – zalew prób logowania nie może zjeść pamięci."""
    running, peak, guard = 0, 0, threading.Lock()

    class SlowHasher:
        def verify(self, _hash, _password):
            nonlocal running, peak
            with guard:
                running += 1
                peak = max(peak, running)
            time.sleep(0.02)
            with guard:
                running -= 1
            return True

    monkeypatch.setattr(auth, "_hasher", SlowHasher())
    threads = [threading.Thread(target=auth._verify, args=("x", "y")) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert 1 < peak <= auth.MAX_PARALLEL_HASHES


@pytest.fixture
def first_locks(db_engine):
    """Kolejność odczytów wierszy z blokadą (nazwy tabel) w żądaniu."""
    seen: list[str] = []

    def record(_conn, _cursor, statement, *_):
        if "FOR UPDATE" in statement:
            seen.append(statement.split("FROM ")[1].split()[0])

    event.listen(db_engine, "before_cursor_execute", record)
    yield seen
    event.remove(db_engine, "before_cursor_execute", record)


@pytest.mark.parametrize(
    "path", ["raporty/{r}", "raporty/{r}/przekazany", "wniosek-csirt", "sprawozdanie-z-postepu"]
)
def test_zapis_raportu_blokuje_najpierw_incydent(employee, db, incident, first_locks, path):
    """Ta sama kolejność co przy zmianie statusu: incydent, potem raport – bez zakleszczeń,
    a raport nie zostanie przekazany równolegle z odrzuceniem incydentu."""
    from app.services.deadlines import ReportType

    _status(employee, incident, "ANALIZA")
    _classify(employee, incident)
    report = _report(db, incident, ReportType.EARLY_WARNING)
    token = csrf_of(employee.get("/"))
    first_locks.clear()
    data = {"csrf_token": token, "submitted_at": "2026-12-04T10:00"}
    data |= {"requested_at": "2026-12-04T10:00", "due_at": "2026-12-05T10:00"}
    employee.post(f"/incydenty/{incident.id}/" + path.format(r=report.id), data=data)
    locks = [table for table in first_locks if table != "user_session"]
    assert locks[0] == "incident"


# --- dziennik zmian niezmienny także w samej bazie ---


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_log SET comment = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"]
)
def test_dziennika_nie_da_sie_zmienic_w_bazie(db, incident, sql):
    before = db.scalar(select(func.count()).select_from(AuditLog))
    assert before
    with pytest.raises(DBAPIError, match="tylko do dopisywania"), db.begin_nested():
        db.execute(text(sql))
    assert db.scalar(select(func.count()).select_from(AuditLog)) == before


def test_naglowki_bezpieczenstwa_na_stronie_logowania(web):
    response = web.get("/login")
    assert _has_security_headers(response)
    assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "camera=()" in response.headers["Permissions-Policy"]
    assert LOGIN_CSRF_COOKIE in response.cookies
