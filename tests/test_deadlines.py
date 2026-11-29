"""Testy silnika terminów.

- porcja 1a: wczesne ostrzeżenie (24 h) i zgłoszenie (72 h),
- porcja 1b: sprawozdanie końcowe (miesiąc, art. 112 KC), sprawozdanie z postępu (art. 12b),
<<<<<<< Updated upstream
  sprawozdanie okresowe na wniosek CSIRT.
=======
  sprawozdanie okresowe na wniosek CSIRT,
- porcja 1c: stan terminu (w toku / zbliżający się / przekroczony / przekazany / nie dotyczy).
>>>>>>> Stashed changes

Przypadki testowe (TC) i oczekiwane wyniki ustalił autor (KSC-notatki, 29.11.2026).
Czas wpisywany i porównywany jest w czasie polskim (Europe/Warsaw).
"""

<<<<<<< Updated upstream
from datetime import UTC, date, datetime
=======
from datetime import UTC, date, datetime, timedelta
>>>>>>> Stashed changes

import pytest

from app.services.deadlines import (
    WARSAW,
    AmbiguousLocalTimeError,
<<<<<<< Updated upstream
=======
    DeadlineStatus,
>>>>>>> Stashed changes
    EntityType,
    NonexistentLocalTimeError,
    ReportType,
    add_months,
<<<<<<< Updated upstream
=======
    deadline_status,
>>>>>>> Stashed changes
    end_of_day,
    initial_deadlines,
    interim_report_deadline,
    local_to_utc,
    reports_after_notification,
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


def test_tc4_dostawca_uslug_zaufania_oba_raporty_w_24_godziny():
    # art. 11 ust. 1a skraca termin zgłoszenia; wczesne ostrzeżenie (pkt 4) nadal obowiązuje
    due = _due(EntityType.DOSTAWCA_USLUG_ZAUFANIA, "2026-12-04 18:30")
    assert due[ReportType.EARLY_WARNING] == _warsaw("2026-12-05 18:30")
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


# === Porcja 1b ===============================================================================

# --- Termin miesięczny wg art. 112 KC (reguła autora) ---------------------------------------


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (date(2027, 1, 17), date(2027, 2, 17)),  # ten sam dzień kolejnego miesiąca
        (date(2027, 1, 30), date(2027, 2, 28)),  # TC6: brak 30.02 → ostatni dzień lutego
        (date(2027, 1, 31), date(2027, 2, 28)),
        (date(2028, 1, 30), date(2028, 2, 29)),  # rok przestępny
        (date(2027, 3, 31), date(2027, 4, 30)),  # kwiecień ma 30 dni
        (date(2026, 12, 15), date(2027, 1, 15)),  # przejście przez koniec roku
    ],
)
def test_add_months_wg_art_112_kc(start, expected):
    assert add_months(start, 1) == expected


def test_termin_miesieczny_konczy_sie_z_uplywem_dnia():
    assert end_of_day(date(2027, 2, 17)) == _warsaw("2027-02-17 23:59:59")


def test_dzien_zgloszenia_liczony_w_czasie_polskim():
    # 16.01.2027 23:30 UTC to już 17.01.2027 00:30 w Polsce → termin 17.02.2027
    submitted = datetime(2027, 1, 16, 23, 30, tzinfo=UTC)
    reports = _after(EntityType.KLUCZOWY, submitted, as_of=submitted)
    assert reports[ReportType.FINAL] == _warsaw("2027-02-17 23:59:59")


def test_termin_miesieczny_przez_zmiane_czasu():
    reports = _after(EntityType.KLUCZOWY, _warsaw("2027-03-10 12:00"), as_of=None)
    assert reports[ReportType.FINAL] == _warsaw("2027-04-10 23:59:59")  # już czas letni


def test_sobota_nie_przesuwa_terminu():
    # art. 115 KC nie stosujemy (decyzja autora): 13.03.2027 to sobota
    reports = _after(EntityType.KLUCZOWY, _warsaw("2027-02-13 09:00"), as_of=None)
    assert reports[ReportType.FINAL] == _warsaw("2027-03-13 23:59:59")


# --- TC7: obsługa trwa dłużej niż miesiąc (art. 12b) ------------------------------------------

ZGLOSZENIE = "2026-12-04 10:00"  # termin sprawozdania końcowego: 04.01.2027 23:59:59


