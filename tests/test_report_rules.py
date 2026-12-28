"""Testy reguł raportów przy zmianach statusu incydentu (moduł 2b).

Źródła reguł: docs/PLAN.md sekcja 4.1, odpowiedzi autora P1–P4 (KSC-notatki/SCENARIUSZE-2b.md).
"""

from datetime import UTC, datetime

import pytest

from app.services.deadlines import EntityType, ReportType
from app.services.incident_workflow import IncidentStatus
from app.services.report_rules import (
    ReportRuleError,
    ReportState,
    can_submit,
    contact_change_requires_supplement,
    transition_effects,
)

S = IncidentStatus
R = ReportType
AT = datetime(2026, 11, 4, 11, 0, tzinfo=UTC)


def _sent(report_type):
    return ReportState(report_type, submitted_at=AT)


def _open(report_type):
    return ReportState(report_type)


def _problems(*args, **kwargs):
    with pytest.raises(ReportRuleError) as exc:
        can_submit(*args, **kwargs)
    return exc.value.problems


# --- can_submit: kiedy wolno oznaczyć raport jako przekazany -----------------------------------


def test_p2_wczesne_ostrzezenie_dopiero_po_klasyfikacji_jako_powazny():
    problems = _problems(
        R.EARLY_WARNING, S.ANALIZA, entity_type=EntityType.KLUCZOWY, is_serious=None, reports=[]
    )
    assert problems == [
        "Wczesne ostrzeżenie i zgłoszenie dotyczą incydentu poważnego – najpierw sklasyfikuj "
        "incydent jako poważny (art. 11 ust. 1 pkt 4 i 4a UKSC)"
    ]


def test_incydent_niepowazny_nie_ma_zgloszen():
    assert _problems(
        R.NOTIFICATION,
        S.SKLASYFIKOWANY,
        entity_type=EntityType.KLUCZOWY,
        is_serious=False,
        reports=[],
    )


@pytest.mark.parametrize("status", [S.SKLASYFIKOWANY, S.OBSLUGA, S.ZAMKNIETY])
def test_po_klasyfikacji_jako_powazny_mozna_przekazac(status):
    can_submit(
        R.EARLY_WARNING,
        status,
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=[_open(R.EARLY_WARNING)],
    )


def test_zamkniecie_nie_blokuje_zgloszenia():
    # S1: atak zatrzymany i incydent zamknięty, a zgłoszenie 72 h nadal do wysłania
    can_submit(
        R.NOTIFICATION,
        S.ZAMKNIETY,
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=[_sent(R.EARLY_WARNING)],
    )


def test_raportu_nie_mozna_przekazac_dwa_razy():
    problems = _problems(
        R.EARLY_WARNING,
        S.OBSLUGA,
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=[_sent(R.EARLY_WARNING)],
    )
    assert problems == [
        "Ten raport został już przekazany – nowe informacje przekaż jako uzupełnienie"
    ]


def test_raport_nie_dotyczy_nie_moze_byc_przekazany():
    state = ReportState(R.NOTIFICATION, not_applicable=True)
    assert _problems(
        R.NOTIFICATION, S.OBSLUGA, entity_type=EntityType.KLUCZOWY, is_serious=True, reports=[state]
    ) == ["Ten raport nie jest wymagany (nie dotyczy)"]


def test_uzupelnienie_wymaga_wczesniej_przekazanego_raportu():
    assert _problems(
        R.SUPPLEMENT, S.OBSLUGA, entity_type=EntityType.KLUCZOWY, is_serious=True, reports=[]
    ) == [
        "Uzupełnienie dotyczy przekazanego wcześniej wczesnego ostrzeżenia lub zgłoszenia "
        "(art. 12 ust. 5 i 7 UKSC)"
    ]
    can_submit(
        R.SUPPLEMENT,
        S.OBSLUGA,
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=[_sent(R.EARLY_WARNING)],
    )


@pytest.mark.parametrize("report_type", [R.FINAL, R.PROGRESS, R.INTERIM])
def test_sprawozdania_wymagaja_przekazanego_zgloszenia(report_type):
    problems = _problems(
        report_type,
        S.ZAMKNIETY,  # końcowe i tak wymaga zamknięcia – tu sprawdzamy tylko warunek zgłoszenia
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=[_sent(R.EARLY_WARNING)],
    )
    assert problems == [
        "Sprawozdania przekazuje się po zgłoszeniu incydentu (art. 11 ust. 1 pkt 4a–4c UKSC)"
    ]


