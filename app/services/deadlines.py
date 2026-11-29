"""Silnik terminów zgłoszeń incydentu poważnego (UKSC art. 11 ust. 1 pkt 4–4c).

Czysta logika – bez bazy danych i HTTP, żeby dało się ją w pełni przetestować.

Zasady (docs/PLAN.md sekcja 3, decyzje autora z 29.11.2026):
- terminy 24 h i 72 h liczone są w rzeczywistych godzinach od momentu wykrycia
  (Kodeks cywilny nie reguluje terminów godzinowych); weekend i święta nic nie zmieniają,
- termin „miesiąca od dnia” liczony jest wg art. 112 KC: kończy się z upływem dnia
  o tej samej dacie w kolejnym miesiącu, a gdy takiego dnia nie ma – ostatniego dnia miesiąca;
  dzień ustalany jest w czasie polskim,
- obliczenia odbywają się w UTC, a czas polski służy tylko do wpisywania i wyświetlania,
- art. 115 KC (przesunięcie końca terminu z soboty/święta) nie jest stosowany.

<<<<<<< Updated upstream
Porcja 1a: wczesne ostrzeżenie i zgłoszenie. Porcja 1b: sprawozdania.
=======
Porcja 1a: wczesne ostrzeżenie i zgłoszenie. Porcja 1b: sprawozdania. Porcja 1c: stan terminu.
>>>>>>> Stashed changes
"""

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")


class EntityType(StrEnum):
    """Typ podmiotu – decyduje o tym, które raporty i w jakim terminie są wymagane."""

    KLUCZOWY = "KLUCZOWY"
    WAZNY = "WAZNY"
    WAZNY_PUBLICZNY = "WAZNY_PUBLICZNY"
    DOSTAWCA_USLUG_ZAUFANIA = "DOSTAWCA_USLUG_ZAUFANIA"


class ReportType(StrEnum):
    EARLY_WARNING = "EARLY_WARNING"  # wczesne ostrzeżenie
    NOTIFICATION = "NOTIFICATION"  # zgłoszenie incydentu poważnego
    INTERIM = "INTERIM"  # sprawozdanie okresowe (na wniosek CSIRT)
    PROGRESS = "PROGRESS"  # sprawozdanie z postępu obsługi
    FINAL = "FINAL"  # sprawozdanie końcowe


@dataclass(frozen=True)
class Deadline:
    report_type: ReportType
<<<<<<< Updated upstream
    due_at: datetime  # zawsze w UTC
    legal_basis: str


=======
    starts_at: datetime  # początek biegu terminu (UTC) – potrzebny do progu „zbliżający się”
    due_at: datetime  # koniec terminu (UTC), włącznie
    legal_basis: str


class DeadlineStatus(StrEnum):
    W_TOKU = "W_TOKU"
    ZBLIZAJACY = "ZBLIZAJACY"  # zostało mniej niż 25% czasu
    PRZEKROCZONY = "PRZEKROCZONY"
    PRZEKAZANY = "PRZEKAZANY"
    PRZEKAZANY_PO_TERMINIE = "PRZEKAZANY_PO_TERMINIE"
    NIE_DOTYCZY = "NIE_DOTYCZY"


>>>>>>> Stashed changes
class NonexistentLocalTimeError(ValueError):
    """Godzina nie istnieje w czasie polskim (przestawienie zegarów na czas letni)."""


class AmbiguousLocalTimeError(ValueError):
    """Godzina występuje dwa razy (cofnięcie zegarów na czas zimowy) – trzeba wskazać, która."""


def local_to_utc(local: datetime, fold: int | None = None) -> datetime:
    """Zamienia czas polski wpisany przez użytkownika (bez strefy) na UTC.

    Python sam z siebie po cichu przesuwa nieistniejącą godzinę (np. 02:30 → 03:30)
    i bez ostrzeżenia wybiera jedną z dwóch godzin dwuznacznych. Przy terminach
    ustawowych to niedopuszczalne, więc oba przypadki są jawnie zgłaszane jako błąd.

    `fold` – tylko dla godziny dwuznacznej: 0 = pierwsza (czas letni), 1 = druga (czas zimowy).
    """
    if local.tzinfo is not None:
        raise ValueError("Oczekiwano czasu lokalnego bez strefy czasowej")

    earlier = local.replace(tzinfo=WARSAW, fold=0)
    later = local.replace(tzinfo=WARSAW, fold=1)

    round_trip = earlier.astimezone(UTC).astimezone(WARSAW).replace(tzinfo=None)
    if round_trip != local:
        raise NonexistentLocalTimeError(
            f"Godzina {local:%d.%m.%Y %H:%M} nie istnieje (zmiana czasu na letni)"
        )

    if earlier.utcoffset() != later.utcoffset():
        if fold is None:
            raise AmbiguousLocalTimeError(
                f"Godzina {local:%d.%m.%Y %H:%M} występuje dwa razy (zmiana czasu na zimowy)"
            )
        return (later if fold else earlier).astimezone(UTC)

    return earlier.astimezone(UTC)


