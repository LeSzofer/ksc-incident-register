"""Moduł 7: notatki (FR-18), informowanie użytkowników usług (art. 11 ust. 2b UKSC, FR-12)
i dziennik zmian dla całej aplikacji (FR-10). Dane fikcyjne."""

from datetime import timedelta

import pytest

from app.models import IncidentNote, Role
from app.services.notes import add_note, record_users_notice
from tests.test_register_db import DETECTED, _profile, _serious
from tests.test_web_workflow_db import NOW, _post, web_user  # noqa: F401 – fixture
from tests.web import login, make_user


def test_notatka_wymaga_rodzaju_i_tresci(db):
    _profile(db)
    user = make_user(db)
    incident = _serious(db)
    with pytest.raises(ValueError, match="rodzaj"):
        add_note(db, incident, kind="", text="x", by=user, at=NOW)
    with pytest.raises(ValueError, match="treść"):
        add_note(db, incident, kind="csirt", text="  ", by=user, at=NOW)
    note = add_note(db, incident, kind="csirt", text=" Wysłano IOC ", by=user, at=NOW)
    assert note.text == "Wysłano IOC" and note.author_id == user.id


def test_informowanie_uzytkownikow_regul(db):
    _profile(db)
    incident = _serious(db)
    with pytest.raises(ValueError, match="kiedy"):
        record_users_notice(db, incident, adverse=True, note="SMS", informed_at=None, now=NOW)
    with pytest.raises(ValueError, match="przyszłości"):
        record_users_notice(
            db, incident, adverse=True, note="SMS", informed_at=NOW + timedelta(hours=1), now=NOW
        )
    with pytest.raises(ValueError, match="Uzasadnij"):
        record_users_notice(db, incident, adverse=False, note="", informed_at=None, now=NOW)
    record_users_notice(
        db, incident, adverse=True, note="SMS do odbiorców", informed_at=NOW, now=NOW
    )
    assert incident.users_adverse_impact is True and incident.users_informed_at == NOW


def test_informowanie_tylko_przy_powaznym(db):
    _profile(db)
    incident = _serious(db)
    incident.is_serious = False
    with pytest.raises(ValueError, match="poważnego"):
        record_users_notice(db, incident, adverse=False, note="brak", informed_at=None, now=NOW)


def test_strona_incydentu_notatki_i_uzytkownicy(web_user, db):  # noqa: F811
    incident = _serious(db)
    page = web_user.get(f"/incydenty/{incident.id}").text
    assert "Informowanie użytkowników usług" in page and "Do uzupełnienia" in page
    response = _post(
        web_user,
        incident,
        "uzytkownicy",
        adverse="tak",
        informed_at="2026-12-04T09:30",
        note="Komunikat na stronie i SMS",
    )
    assert response.headers["location"].endswith("info=uzytkownicy")
    assert incident.users_adverse_impact is True
    response = _post(web_user, incident, "notatki", kind="wewnetrzna", text="Przekazano dyżur")
    assert response.headers["location"].endswith("zakladka=notatki&info=notatka")
    tab = web_user.get(f"/incydenty/{incident.id}?zakladka=notatki").text
    assert "Wewnętrzna / przekazanie sprawy" in tab and "Przekazano dyżur" in tab
    history = web_user.get(f"/incydenty/{incident.id}?zakladka=historia").text
    assert "utworzono notatkę" in history and "rodzaj: Wewnętrzna / przekazanie sprawy" in history
    assert db.query(IncidentNote).count() == 1


def test_dziennik_wg_roli(web, db, clock):
    _profile(db)
    make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")
    make_user(db, "admin", Role.ADMIN)
    make_user(db)
    _serious(db)
    clock.now = DETECTED + timedelta(hours=1)
    login(web, "kierownik")
    page = web.get("/dziennik").text
    assert "utworzono incydent" in page and "logowanie" not in page.split("<tbody>")[1]
    assert 'href="/dziennik" aria-current="page"' in page
    web.cookies.clear()  # druga osoba w tej samej przeglądarce
    login(web, "admin")
    page = web.get("/dziennik").text
    assert "logowanie" in page and "utworzono incydent" not in page
    web.cookies.clear()
    login(web)  # Pracownik
    assert web.get("/dziennik").status_code == 403
