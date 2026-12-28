"""Reguły raportów przy obsłudze incydentu (moduł 2b).

Łączy maszynę stanów (incident_workflow) z raportami (deadlines):
- kiedy wolno oznaczyć raport jako przekazany (`can_submit`),
- co zmiana statusu robi z raportami (`transition_effects`),
- kiedy zmiana osoby kontaktowej wymaga uzupełnienia (`contact_change_requires_supplement`).

Źródła: docs/PLAN.md sekcja 4.1 oraz decyzje autora P1–P4 (29.11.2026). Czysta logika – zapis
w bazie (raporty „nie dotyczy”, data zamknięcia) wykona warstwa danych na podstawie wyniku.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.services.deadlines import EntityType, ReportType, initial_deadlines, to_utc
from app.services.incident_workflow import IncidentStatus

CSIRT_NOTICES = {ReportType.EARLY_WARNING, ReportType.NOTIFICATION}  # wymagają incydentu poważnego
_REPORTS_AFTER_NOTIFICATION = {ReportType.FINAL, ReportType.PROGRESS, ReportType.INTERIM}
_CLASSIFIED = {IncidentStatus.SKLASYFIKOWANY, IncidentStatus.OBSLUGA, IncidentStatus.ZAMKNIETY}
# art. 12c – podmiot ważny publiczny przekazuje tylko zgłoszenie (i jego uzupełnienia)
_NOT_FOR_PUBLIC_ENTITY = {
    ReportType.EARLY_WARNING,
    ReportType.INTERIM,
    ReportType.PROGRESS,
    ReportType.FINAL,
}


@dataclass(frozen=True)
class ReportState:
    """Stan raportu danego incydentu."""

    report_type: ReportType
    submitted_at: datetime | None = None
    not_applicable: bool = False

    @property
    def submitted(self) -> bool:
        return self.submitted_at is not None


@dataclass(frozen=True)
class TransitionEffects:
    """Co trzeba zrobić z raportami po zmianie statusu."""

    activate: set[ReportType] = field(default_factory=set)  # raporty, które stają się wymagane
    mark_not_applicable: set[ReportType] = field(default_factory=set)  # niewysłane → nie dotyczy
    supplement_required: bool = False  # CSIRT trzeba poinformować uzupełnieniem
    closed_at: datetime | None = None  # moment zakończenia obsługi (T_zak)


class ReportRuleError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _state(reports: list[ReportState], report_type: ReportType) -> ReportState | None:
    return next((r for r in reports if r.report_type is report_type), None)


def _any_notice_submitted(reports: list[ReportState]) -> bool:
    return any(r.submitted for r in reports if r.report_type in CSIRT_NOTICES)


def can_submit(
    report_type: ReportType,
    status: IncidentStatus,
    *,
    entity_type: EntityType,
    is_serious: bool | None,
    reports: list[ReportState],
) -> None:
    """Czy raport można teraz oznaczyć jako przekazany; w razie braków – ReportRuleError."""
    state = _state(reports, report_type)
    problems: list[str] = []

    if report_type is ReportType.UODO:  # tor RODO – niezależny od statusu i klasyfikacji UKSC
        if state is not None and state.not_applicable:
            raise ReportRuleError(
                ["Zgłoszenie do Prezesa UODO nie jest wymagane – zmień ocenę naruszenia"]
            )
        if state is not None and state.submitted:
            raise ReportRuleError(
                [
                    "Zgłoszenie do Prezesa UODO zostało już przekazane – dalsze informacje "
                    "przekazuje się sukcesywnie (art. 33 ust. 4 RODO)"
                ]
            )
        return

    if report_type is ReportType.SUPPLEMENT:
        if not _any_notice_submitted(reports):
            raise ReportRuleError(
                [
                    "Uzupełnienie dotyczy przekazanego wcześniej wczesnego ostrzeżenia lub "
                    "zgłoszenia (art. 12 ust. 5 i 7 UKSC)"
                ]
            )
        return

    if status is IncidentStatus.ODRZUCONY:
        raise ReportRuleError(["Incydent odrzucony – do CSIRT można przekazać tylko uzupełnienie"])
    if entity_type is EntityType.WAZNY_PUBLICZNY and report_type in _NOT_FOR_PUBLIC_ENTITY:
        raise ReportRuleError(
            [
                "Podmiot ważny publiczny nie przekazuje tego raportu – tylko zgłoszenie "
                "(art. 12c UKSC)"
            ]
        )
    if state is not None and state.not_applicable:
        raise ReportRuleError(["Ten raport nie jest wymagany (nie dotyczy)"])
    if state is not None and state.submitted:
        raise ReportRuleError(
            ["Ten raport został już przekazany – nowe informacje przekaż jako uzupełnienie"]
        )

    if report_type in CSIRT_NOTICES and not (is_serious and status in _CLASSIFIED):
        # P2: wczesne ostrzeżenie dopiero po klasyfikacji jako poważny
        problems.append(
            "Wczesne ostrzeżenie i zgłoszenie dotyczą incydentu poważnego – najpierw sklasyfikuj "
            "incydent jako poważny (art. 11 ust. 1 pkt 4 i 4a UKSC)"
        )
    if report_type in _REPORTS_AFTER_NOTIFICATION:
        notification = _state(reports, ReportType.NOTIFICATION)
        if notification is None or not notification.submitted:
            problems.append(
                "Sprawozdania przekazuje się po zgłoszeniu incydentu "
                "(art. 11 ust. 1 pkt 4a–4c UKSC)"
            )
    if report_type is ReportType.FINAL and status is not IncidentStatus.ZAMKNIETY:
        # art. 12b – gdy obsługa trwa w terminie końcowego, idzie sprawozdanie z postępu
        problems.append(
            "Sprawozdanie końcowe przekazuje się po zakończeniu obsługi – najpierw zamknij "
            "incydent; jeśli obsługa trwa w terminie końcowego, przekaż sprawozdanie z postępu "
            "(art. 12b UKSC)"
        )
    if problems:
        raise ReportRuleError(problems)


def transition_effects(
    entity_type: EntityType | None,
    current: IncidentStatus,
    target: IncidentStatus,
    *,
    at: datetime,
    is_serious_after: bool | None,
    reports: list[ReportState],
) -> TransitionEffects:
    """Skutki dozwolonego przejścia (sprawdzonego wcześniej przez validate_transition).

    - klasyfikacja jako poważny → wymagane raporty wg typu podmiotu (w tym przywrócenie
      raportów oznaczonych wcześniej „nie dotyczy”); terminy i tak liczy się od wykrycia,
    - klasyfikacja jako niepoważny albo odrzucenie → niewysłane raporty „nie dotyczy”,
      a jeśli coś już poszło do CSIRT – wymagane uzupełnienie,
    - zamknięcie → data zakończenia obsługi; obowiązki raportowe zostają (scenariusz S1).
    """
    at = to_utc(at, "Moment przejścia")
    # `current` nie wpływa dziś na wynik (skutki zależą od statusu docelowego) – parametr zostaje,
    # żeby wywołanie zawsze opisywało całe przejście „skąd → dokąd”.

    def _drop_unsent() -> TransitionEffects:
        return TransitionEffects(
            mark_not_applicable={  # zgłoszenie do UODO (RODO) nie zależy od statusu UKSC
                r.report_type
                for r in reports
                if not r.submitted and not r.not_applicable and r.report_type is not ReportType.UODO
            },
            supplement_required=_any_notice_submitted(reports),
        )

    if target is IncidentStatus.ZAMKNIETY:
        return TransitionEffects(closed_at=at)

    if target is IncidentStatus.ODRZUCONY:
        return _drop_unsent()

    if target is IncidentStatus.SKLASYFIKOWANY:
        if not is_serious_after:
            return _drop_unsent()
        if entity_type is None:
            raise ValueError(
                "Uzupełnij typ podmiotu w profilu – bez niego nie da się ustalić raportów"
            )
        required = {d.report_type for d in initial_deadlines(entity_type, at)}
        already_active = {r.report_type for r in reports if r.submitted or not r.not_applicable}
        return TransitionEffects(activate=required - already_active)

    return TransitionEffects()


def contact_change_requires_supplement(reports: list[ReportState]) -> bool:
    """Zmiana osoby do wyjaśnień (art. 12 ust. 1 pkt 3) po przekazaniu raportu → uzupełnienie.

    Przed przekazaniem nowe dane trafią od razu do raportu, więc uzupełnienie nie jest potrzebne.
    """
    return _any_notice_submitted(reports)
