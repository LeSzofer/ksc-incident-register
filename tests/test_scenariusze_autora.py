"""Scenariusze obsługi incydentu opisane przez autora (KSC-notatki/SCENARIUSZE-2b.md).

Każdy test przechodzi scenariusz krok po kroku przez trzy części logiki:
maszynę stanów (incident_workflow), reguły raportów (report_rules) i silnik terminów (deadlines).
Daty z opisu autora; dni tygodnia poprawione wg kalendarza.
"""

from datetime import datetime

import pytest

from app.services.deadlines import (
    WARSAW,
    DeadlineStatus,
    EntityType,
    ReportType,
    deadline_status,
    initial_deadlines,
    local_to_utc,
    reports_after_notification,
)
from app.services.incident_workflow import (
    IncidentStatus,
    TransitionError,
    TransitionRequest,
    validate_transition,
)
from app.services.report_rules import (
    ReportRuleError,
    ReportState,
    can_submit,
    contact_change_requires_supplement,
    transition_effects,
)

S = IncidentStatus
R = ReportType


def _t(text: str) -> datetime:
    return local_to_utc(datetime.fromisoformat(text))


def _due(deadlines, report_type) -> datetime:
    return next(d for d in deadlines if d.report_type is report_type)


def test_s1_ddos_na_serwer_pocztowy():
    """Przedsiębiorca komunikacji elektronicznej (kluczowy), DDoS, ok. 10 000 odbiorców."""
    entity = EntityType.KLUCZOWY
    detected = _t("2026-11-04 08:15")  # środa

    validate_transition(S.ZAREJESTROWANY, S.ANALIZA, TransitionRequest())  # 09:00

    # P2: wczesnego ostrzeżenia nie da się oznaczyć jako przekazanego w ANALIZIE
    with pytest.raises(ReportRuleError):
        can_submit(R.EARLY_WARNING, S.ANALIZA, entity_type=entity, is_serious=None, reports=[])

    # klasyfikacja jako poważny → wymagane wczesne ostrzeżenie i zgłoszenie
    validate_transition(S.ANALIZA, S.SKLASYFIKOWANY, TransitionRequest(has_classification=True))
    effects = transition_effects(
        entity,
        S.ANALIZA,
        S.SKLASYFIKOWANY,
        at=_t("2026-11-04 12:00"),
        is_serious_after=True,
        reports=[],
    )
    assert effects.activate == {R.EARLY_WARNING, R.NOTIFICATION}

    deadlines = initial_deadlines(entity, detected)
    assert _due(deadlines, R.EARLY_WARNING).due_at == _t("2026-11-05 08:15")  # czwartek
    assert _due(deadlines, R.NOTIFICATION).due_at == _t("2026-11-07 08:15")  # sobota

    # 12:30 – wczesne ostrzeżenie przekazane w terminie
    can_submit(R.EARLY_WARNING, S.SKLASYFIKOWANY, entity_type=entity, is_serious=True, reports=[])
    early_warning_sent = _t("2026-11-04 12:30")
    status = deadline_status(
        _due(deadlines, R.EARLY_WARNING), as_of=early_warning_sent, submitted_at=early_warning_sent
    )
    assert status is DeadlineStatus.PRZEKAZANY

    # atak zatrzymany: OBSŁUGA → ZAMKNIĘTY (wnioski wymagane), zgłoszenie 72 h nadal obowiązuje
    reports = [ReportState(R.EARLY_WARNING, submitted_at=early_warning_sent)]
    validate_transition(S.SKLASYFIKOWANY, S.OBSLUGA, TransitionRequest())
    with pytest.raises(TransitionError):
        validate_transition(S.OBSLUGA, S.ZAMKNIETY, TransitionRequest())
    validate_transition(
        S.OBSLUGA, S.ZAMKNIETY, TransitionRequest(lessons_learned="Ochrona anty-DDoS u operatora")
    )
    effects = transition_effects(
        entity,
        S.OBSLUGA,
        S.ZAMKNIETY,
        at=_t("2026-11-04 18:00"),
        is_serious_after=True,
        reports=reports,
    )
    assert effects.mark_not_applicable == set()
    can_submit(R.NOTIFICATION, S.ZAMKNIETY, entity_type=entity, is_serious=True, reports=reports)

    # zgłoszenie przekazane w piątek → sprawozdanie końcowe miesiąc od dnia zgłoszenia
    (final,) = reports_after_notification(
        entity,
        notification_submitted_at=_t("2026-11-06 10:00"),
        handling_closed_at=effects.closed_at,
    )
    assert final.report_type is R.FINAL
    assert final.due_at == _t("2026-12-06 23:59:59.999999")