@pytest.mark.parametrize("status", [S.SKLASYFIKOWANY, S.OBSLUGA])
def test_koncowe_dopiero_po_zamknieciu(status):
    # art. 12b – gdy obsługa trwa, w terminie końcowego idzie sprawozdanie z postępu
    sent = [_sent(R.EARLY_WARNING), _sent(R.NOTIFICATION)]
    kwargs = {"entity_type": EntityType.KLUCZOWY, "is_serious": True, "reports": sent}
    problems = _problems(R.FINAL, status, **kwargs)
    assert len(problems) == 1 and "po zakończeniu obsługi" in problems[0]
    can_submit(R.FINAL, S.ZAMKNIETY, **kwargs)
    can_submit(R.PROGRESS, S.OBSLUGA, **kwargs)  # z postępu – właśnie w trakcie obsługi


def test_po_odrzuceniu_tylko_uzupelnienie():
    reports = [_sent(R.EARLY_WARNING), ReportState(R.NOTIFICATION, not_applicable=True)]
    can_submit(
        R.SUPPLEMENT, S.ODRZUCONY, entity_type=EntityType.KLUCZOWY, is_serious=True, reports=reports
    )
    assert _problems(
        R.NOTIFICATION,
        S.ODRZUCONY,
        entity_type=EntityType.KLUCZOWY,
        is_serious=True,
        reports=reports,
    )


# --- transition_effects: skutki zmiany statusu --------------------------------------------------


def test_klasyfikacja_jako_powazny_uaktywnia_raporty():
    effects = transition_effects(
        EntityType.KLUCZOWY, S.ANALIZA, S.SKLASYFIKOWANY, at=AT, is_serious_after=True, reports=[]
    )
    assert effects.activate == {R.EARLY_WARNING, R.NOTIFICATION}
    assert effects.mark_not_applicable == set()
    assert effects.supplement_required is False


def test_podmiot_wazny_publiczny_bez_wczesnego_ostrzezenia():
    effects = transition_effects(
        EntityType.WAZNY_PUBLICZNY,
        S.ANALIZA,
        S.SKLASYFIKOWANY,
        at=AT,
        is_serious_after=True,
        reports=[],
    )
    assert effects.activate == {R.NOTIFICATION}


def test_ponowna_klasyfikacja_jako_powazny_przywraca_raporty_nie_dotyczy():
    reports = [ReportState(R.EARLY_WARNING, not_applicable=True), _sent(R.NOTIFICATION)]
    effects = transition_effects(
        EntityType.KLUCZOWY,
        S.ANALIZA,
        S.SKLASYFIKOWANY,
        at=AT,
        is_serious_after=True,
        reports=reports,
    )
    assert effects.activate == {R.EARLY_WARNING}  # przekazanego nie ruszamy


def test_obnizenie_klasy_niewyslane_raporty_nie_dotycza():
    reports = [_open(R.EARLY_WARNING), _open(R.NOTIFICATION)]
    effects = transition_effects(
        EntityType.KLUCZOWY,
        S.ANALIZA,
        S.SKLASYFIKOWANY,
        at=AT,
        is_serious_after=False,
        reports=reports,
    )
    assert effects.mark_not_applicable == {R.EARLY_WARNING, R.NOTIFICATION}
    assert effects.supplement_required is False


def test_obnizenie_klasy_po_wyslaniu_wymaga_uzupelnienia():
    reports = [_sent(R.EARLY_WARNING), _open(R.NOTIFICATION)]
    effects = transition_effects(
        EntityType.KLUCZOWY,
        S.ANALIZA,
        S.SKLASYFIKOWANY,
        at=AT,
        is_serious_after=False,
        reports=reports,
    )
    assert effects.mark_not_applicable == {R.NOTIFICATION}
    assert effects.supplement_required is True


