"""Testy tabeli profilu podmiotu na prawdziwym PostgreSQL (moduł 3a-2).

Dane fikcyjne: EnergoSieć Testowa sp. z o.o., NIP 123-456-32-18 (wzorcowy numer testowy).
"""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import Entity
from app.models.entity import SizeCategory
from app.services.deadlines import EntityType
from app.services.identifiers import IdentifierError


def _admin_part(**fields) -> Entity:
    data = {
        "name": "EnergoSieć Testowa sp. z o.o.",
        "address": "ul. Przykładowa 1, 00-001 Warszawa",
        "nip": "123-456-32-18",
    }
    return Entity(**(data | fields))


def test_administrator_zapisuje_dane_podstawowe(db):
    db.add(_admin_part())
    db.commit()

    entity = db.scalars(select(Entity)).one()
    assert entity.id == 1
    assert entity.nip == "1234563218"  # zapisany bez myślników
    assert entity.is_critical_entity is False
    assert entity.entity_type is None  # część Kierownika jeszcze pusta
    assert entity.updated_at.tzinfo is not None  # timestamptz


def test_kierownik_uzupelnia_dane_do_raportowania(db):
    db.add(_admin_part())
    db.commit()
    entity = db.get(Entity, 1)
    entity.entity_type = EntityType.KLUCZOWY
    entity.annex = 1
    entity.sector = "Energia"
    entity.subsector = "Energia elektryczna"
    entity.size_category = SizeCategory.DUZA
    entity.is_critical_entity = True
    entity.regon = "123456785"
    entity.registry_number = "0000123456"
    db.commit()

    db.expire_all()
    saved = db.get(Entity, 1)
    assert saved.entity_type is EntityType.KLUCZOWY
    assert saved.size_category is SizeCategory.DUZA
    assert saved.regon == "123456785"


def test_tylko_jeden_podmiot_na_instalacje(db):
    db.add(_admin_part())
    db.commit()
    db.add(Entity(id=2, name="Drugi", address="ul. Inna 2", nip="1234563218"))
    with pytest.raises(IntegrityError, match="ck_entity_single_row"):
        db.commit()


def test_baza_odrzuca_nieznany_typ_podmiotu(db):
    # ograniczenie CHECK po stronie bazy – nawet z pominięciem aplikacji
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO entity (id, name, address, nip, entity_type, is_critical_entity) "
                "VALUES (1, 'X', 'Y', '1234563218', 'NIEZNANY', false)"
            )
        )


def test_bledny_nip_zatrzymany_przed_zapisem():
    with pytest.raises(IdentifierError):
        _admin_part(nip="1234563219")


def test_sektor_musi_pochodzic_z_wlasciwego_zalacznika(db):
    db.add(_admin_part(annex=1, sector="Usługi pocztowe"))  # sektor z załącznika nr 2
    with pytest.raises(ValueError, match="załączniku nr 1"):
        db.flush()


def test_podsektor_musi_nalezec_do_sektora(db):
    db.add(_admin_part(annex=1, sector="Transport", subsector="Gaz"))
    with pytest.raises(ValueError, match="nie należy"):
        db.flush()


def test_baza_odrzuca_zalacznik_inny_niz_1_i_2(db):
    with pytest.raises(IntegrityError, match="ck_entity_annex_1_or_2"):
        db.execute(
            text(
                "INSERT INTO entity (id, name, address, nip, annex, is_critical_entity) "
                "VALUES (1, 'X', 'Y', '1234563218', 3, false)"
            )
        )
