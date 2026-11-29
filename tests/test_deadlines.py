"""Testy silnika terminów – porcja 1a: wczesne ostrzeżenie (24 h) i zgłoszenie (72 h).

Przypadki testowe (TC) i oczekiwane wyniki ustalił autor (KSC-notatki, 29.11.2026).
Czas wpisywany i porównywany jest w czasie polskim (Europe/Warsaw).
"""

from datetime import UTC, datetime

import pytest

from app.services.deadlines import (
    WARSAW,
    AmbiguousLocalTimeError,
    EntityType,
    NonexistentLocalTimeError,
    ReportType,
    initial_deadlines,
    local_to_utc,
)


def _warsaw(text: str) -> datetime:
    """'2026-12-04 18:30' → świadoma strefy data w czasie polskim."""
    return local_to_utc(datetime.fromisoformat(text)).astimezone(WARSAW)


def _due(entity_type: EntityType, detected: str) -> dict[ReportType, datetime]:
    deadlines = initial_deadlines(entity_type, local_to_utc(datetime.fromisoformat(detected)))
    return {d.report_type: d.due_at.astimezone(WARSAW) for d in deadlines}


# --- TC1, TC2: weekend i godziny pracy nie mają znaczenia ---------------------------------


def test_tc1_podmiot_kluczowy_wykrycie_w_piatek_wieczorem():
    due = _due(EntityType.KLUCZOWY, "2026-12-04 18:30")  # piątek
    assert due[ReportType.EARLY_WARNING] == _warsaw("2026-12-05 18:30")  # sobota
    assert due[ReportType.NOTIFICATION] == _warsaw("2026-12-07 18:30")  # poniedziałek


def test_tc2_podmiot_kluczowy_wykrycie_w_sobote_w_nocy():
    due = _due(EntityType.KLUCZOWY, "2026-12-05 02:30")  # sobota
    assert due[ReportType.EARLY_WARNING] == _warsaw("2026-12-06 02:30")  # niedziela
    assert due[ReportType.NOTIFICATION] == _warsaw("2026-12-08 02:30")  # wtorek


# --- TC3: zmiana czasu ----------------------------------------------------------------------


def test_tc3a_godzina_nieistniejaca_przy_zmianie_na_czas_letni_jest_odrzucana():
    # 28.03.2027: zegary z 02:00 przestawiane na 03:00 – 02:30 nie istnieje
    with pytest.raises(NonexistentLocalTimeError):
        local_to_utc(datetime(2027, 3, 28, 2, 30))


def test_tc3b_24_godziny_przez_zmiane_czasu_to_rzeczywiste_godziny():
    # doba 27/28.03.2027 ma 23 godziny → na zegarze termin wypada godzinę później
    due = _due(EntityType.KLUCZOWY, "2027-03-27 10:00")
    assert due[ReportType.EARLY_WARNING] == _warsaw("2027-03-28 11:00")
    assert due[ReportType.NOTIFICATION] == _warsaw("2027-03-30 11:00")


def test_godzina_dwuznaczna_przy_zmianie_na_czas_zimowy_wymaga_doprecyzowania():
    # 31.10.2027: zegary z 03:00 cofane na 02:00 – 02:30 występuje dwa razy
    with pytest.raises(AmbiguousLocalTimeError):
        local_to_utc(datetime(2027, 10, 31, 2, 30))


def test_godzina_dwuznaczna_mozna_wskazac_jawnie():
    first = local_to_utc(datetime(2027, 10, 31, 2, 30), fold=0)  # jeszcze czas letni
    second = local_to_utc(datetime(2027, 10, 31, 2, 30), fold=1)  # już czas zimowy
    assert first == datetime(2027, 10, 31, 0, 30, tzinfo=UTC)
    assert second == datetime(2027, 10, 31, 1, 30, tzinfo=UTC)


# --- TC4, TC5: wyjątki dla typów podmiotów --------------------------------------------------


def test_tc4_dostawca_uslug_zaufania_zgloszenie_w_24_godziny():
    due = _due(EntityType.DOSTAWCA_USLUG_ZAUFANIA, "2026-12-04 18:30")
    assert due[ReportType.NOTIFICATION] == _warsaw("2026-12-05 18:30")


def test_tc5_podmiot_wazny_publiczny_bez_wczesnego_ostrzezenia():
    due = _due(EntityType.WAZNY_PUBLICZNY, "2026-12-04 18:30")
    assert ReportType.EARLY_WARNING not in due
    assert due[ReportType.NOTIFICATION] == _warsaw("2026-12-07 18:30")


@pytest.mark.parametrize("entity_type", [EntityType.KLUCZOWY, EntityType.WAZNY])
def test_podmiot_kluczowy_i_wazny_maja_te_same_terminy(entity_type):
    due = _due(entity_type, "2026-12-04 18:30")
    assert set(due) == {ReportType.EARLY_WARNING, ReportType.NOTIFICATION}


# --- Podstawa prawna i ochrona przed błędami ----------------------------------------------


def test_kazdy_termin_ma_podstawe_prawna():
    for entity_type in EntityType:
        for deadline in initial_deadlines(entity_type, datetime(2026, 12, 4, 17, 30, tzinfo=UTC)):
            assert deadline.legal_basis.startswith("art. ")


def test_data_bez_strefy_czasowej_jest_odrzucana():
    with pytest.raises(ValueError, match="strefy czasowej"):
        initial_deadlines(EntityType.KLUCZOWY, datetime(2026, 12, 4, 18, 30))


def test_terminy_sa_zwracane_w_utc():
    deadlines = initial_deadlines(EntityType.KLUCZOWY, _warsaw("2026-12-04 18:30"))
    assert all(d.due_at.tzinfo == UTC for d in deadlines)