def test_odrzucenie_niewyslane_nie_dotycza_a_po_wyslaniu_uzupelnienie():
    reports = [_sent(R.EARLY_WARNING), _open(R.NOTIFICATION)]
    effects = transition_effects(
        EntityType.KLUCZOWY,
        S.SKLASYFIKOWANY,
        S.ODRZUCONY,
        at=AT,
        is_serious_after=None,
        reports=reports,
    )
    assert effects.mark_not_applicable == {R.NOTIFICATION}
    assert effects.supplement_required is True


def test_zamkniecie_ustawia_date_i_nie_znosi_raportow():
    reports = [_sent(R.EARLY_WARNING), _open(R.NOTIFICATION)]
    effects = transition_effects(
        EntityType.KLUCZOWY, S.OBSLUGA, S.ZAMKNIETY, at=AT, is_serious_after=True, reports=reports
    )
    assert effects.closed_at == AT
    assert effects.mark_not_applicable == set()


@pytest.mark.parametrize(
    ("current", "target"),
    [(S.ZAREJESTROWANY, S.ANALIZA), (S.SKLASYFIKOWANY, S.OBSLUGA), (S.OBSLUGA, S.ANALIZA)],
)
def test_pozostale_przejscia_bez_skutkow_dla_raportow(current, target):
    effects = transition_effects(
        EntityType.KLUCZOWY,
        current,
        target,
        at=AT,
        is_serious_after=True,
        reports=[_open(R.EARLY_WARNING)],
    )
    assert (effects.activate, effects.mark_not_applicable, effects.supplement_required) == (
        set(),
        set(),
        False,
    )
    assert effects.closed_at is None


def test_skutki_wymagaja_daty_ze_strefa():
    with pytest.raises(ValueError, match="strefy czasowej"):
        transition_effects(
            EntityType.KLUCZOWY,
            S.OBSLUGA,
            S.ZAMKNIETY,
            at=datetime(2026, 11, 4, 11, 0),
            is_serious_after=True,
            reports=[],
        )


# --- P4: zmiana osoby kontaktowej ---------------------------------------------------------------


def test_zmiana_osoby_kontaktowej_po_wyslaniu_wymaga_uzupelnienia():
    assert contact_change_requires_supplement([_sent(R.EARLY_WARNING)]) is True


def test_zmiana_osoby_kontaktowej_przed_wyslaniem_bez_uzupelnienia():
    # dane trafią od razu do raportu (art. 12 ust. 1 pkt 3), uzupełnienie niepotrzebne
    assert contact_change_requires_supplement([_open(R.EARLY_WARNING)]) is False


# --- art. 12c: podmiot ważny publiczny ----------------------------------------------------------


@pytest.mark.parametrize("report_type", [R.EARLY_WARNING, R.FINAL, R.PROGRESS, R.INTERIM])
def test_podmiot_wazny_publiczny_tylko_zgloszenie(report_type):
    reports = [_sent(R.NOTIFICATION)]
    problems = _problems(
        report_type,
        S.OBSLUGA,
        entity_type=EntityType.WAZNY_PUBLICZNY,
        is_serious=True,
        reports=reports,
    )
    assert problems == [
        "Podmiot ważny publiczny nie przekazuje tego raportu – tylko zgłoszenie (art. 12c UKSC)"
    ]


def test_podmiot_wazny_publiczny_zgloszenie_i_uzupelnienie_dozwolone():
    can_submit(
        R.NOTIFICATION,
        S.SKLASYFIKOWANY,
        entity_type=EntityType.WAZNY_PUBLICZNY,
        is_serious=True,
        reports=[],
    )
    can_submit(
        R.SUPPLEMENT,
        S.OBSLUGA,
        entity_type=EntityType.WAZNY_PUBLICZNY,
        is_serious=True,
        reports=[_sent(R.NOTIFICATION)],
    )


def test_klasyfikacja_jako_powazny_wymaga_typu_podmiotu():
    with pytest.raises(ValueError, match="typ podmiotu"):
        transition_effects(
            None, S.ANALIZA, S.SKLASYFIKOWANY, at=AT, is_serious_after=True, reports=[]
        )


def test_bez_typu_podmiotu_inne_przejscia_dzialaja():
    effects = transition_effects(
        None, S.OBSLUGA, S.ZAMKNIETY, at=AT, is_serious_after=True, reports=[]
    )
    assert effects.closed_at == AT