def test_s2_ransomware_u_dostawcy_oprogramowania():
    """Ransomware, dane firm współpracujących i kod aplikacji; później żądanie okupu."""
    entity = EntityType.KLUCZOWY
    detected = _t("2026-11-06 10:00")  # piątek
    deadlines = initial_deadlines(entity, detected)
    assert _due(deadlines, R.EARLY_WARNING).due_at == _t("2026-11-07 10:00")
    assert _due(deadlines, R.NOTIFICATION).due_at == _t("2026-11-09 10:00")

    # 15:00 – po klasyfikacji jako poważny: wczesne ostrzeżenie
    reports = [ReportState(R.EARLY_WARNING, submitted_at=_t("2026-11-06 15:00"))]

    # wyciek danych strategicznych, żądanie okupu → nowe informacje = uzupełnienie
    can_submit(R.SUPPLEMENT, S.OBSLUGA, entity_type=entity, is_serious=True, reports=reports)

    # ponowne wczesne ostrzeżenie jest niedozwolone – tylko uzupełnienie
    with pytest.raises(ReportRuleError):
        can_submit(R.EARLY_WARNING, S.OBSLUGA, entity_type=entity, is_serious=True, reports=reports)


def test_s2_wariant_pozne_uznanie_za_powazny_terminy_od_pierwszego_wykrycia():
    """Gdyby incydent najpierw uznano za zwykły, a za poważny dopiero w poniedziałek."""
    entity = EntityType.KLUCZOWY
    detected = _t("2026-11-06 10:00")
    reclassified = _t("2026-11-09 12:00")  # 74 h po wykryciu

    validate_transition(S.SKLASYFIKOWANY, S.ANALIZA, TransitionRequest(comment="Wyciek danych"))
    validate_transition(S.ANALIZA, S.SKLASYFIKOWANY, TransitionRequest(has_classification=True))
    effects = transition_effects(
        entity, S.ANALIZA, S.SKLASYFIKOWANY, at=reclassified, is_serious_after=True, reports=[]
    )
    assert effects.activate == {R.EARLY_WARNING, R.NOTIFICATION}
    statuses = {
        d.report_type: deadline_status(d, as_of=reclassified)
        for d in initial_deadlines(entity, detected)
    }
    assert statuses == {
        R.EARLY_WARNING: DeadlineStatus.PRZEKROCZONY,
        R.NOTIFICATION: DeadlineStatus.PRZEKROCZONY,
    }


def test_s3_rekonesans_atak_na_plc_zastepstwo_i_dluga_obsluga():
    """SIEM wykrywa rekonesans zainfekowanego urządzenia; po 72 h – modyfikacja kodu PLC."""
    entity = EntityType.KLUCZOWY
    detected = _t("2026-11-10 09:00")  # wtorek – alarm SIEM (P3: od niego liczymy terminy)
    deadlines = initial_deadlines(entity, detected)

    # wczesne ostrzeżenie wypada 11.11 (Narodowe Święto Niepodległości) – bez przesunięcia
    assert _due(deadlines, R.EARLY_WARNING).due_at == _t("2026-11-11 09:00")
    assert _due(deadlines, R.NOTIFICATION).due_at == _t("2026-11-13 09:00")

    # po 72 h wykryto modyfikację PLC → incydent poważny, oba terminy już przekroczone
    plc_found = _t("2026-11-13 14:00")
    effects = transition_effects(
        entity, S.ANALIZA, S.SKLASYFIKOWANY, at=plc_found, is_serious_after=True, reports=[]
    )
    assert effects.activate == {R.EARLY_WARNING, R.NOTIFICATION}
    assert {deadline_status(d, as_of=plc_found) for d in deadlines} == {DeadlineStatus.PRZEKROCZONY}

    # raporty wysłane tego samego dnia – odnotowane jako przekazane po terminie
    sent = _t("2026-11-13 16:00")
    assert (
        deadline_status(_due(deadlines, R.NOTIFICATION), as_of=sent, submitted_at=sent)
        is DeadlineStatus.PRZEKAZANY_PO_TERMINIE
    )
    reports = [
        ReportState(R.EARLY_WARNING, submitted_at=sent),
        ReportState(R.NOTIFICATION, submitted_at=sent),
    ]

    # P4: prowadzący choruje, Kierownik przypisuje zastępcę → uzupełnienie dla CSIRT
    assert contact_change_requires_supplement(reports) is True

    # obsługa > miesiąc: sprawozdanie z postępu, a końcowe miesiąc od zakończenia obsługi
    closed = _t("2026-12-20 12:00")
    after = {
        d.report_type: d.due_at
        for d in reports_after_notification(
            entity, notification_submitted_at=sent, handling_closed_at=closed
        )
    }
    assert after == {
        R.PROGRESS: _t("2026-12-13 23:59:59.999999"),
        R.FINAL: _t("2027-01-20 23:59:59.999999"),
    }
    assert after[R.PROGRESS].astimezone(WARSAW).date().isoformat() == "2026-12-13"
