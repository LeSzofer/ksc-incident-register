"""Ikonka (i) z wyjaśnieniem pola: kompletność słownika i poprawny HTML. Dane fikcyjne."""

import re
from collections import Counter
from pathlib import Path

import pytest

from app.help_texts import HELP
from app.models import Role
from tests.test_register_db import _profile, _serious
from tests.web import login, make_entity, make_user

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
USED = {
    key
    for path in TEMPLATES.rglob("*.html")
    for key in re.findall(r'info_icon\(\s*(?:help or name|"([a-z_]+)")', path.read_text("utf-8"))
    if key
}


def test_kazdy_klucz_z_szablonow_ma_wyjasnienie():
    assert USED - HELP.keys() == set()  # brak klucza = pusty dymek


def test_kazde_wyjasnienie_jest_uzywane():
    profile_fields = set(
        re.findall(
            r'field\("([a-z_]+)"', (TEMPLATES / "entity" / "profile.html").read_text("utf-8")
        )
    )
    profile_heads = set(
        re.findall(r'head\("([a-z_]+)"', (TEMPLATES / "entity" / "profile.html").read_text("utf-8"))
    )
    assert HELP.keys() - USED - profile_fields - profile_heads == set()


def _ids(html: str) -> Counter:
    return Counter(re.findall(r'\sid="([^"]+)"', html))


def _check_page(html: str) -> None:
    duplicates = [i for i, n in _ids(html).items() if n > 1]
    assert duplicates == []
    for target in re.findall(r'aria-describedby="([^"]+)"', html):
        assert f'id="{target}"' in html and 'role="tooltip"' in html


@pytest.fixture
def manager_web(web, db, clock):
    make_entity(db)
    make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")
    login(web, "kierownik")
    return web


def test_dane_o_firmie_maja_wyjasnienia(manager_web):
    html = manager_web.get("/podmiot").text
    _check_page(html)
    assert html.count('class="info-btn"') >= 15
    assert "art. 7 ust. 2 pkt 2" in html and "kolumna III" in html  # skąd „rodzaj podmiotu”


def test_strony_incydentu_maja_wyjasnienia(web, db, clock):
    _profile(db)
    make_user(db)
    login(web)
    incident = _serious(db)
    for path in (
        "/",
        "/incydenty/nowy",
        f"/incydenty/{incident.id}",
        f"/incydenty/{incident.id}?zakladka=raporty",
        f"/incydenty/{incident.id}/edycja",
    ):
        html = web.get(path).text
        _check_page(html)
        assert 'class="info-btn"' in html, path
