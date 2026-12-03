"""Maszyna stanów obsługi incydentu (FR-05, docs/PLAN.md sekcja 4.1).

Statusy odpowiadają etapom „obsługi incydentu” z art. 2 pkt 10 UKSC: wykrywanie
i rejestrowanie → analizowanie → klasyfikowanie → działania naprawcze → zamknięcie.

Czysta logika: sprawdza, czy przejście jest dozwolone i czy podano wymagane dane.
Skutki przejścia (np. data zamknięcia, raporty „nie dotyczy”) – moduł 2b.
"""

from dataclasses import dataclass
from enum import StrEnum


class IncidentStatus(StrEnum):
    ZAREJESTROWANY = "ZAREJESTROWANY"
    ANALIZA = "ANALIZA"
    SKLASYFIKOWANY = "SKLASYFIKOWANY"
    OBSLUGA = "OBSLUGA"
    ZAMKNIETY = "ZAMKNIETY"
    ODRZUCONY = "ODRZUCONY"  # fałszywy alarm – incydent zostaje w rejestrze

    @property
    def label(self) -> str:
        """Nazwa do wyświetlenia (wartość w bazie jest bez polskich znaków)."""
        return _LABELS[self]


_LABELS = {
    IncidentStatus.ZAREJESTROWANY: "Zarejestrowany",
    IncidentStatus.ANALIZA: "Analiza",
    IncidentStatus.SKLASYFIKOWANY: "Sklasyfikowany",
    IncidentStatus.OBSLUGA: "Obsługa",
    IncidentStatus.ZAMKNIETY: "Zamknięty",
    IncidentStatus.ODRZUCONY: "Odrzucony (fałszywy alarm)",
}


class TransitionKind(StrEnum):
    FORWARD = "FORWARD"  # kolejny etap obsługi
    BACKWARD = "BACKWARD"  # cofnięcie – wymaga komentarza
    REJECT = "REJECT"  # fałszywy alarm – wymaga uzasadnienia


@dataclass(frozen=True)
class TransitionRequest:
    """Dane podane przez użytkownika przy zmianie statusu."""

    comment: str | None = None
    has_classification: bool = False  # czy zapisano ocenę klasyfikacji
    lessons_learned: str | None = None  # wnioski po incydencie
    rejection_reason: str | None = None
    has_submitted_reports: bool = False  # czy jakiś raport poszedł już do CSIRT
    csirt_notice: str | None = None  # informacja przekazana CSIRT przy odrzuceniu


class TransitionError(ValueError):
    """Przejście niedozwolone albo brakuje wymaganych danych – lista wszystkich problemów."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


S = IncidentStatus
_TRANSITIONS: dict[tuple[IncidentStatus, IncidentStatus], TransitionKind] = {
    # ścieżka główna
    (S.ZAREJESTROWANY, S.ANALIZA): TransitionKind.FORWARD,
    (S.ANALIZA, S.SKLASYFIKOWANY): TransitionKind.FORWARD,
    (S.SKLASYFIKOWANY, S.OBSLUGA): TransitionKind.FORWARD,
    (S.OBSLUGA, S.ZAMKNIETY): TransitionKind.FORWARD,
    # cofnięcia – zawsze do ANALIZY
    (S.SKLASYFIKOWANY, S.ANALIZA): TransitionKind.BACKWARD,  # reklasyfikacja
    (S.OBSLUGA, S.ANALIZA): TransitionKind.BACKWARD,  # nowe informacje
    # fałszywy alarm – tylko przed rozpoczęciem działań naprawczych
    (S.ZAREJESTROWANY, S.ODRZUCONY): TransitionKind.REJECT,
    (S.ANALIZA, S.ODRZUCONY): TransitionKind.REJECT,
    (S.SKLASYFIKOWANY, S.ODRZUCONY): TransitionKind.REJECT,
}
# Celowo brak ZAMKNIETY → OBSLUGA: nawrót incydentu rejestruje się jako nowy incydent
# powiązany z poprzednim (docs/PLAN.md sekcja 4.1).
del S


def allowed_transitions(current: IncidentStatus) -> set[IncidentStatus]:
    """Statusy, do których można przejść z `current` (np. do przycisków w interfejsie)."""
    return {target for (source, target) in _TRANSITIONS if source is current}


def _missing(text: str | None) -> bool:
    return text is None or not text.strip()


def validate_transition(
    current: IncidentStatus, target: IncidentStatus, request: TransitionRequest
) -> TransitionKind:
    """Sprawdza przejście; zwraca jego rodzaj albo zgłasza TransitionError ze wszystkimi brakami."""
    kind = _TRANSITIONS.get((current, target))
    if kind is None:
        raise TransitionError([f"Przejście {current.label} → {target.label} jest niedozwolone"])

    problems: list[str] = []
    if kind is TransitionKind.BACKWARD and _missing(request.comment):
        problems.append("Cofnięcie statusu wymaga komentarza")
    if target is IncidentStatus.SKLASYFIKOWANY and not request.has_classification:
        problems.append("Brak zapisanej oceny klasyfikacji (art. 11 ust. 4 UKSC)")
    if target is IncidentStatus.ZAMKNIETY and _missing(request.lessons_learned):
        problems.append("Brak wniosków po incydencie (PN-EN ISO/IEC 27001 zał. A 5.27)")
    if kind is TransitionKind.REJECT:
        if _missing(request.rejection_reason):
            problems.append("Odrzucenie wymaga uzasadnienia")
        if request.has_submitted_reports and _missing(request.csirt_notice):
            problems.append(
                "Raport był już przekazany do CSIRT – odnotuj informację przekazaną CSIRT "
                "(uzupełnienie, art. 12 ust. 5 UKSC)"
            )

    if problems:
        raise TransitionError(problems)
    return kind