def _after(entity_type, submitted, as_of, closed=None):
    deadlines = reports_after_notification(
        entity_type, notification_submitted_at=submitted, handling_closed_at=closed, as_of=as_of
    )
    return {d.report_type: d.due_at.astimezone(WARSAW) for d in deadlines}


def test_tc7a_obsluga_zakonczona_przed_terminem_tylko_sprawozdanie_koncowe():
    reports = _after(
        EntityType.KLUCZOWY, _warsaw(ZGLOSZENIE), as_of=None, closed=_warsaw("2026-12-20 15:00")
    )
    assert reports == {ReportType.FINAL: _warsaw("2027-01-04 23:59:59")}


def test_tc7b_obsluga_trwa_przed_terminem_oczekiwane_sprawozdanie_koncowe():
    reports = _after(EntityType.KLUCZOWY, _warsaw(ZGLOSZENIE), as_of=_warsaw("2026-12-20 15:00"))
    assert reports == {ReportType.FINAL: _warsaw("2027-01-04 23:59:59")}


def test_tc7c_obsluga_trwa_po_terminie_sprawozdanie_z_postepu():
    reports = _after(EntityType.KLUCZOWY, _warsaw(ZGLOSZENIE), as_of=_warsaw("2027-01-10 08:00"))
    # końcowe nieznane, dopóki obsługa się nie zakończy
    assert reports == {ReportType.PROGRESS: _warsaw("2027-01-04 23:59:59")}


def test_tc7d_obsluga_zakonczona_po_terminie_postep_i_koncowe_miesiac_od_zakonczenia():
    reports = _after(
        EntityType.KLUCZOWY, _warsaw(ZGLOSZENIE), as_of=None, closed=_warsaw("2027-01-15 16:00")
    )
    assert reports == {
        ReportType.PROGRESS: _warsaw("2027-01-04 23:59:59"),  # art. 12b ust. 1
        ReportType.FINAL: _warsaw("2027-02-15 23:59:59"),  # art. 12b ust. 2
    }


def test_zakonczenie_w_ostatnim_dniu_terminu_jest_w_terminie():
    reports = _after(
        EntityType.KLUCZOWY, _warsaw(ZGLOSZENIE), as_of=None, closed=_warsaw("2027-01-04 22:00")
    )
    assert set(reports) == {ReportType.FINAL}


def test_podstawy_prawne_sprawozdan():
    deadlines = reports_after_notification(
        EntityType.KLUCZOWY,
        notification_submitted_at=_warsaw(ZGLOSZENIE),
        handling_closed_at=_warsaw("2027-01-15 16:00"),
    )
    bases = {d.report_type: d.legal_basis for d in deadlines}
    assert bases == {
        ReportType.PROGRESS: "art. 12b ust. 1 UKSC",
        ReportType.FINAL: "art. 12b ust. 2 UKSC",
    }


# --- TC5 (rozszerzenie): podmiot ważny publiczny bez sprawozdań (art. 12c) ---------------------


def test_tc5_podmiot_wazny_publiczny_bez_sprawozdan():
    assert _after(EntityType.WAZNY_PUBLICZNY, _warsaw(ZGLOSZENIE), as_of=None) == {}
    with pytest.raises(ValueError, match="art. 12c"):
<<<<<<< Updated upstream
        interim_report_deadline(EntityType.WAZNY_PUBLICZNY, _warsaw("2026-12-10 12:00"))
=======
        interim_report_deadline(
            EntityType.WAZNY_PUBLICZNY,
            requested_at=_warsaw("2026-12-08 09:00"),
            requested_due_at=_warsaw("2026-12-10 12:00"),
        )
>>>>>>> Stashed changes


# --- Sprawozdanie okresowe (art. 11 ust. 1 pkt 4b) ----------------------------------------------


def test_sprawozdanie_okresowe_w_terminie_z_wniosku_csirt():
<<<<<<< Updated upstream
    deadline = interim_report_deadline(EntityType.KLUCZOWY, _warsaw("2026-12-10 12:00"))
=======
    deadline = interim_report_deadline(
        EntityType.KLUCZOWY,
        requested_at=_warsaw("2026-12-08 09:00"),
        requested_due_at=_warsaw("2026-12-10 12:00"),
    )
>>>>>>> Stashed changes
    assert deadline.report_type == ReportType.INTERIM
    assert deadline.due_at == _warsaw("2026-12-10 12:00")
    assert deadline.due_at.tzinfo == UTC
    assert deadline.legal_basis == "art. 11 ust. 1 pkt 4b UKSC"


