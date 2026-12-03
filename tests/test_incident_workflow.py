"""Testy maszyny stanów obsługi incydentu (moduł 2a).

Specyfikacja: docs/PLAN.md sekcja 4.1 (decyzje autora z 25.11.2026).
"""

import pytest

from app.services.incident_workflow import (
    IncidentStatus,
    TransitionError,
    TransitionKind,
    TransitionRequest,
    allowed_transitions,
    validate_transition,
)

S = IncidentStatus


def _ok(current, target, **kwargs) -> TransitionKind:
    return validate_transition(current, target, TransitionRequest(**kwargs))


def _errors(current, target, **kwargs) -> list[str]:
    with pytest.raises(TransitionError) as exc:
        _ok(current, target, **kwargs)
    return exc.value.problems


# --- Ścieżka główna ---------------------------------------------------------------------------


def test_sciezka_glowna_krok_po_kroku():
    assert _ok(S.ZAREJESTROWANY, S.ANALIZA) is TransitionKind.FORWARD
    assert _ok(S.ANALIZA, S.SKLASYFIKOWANY, has_classification=True) is TransitionKind.FORWARD
    assert _ok(S.SKLASYFIKOWANY, S.OBSLUGA) is TransitionKind.FORWARD
    assert _ok(S.OBSLUGA, S.ZAMKNIETY, lessons_learned="Segmentacja sieci OT") is (
        TransitionKind.FORWARD
    )


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.ZAREJESTROWANY, S.SKLASYFIKOWANY),
        (S.ZAREJESTROWANY, S.OBSLUGA),
        (S.ZAREJESTROWANY, S.ZAMKNIETY),
        (S.ANALIZA, S.OBSLUGA),
        (S.SKLASYFIKOWANY, S.ZAMKNIETY),
    ],
)
def test_nie_mozna_przeskoczyc_etapu(current, target):
    assert any("niedozwolone" in p for p in _errors(current, target))


def test_klasyfikacja_wymaga_zapisanej_oceny():
    assert _errors(S.ANALIZA, S.SKLASYFIKOWANY) == [
        "Brak zapisanej oceny klasyfikacji (art. 11 ust. 4 UKSC)"
    ]


@pytest.mark.parametrize("lessons", [None, "", "   "])
def test_zamkniecie_wymaga_wnioskow(lessons):
    problems = _errors(S.OBSLUGA, S.ZAMKNIETY, lessons_learned=lessons)
    assert problems == ["Brak wniosków po incydencie (PN-EN ISO/IEC 27001 zał. A 5.27)"]


# --- Cofnięcia --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("current", "target"), [(S.OBSLUGA, S.ANALIZA), (S.SKLASYFIKOWANY, S.ANALIZA)]
)
def test_cofniecie_z_komentarzem(current, target):
    kind = _ok(current, target, comment="Nowe informacje z logów SCADA")
    assert kind is TransitionKind.BACKWARD


@pytest.mark.parametrize(
    ("current", "target"), [(S.OBSLUGA, S.ANALIZA), (S.SKLASYFIKOWANY, S.ANALIZA)]
)
def test_cofniecie_bez_komentarza_jest_odrzucane(current, target):
    assert _errors(current, target, comment="  ") == ["Cofnięcie statusu wymaga komentarza"]


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (S.OBSLUGA, S.SKLASYFIKOWANY),  # cofnięcie tylko do ANALIZY
        (S.ANALIZA, S.ZAREJESTROWANY),
        (S.ZAMKNIETY, S.OBSLUGA),  # nawrót = nowy incydent z powiązaniem
    ],
)
def test_niedozwolone_cofniecia(current, target):
    assert any("niedozwolone" in p for p in _errors(current, target, comment="powód"))


# --- Fałszywy alarm (ODRZUCONY) ---------------------------------------------------------------


@pytest.mark.parametrize("current", [S.ZAREJESTROWANY, S.ANALIZA, S.SKLASYFIKOWANY])
def test_odrzucenie_z_uzasadnieniem(current):
    kind = _ok(current, S.ODRZUCONY, rejection_reason="Alarm wywołany testem UPS")
    assert kind is TransitionKind.REJECT


def test_odrzucenie_bez_uzasadnienia():
    assert _errors(S.ANALIZA, S.ODRZUCONY) == ["Odrzucenie wymaga uzasadnienia"]


def test_odrzucenie_w_trakcie_obslugi_niedozwolone():
    assert any(
        "niedozwolone" in p for p in _errors(S.OBSLUGA, S.ODRZUCONY, rejection_reason="pomyłka")
    )


def test_odrzucenie_po_przekazaniu_raportu_wymaga_informacji_dla_csirt():
    problems = _errors(
        S.SKLASYFIKOWANY, S.ODRZUCONY, rejection_reason="pomyłka", has_submitted_reports=True
    )
    assert problems == [
        "Raport był już przekazany do CSIRT – odnotuj informację przekazaną CSIRT "
        "(uzupełnienie, art. 12 ust. 5 UKSC)"
    ]


def test_odrzucenie_po_przekazaniu_raportu_z_informacja_dla_csirt():
    kind = _ok(
        S.SKLASYFIKOWANY,
        S.ODRZUCONY,
        rejection_reason="pomyłka",
        has_submitted_reports=True,
        csirt_notice="Uzupełnienie nr 2: zdarzenie okazało się testem",
    )
    assert kind is TransitionKind.REJECT


# --- Statusy końcowe i ogólne -----------------------------------------------------------------


@pytest.mark.parametrize("terminal", [S.ZAMKNIETY, S.ODRZUCONY])
def test_status_koncowy_nie_ma_przejsc(terminal):
    assert allowed_transitions(terminal) == set()


def test_mapa_dozwolonych_przejsc():
    assert {s: allowed_transitions(s) for s in S} == {
        S.ZAREJESTROWANY: {S.ANALIZA, S.ODRZUCONY},
        S.ANALIZA: {S.SKLASYFIKOWANY, S.ODRZUCONY},
        S.SKLASYFIKOWANY: {S.OBSLUGA, S.ANALIZA, S.ODRZUCONY},
        S.OBSLUGA: {S.ZAMKNIETY, S.ANALIZA},
        S.ZAMKNIETY: set(),
        S.ODRZUCONY: set(),
    }


def test_ten_sam_status_to_nie_przejscie():
    assert any("niedozwolone" in p for p in _errors(S.ANALIZA, S.ANALIZA))


def test_wszystkie_braki_zgloszone_naraz():
    problems = _errors(S.SKLASYFIKOWANY, S.ODRZUCONY, has_submitted_reports=True)
    assert len(problems) == 2  # brak uzasadnienia i brak informacji dla CSIRT


def test_kazdy_status_ma_polska_nazwe():
    assert S.OBSLUGA.label == "Obsługa"
    assert S.ZAMKNIETY.label == "Zamknięty"
    assert all(s.label for s in S)