# Terminy od momentu wykrycia: (raport, liczba godzin, podstawa prawna) dla typu podmiotu.
_STANDARD = (
    (ReportType.EARLY_WARNING, 24, "art. 11 ust. 1 pkt 4 UKSC"),
    (ReportType.NOTIFICATION, 72, "art. 11 ust. 1 pkt 4a UKSC"),
)
_RULES: dict[EntityType, tuple[tuple[ReportType, int, str], ...]] = {
    EntityType.KLUCZOWY: _STANDARD,
    EntityType.WAZNY: _STANDARD,
    # bez wczesnego ostrzeżenia – art. 12c
    EntityType.WAZNY_PUBLICZNY: (
        (ReportType.NOTIFICATION, 72, "art. 11 ust. 1 pkt 4a w zw. z art. 12c UKSC"),
    ),
    # zgłoszenie skrócone do 24 h – art. 11 ust. 1a
    EntityType.DOSTAWCA_USLUG_ZAUFANIA: (
        (ReportType.EARLY_WARNING, 24, "art. 11 ust. 1 pkt 4 UKSC"),
        (ReportType.NOTIFICATION, 24, "art. 11 ust. 1a UKSC"),
    ),
}


def _require_aware(value: datetime, name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{name} podano bez strefy czasowej (użyj local_to_utc)")
    return value.astimezone(UTC)


def initial_deadlines(entity_type: EntityType, detected_at: datetime) -> list[Deadline]:
    """Terminy liczone od wykrycia incydentu poważnego (wczesne ostrzeżenie, zgłoszenie)."""
    detected_utc = _require_aware(detected_at, "Moment wykrycia")
    return [
<<<<<<< Updated upstream
        Deadline(report_type, detected_utc + timedelta(hours=hours), basis)
=======
        Deadline(report_type, detected_utc, detected_utc + timedelta(hours=hours), basis)
>>>>>>> Stashed changes
        for report_type, hours, basis in _RULES[entity_type]
    ]


# --- Porcja 1b: sprawozdania ------------------------------------------------------------------

_END_OF_DAY = time(23, 59, 59)


def add_months(start: date, months: int) -> date:
    """Data o `months` miesięcy później wg art. 112 KC.

    Ten sam dzień miesiąca; gdy go nie ma (np. 30.02) – ostatni dzień miesiąca.
    """
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


def end_of_day(day: date) -> datetime:
    """Ostatnia chwila dnia w czasie polskim (23:59:59), zwrócona w UTC.

    Termin „kończy się z upływem dnia” (art. 112 KC), więc raport przekazany
    tego dnia o dowolnej godzinie jest w terminie.
    """
    return datetime.combine(day, _END_OF_DAY, tzinfo=WARSAW).astimezone(UTC)


def _one_month_after_day_of(moment_utc: datetime) -> datetime:
    """Koniec terminu „w ciągu miesiąca od dnia” danego zdarzenia (dzień wg czasu polskiego)."""
    return end_of_day(add_months(moment_utc.astimezone(WARSAW).date(), 1))


def reports_after_notification(
    entity_type: EntityType,
    notification_submitted_at: datetime,
    handling_closed_at: datetime | None = None,
    as_of: datetime | None = None,
) -> list[Deadline]:
    """Terminy sprawozdań po przekazaniu zgłoszenia (art. 11 ust. 1 pkt 4c, art. 12b).

    - `notification_submitted_at` – kiedy przekazano zgłoszenie z art. 11 ust. 1 pkt 4a,
    - `handling_closed_at` – kiedy zakończono obsługę incydentu (None = trwa),
    - `as_of` – „teraz”; potrzebne, gdy obsługa trwa, żeby wiedzieć, czy termin już minął
      (None = przyjmujemy, że jeszcze nie minął).

    Gdy obsługa zakończyła się w terminie (najpóźniej w ostatnim dniu) – tylko sprawozdanie
    końcowe. Gdy nie – w tym terminie sprawozdanie z postępu, a końcowe miesiąc od dnia
    zakończenia obsługi; dopóki obsługa trwa, terminu końcowego nie da się wyznaczyć.
    """
    if entity_type is EntityType.WAZNY_PUBLICZNY:
        return []  # art. 12c – bez sprawozdania z postępu i końcowego

    submitted = _require_aware(notification_submitted_at, "Moment przekazania zgłoszenia")
    closed = (
        _require_aware(handling_closed_at, "Moment zakończenia obsługi")
        if handling_closed_at
        else None
    )
    now = _require_aware(as_of, "Moment „teraz”") if as_of else None

    final_due = _one_month_after_day_of(submitted)

    handled_in_time = closed <= final_due if closed else (now is None or now <= final_due)
    if handled_in_time:
<<<<<<< Updated upstream
        return [Deadline(ReportType.FINAL, final_due, "art. 11 ust. 1 pkt 4c UKSC")]

    deadlines = [Deadline(ReportType.PROGRESS, final_due, "art. 12b ust. 1 UKSC")]
    if closed:
        deadlines.append(
            Deadline(ReportType.FINAL, _one_month_after_day_of(closed), "art. 12b ust. 2 UKSC")
=======
        return [Deadline(ReportType.FINAL, submitted, final_due, "art. 11 ust. 1 pkt 4c UKSC")]

    deadlines = [Deadline(ReportType.PROGRESS, submitted, final_due, "art. 12b ust. 1 UKSC")]
    if closed:
        deadlines.append(
            Deadline(
                ReportType.FINAL, closed, _one_month_after_day_of(closed), "art. 12b ust. 2 UKSC"
            )
>>>>>>> Stashed changes
        )
    return deadlines


<<<<<<< Updated upstream
def interim_report_deadline(entity_type: EntityType, requested_due_at: datetime) -> Deadline:
    """Sprawozdanie okresowe – termin podaje CSIRT we wniosku (art. 11 ust. 1 pkt 4b)."""
=======
def interim_report_deadline(
    entity_type: EntityType, *, requested_at: datetime, requested_due_at: datetime
) -> Deadline:
    """Sprawozdanie okresowe – termin podaje CSIRT we wniosku (art. 11 ust. 1 pkt 4b).

    `requested_at` – kiedy wpłynął wniosek CSIRT, `requested_due_at` – termin z wniosku.
    """
>>>>>>> Stashed changes
    if entity_type is EntityType.WAZNY_PUBLICZNY:
        raise ValueError(
            "Podmiot ważny publiczny nie przekazuje sprawozdania okresowego (art. 12c)"
        )
<<<<<<< Updated upstream
    due = _require_aware(requested_due_at, "Termin z wniosku CSIRT")
    return Deadline(ReportType.INTERIM, due, "art. 11 ust. 1 pkt 4b UKSC")
=======
    start = _require_aware(requested_at, "Moment wpływu wniosku CSIRT")
    due = _require_aware(requested_due_at, "Termin z wniosku CSIRT")
    return Deadline(ReportType.INTERIM, start, due, "art. 11 ust. 1 pkt 4b UKSC")


# --- Porcja 1c: stan terminu ------------------------------------------------------------------

APPROACHING_THRESHOLD = 0.25  # „zbliżający się”, gdy zostało mniej niż 25% czasu (PLAN.md sekcja 3)


def deadline_status(
    deadline: Deadline,
    as_of: datetime,
    submitted_at: datetime | None = None,
    not_applicable: bool = False,
) -> DeadlineStatus:
    """Stan terminu w chwili `as_of`.

    Kolejność reguł:
    1. `not_applicable` – raport przestał być wymagany (np. reklasyfikacja, fałszywy alarm),
    2. raport przekazany – w terminie albo po terminie (spóźnienie zostaje odnotowane),
    3. termin minął – przekroczony,
    4. zostało mniej niż 25% czasu – zbliżający się, w przeciwnym razie w toku.

    Termin jest liczony włącznie: przekazanie dokładnie w chwili `due_at` jest w terminie.
    """
    if not_applicable:
        return DeadlineStatus.NIE_DOTYCZY

    now = _require_aware(as_of, "Moment „teraz”")
    if submitted_at is not None:
        submitted = _require_aware(submitted_at, "Moment przekazania raportu")
        if submitted <= deadline.due_at:
            return DeadlineStatus.PRZEKAZANY
        return DeadlineStatus.PRZEKAZANY_PO_TERMINIE

    if now > deadline.due_at:
        return DeadlineStatus.PRZEKROCZONY

    remaining = deadline.due_at - now
    total = deadline.due_at - deadline.starts_at
    if remaining < total * APPROACHING_THRESHOLD:
        return DeadlineStatus.ZBLIZAJACY
    return DeadlineStatus.W_TOKU
>>>>>>> Stashed changes