def test_sprawozdania_odrzucaja_daty_bez_strefy():
    with pytest.raises(ValueError, match="strefy czasowej"):
        reports_after_notification(
            EntityType.KLUCZOWY, notification_submitted_at=datetime(2026, 12, 4, 10, 0)
        )
<<<<<<< Updated upstream
=======


# === Porcja 1c: stan terminu =================================================================

WYKRYCIE = "2026-12-04 08:00"  # wczesne ostrzeżenie do 05.12 08:00 (24 h)


def _early_warning():
    deadlines = initial_deadlines(EntityType.KLUCZOWY, _warsaw(WYKRYCIE))
    return next(d for d in deadlines if d.report_type is ReportType.EARLY_WARNING)


def _status_after(hours: float, **kwargs) -> DeadlineStatus:
    as_of = _warsaw(WYKRYCIE) + timedelta(hours=hours)
    return deadline_status(_early_warning(), as_of=as_of, **kwargs)


def test_termin_w_toku_gdy_zostalo_wiecej_niz_25_procent_czasu():
    assert _status_after(17) is DeadlineStatus.W_TOKU  # zostało 7 h z 24 h (29%)


def test_dokladnie_25_procent_to_jeszcze_w_toku():
    assert _status_after(18) is DeadlineStatus.W_TOKU  # zostało 6 h = 25%


def test_termin_zblizajacy_sie_ponizej_25_procent_czasu():
    assert _status_after(18 + 1 / 60) is DeadlineStatus.ZBLIZAJACY  # zostało 5 h 59 min


def test_w_ostatniej_chwili_terminu_jeszcze_nie_przekroczony():
    assert _status_after(24) is DeadlineStatus.ZBLIZAJACY


def test_termin_przekroczony_po_uplywie():
    assert _status_after(24 + 1 / 3600) is DeadlineStatus.PRZEKROCZONY  # sekunda po terminie


def test_raport_przekazany_w_terminie():
    submitted = _warsaw("2026-12-04 20:00")
    assert _status_after(40, submitted_at=submitted) is DeadlineStatus.PRZEKAZANY


def test_raport_przekazany_po_terminie_jest_odnotowany():
    submitted = _warsaw("2026-12-05 09:30")  # 1,5 h po terminie
    assert _status_after(40, submitted_at=submitted) is DeadlineStatus.PRZEKAZANY_PO_TERMINIE


def test_nie_dotyczy_ma_pierwszenstwo():
    # np. reklasyfikacja na incydent zwykły albo fałszywy alarm (PLAN.md sekcja 4.1)
    assert _status_after(30, not_applicable=True) is DeadlineStatus.NIE_DOTYCZY


def test_tc8_pozna_klasyfikacja_wczesne_ostrzezenie_od_razu_przekroczone():
    # incydent uznany za poważny dopiero 30 h po wykryciu – terminy liczą się od wykrycia
    detected = _warsaw(WYKRYCIE)
    classified_at = detected + timedelta(hours=30)
    statuses = {
        d.report_type: deadline_status(d, as_of=classified_at)
        for d in initial_deadlines(EntityType.KLUCZOWY, detected)
    }
    assert statuses == {
        ReportType.EARLY_WARNING: DeadlineStatus.PRZEKROCZONY,
        ReportType.NOTIFICATION: DeadlineStatus.W_TOKU,  # zostało 42 h z 72 h
    }


def test_prog_25_procent_dla_sprawozdania_koncowego():
    # zgłoszenie 04.12.2026 10:00 → termin 04.01.2027 23:59:59; okres ok. 31,6 doby
    (final,) = reports_after_notification(
        EntityType.KLUCZOWY, notification_submitted_at=_warsaw("2026-12-04 10:00")
    )
    assert deadline_status(final, as_of=_warsaw("2026-12-25 12:00")) is DeadlineStatus.W_TOKU
    assert deadline_status(final, as_of=_warsaw("2026-12-28 12:00")) is DeadlineStatus.ZBLIZAJACY


def test_kazdy_termin_zna_poczatek_okresu():
    detected = _warsaw(WYKRYCIE)
    assert all(d.starts_at == detected for d in initial_deadlines(EntityType.KLUCZOWY, detected))


def test_stan_terminu_odrzuca_daty_bez_strefy():
    with pytest.raises(ValueError, match="strefy czasowej"):
        deadline_status(_early_warning(), as_of=datetime(2026, 12, 4, 20, 0))
>>>>>>> Stashed changes
