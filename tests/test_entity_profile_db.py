"""„Dane o firmie” – część Kierownika profilu podmiotu (moduł 6a). Dane fikcyjne."""

import pytest
from sqlalchemy import select

from app.models import AuditLog, Entity, Role
from app.models.entity import SizeCategory
from app.services.deadlines import EntityType
from app.services.entity_profile import SECTOR_CHOICES, save_manager_profile
from tests.web import csrf_of, login, make_entity, make_user

ELECTRICITY = next(i for i, c in enumerate(SECTOR_CHOICES) if c.subsector == "Energia elektryczna")
FULL = {
    "registry_number": "0000123456",
    "regon": "123456785",
    "correspondence_address": "skr. poczt. 1, 00-001 Warszawa",
    "email": "biuro@energosiec.example",
    "phone": "+48 22 000 00 00",
    "entity_type": "KLUCZOWY",
    "sector_choice": str(ELECTRICITY),
    "entity_kind": "Operator systemu dystrybucyjnego",
    "size_category": "DUZA",
    "competent_csirt": "CSIRT sektorowy",
    "dpo_name": "Inspektor Testowy",
    "dpo_email": "iod@energosiec.example",
}


@pytest.fixture
def manager(db):
    make_entity(db)
    return make_user(db, "kierownik", Role.KIEROWNIK, pin_hash="ustawiony")


# --- usługa ---------------------------------------------------------------------------------------


def test_kierownik_zapisuje_profil(db, manager):
    entity = save_manager_profile(db, by=manager, is_critical_entity=True, **FULL)
    assert entity.entity_type is EntityType.KLUCZOWY
    assert (entity.annex, entity.sector, entity.subsector) == (1, "Energia", "Energia elektryczna")
    assert entity.size_category is SizeCategory.DUZA and entity.is_critical_entity
    assert entity.e_delivery_address is None  # puste pole = brak danych


def test_puste_pola_czyszcza_dane(db, manager):
    save_manager_profile(db, by=manager, **FULL)
    entity = save_manager_profile(db, by=manager)
    assert entity.entity_type is None and entity.sector is None and entity.regon is None


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"regon": "123456789"}, "REGON"),
        ({"email": "biuro"}, "E-mail podmiotu"),
        ({"dpo_email": "iod"}, "E-mail inspektora"),
        ({"entity_type": "INNY"}, "Nieznany typ"),
        ({"sector_choice": "999"}, "Nieznany sektor"),
        ({"size_category": "OGROMNA"}, "Nieznana kategoria"),
    ],
)
def test_bledy_profilu(db, manager, data, message):
    with pytest.raises(ValueError, match=message):
        save_manager_profile(db, by=manager, **data)


def test_tylko_kierownik(db, manager):
    with pytest.raises(PermissionError):
        save_manager_profile(db, by=make_user(db), **FULL)


def test_najpierw_administrator(db):
    manager = make_user(db, "kierownik", Role.KIEROWNIK)
    with pytest.raises(ValueError, match="Najpierw Administrator"):
        save_manager_profile(db, by=manager)


def test_kazdy_sektor_z_katalogu_przechodzi_walidacje(db, manager):
    for index in range(len(SECTOR_CHOICES)):
        save_manager_profile(db, by=manager, sector_choice=str(index))


# --- strona ---------------------------------------------------------------------------------------


def test_kierownik_zapisuje_przez_strone(web, db, manager):
    login(web, "kierownik")
    token = csrf_of(web.get("/podmiot"))
    response = web.post("/podmiot", data=FULL | {"csrf_token": token, "is_critical_entity": "tak"})
    assert response.headers["location"] == "/podmiot?info=zapisano"
    page = web.get("/podmiot").text
    assert 'value="0000123456"' in page and "selected>Energia – Energia elektryczna" in page
    log = db.scalars(
        select(AuditLog).where(AuditLog.table_name == "entity").order_by(AuditLog.id.desc())
    ).first()
    assert log.user_id == manager.id and log.changes["registry_number"][1] == "0000123456"


def test_blad_zostawia_wpisane_dane(web, db, manager):
    login(web, "kierownik")
    token = csrf_of(web.get("/podmiot"))
    response = web.post("/podmiot", data=FULL | {"csrf_token": token, "regon": "123456789"})
    assert response.status_code == 400 and 'value="0000123456"' in response.text
    assert db.get(Entity, 1).registry_number is None


def test_pracownik_tylko_oglada(web, db, manager):
    make_user(db)
    login(web)
    page = web.get("/podmiot").text
    assert "Uzupełnia je Kierownik" in page and "Zapisz dane" not in page
    assert 'name="regon"' not in page and "<dt>REGON</dt><dd>–</dd>" in page  # odczyt (F23)
    assert 'id="csirt"' in page and 'id="iod"' in page  # kotwice z menu działają
    response = web.post("/podmiot", data=FULL | {"csrf_token": csrf_of(web.get("/"))})
    assert response.status_code == 403
    assert db.get(Entity, 1).registry_number is None


def test_menu_prowadzi_do_danych(web, db, manager):
    login(web, "kierownik")
    page = web.get("/").text
    assert 'href="/podmiot"' in page and 'href="/podmiot#csirt"' in page
    assert 'href="/podmiot#iod"' in page
