"""Układ stron (moduł 5a): logowanie z nazwą podmiotu, menu wg roli, panel Administratora."""

import pytest
from sqlalchemy import select

from app.models import Role, User
from tests.web import login, make_entity, make_user


def test_logowanie_bez_profilu_bez_nazwy(web):
    page = web.get("/login").text
    assert "System rejestrowania incydentów" in page
    assert "NIP" not in page


def test_logowanie_z_nazwa_i_danymi_podmiotu(web, db):
    make_entity(db)
    page = web.get("/login").text
    assert "EnergoSieć Testowa sp. z o.o." in page
    assert "ul. Przykładowa 1" in page and "NIP 1234563218" in page


@pytest.mark.parametrize("path", ["/static/app.css", "/static/app.js", "/static/bg.svg"])
def test_pliki_wygladu_dostepne(web, path):
    assert web.get(path).status_code == 200


def test_administrator_czystej_instalacji_najpierw_wpisuje_podmiot(web, db):
    make_user(db, "admin", Role.ADMIN)
    login(web, "admin")
    assert web.get("/").headers["location"] == "/admin/podmiot"
    assert web.get("/admin/uzytkownicy").headers["location"] == "/admin/podmiot"
    assert "Najpierw wpisz dane podmiotu" in web.get("/admin/podmiot").text


def test_administrator_trafia_do_panelu(web, db):
    make_entity(db)
    make_user(db, "admin", Role.ADMIN)
    login(web, "admin")
    assert web.get("/").headers["location"] == "/admin/uzytkownicy"
    page = web.get("/admin/uzytkownicy").text
    assert "Konta użytkowników" in page and "Lista incydentów" not in page
    assert 'href="/admin/uzytkownicy" aria-current="page"' in page
    assert "EnergoSieć Testowa sp. z o.o." in page  # nazwa w nagłówku
    assert "nie dotyczy" in page  # Administratora się nie weryfikuje (decyzja 13)
    admin = db.scalars(select(User).where(User.login == "admin")).one()
    edit = web.get(f"/admin/uzytkownicy/{admin.id}").text  # podstrona – ta sama pozycja menu
    assert 'href="/admin/uzytkownicy" aria-current="page"' in edit


@pytest.mark.parametrize(
    ("role", "present", "absent"),
    [
        (Role.PRACOWNIK, ["Lista incydentów", "Notatki", "Dane CSIRT"], ["Zmień PIN"]),
        (Role.KIEROWNIK, ["Lista incydentów", "Weryfikacja użytkowników", "Zmień PIN"], []),
    ],
)
def test_menu_wg_roli(web, db, role, present, absent):
    make_user(db, "osoba", role, pin_hash="ustawiony" if role is Role.KIEROWNIK else None)
    login(web, "osoba")
    page = web.get("/").text
    for label in present:
        assert label in page
    for label in absent + ["Konta użytkowników"]:
        assert label not in page


def test_czytelna_strona_bledu(web, db):
    make_user(db)
    login(web)
    response = web.get("/admin/uzytkownicy")
    assert response.status_code == 403
    assert "Brak uprawnień" in response.text and "Brak uprawnień do tej strony" in response.text
    missing = web.get("/nie-ma-takiej")
    assert missing.status_code == 404 and "Nie ma takiej strony" in missing.text


def test_blad_dla_javascriptu_zostaje_json(web, db):
    make_user(db)
    login(web)
    response = web.get("/admin/uzytkownicy", headers={"accept": "application/json"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Brak uprawnień do tej strony"}
