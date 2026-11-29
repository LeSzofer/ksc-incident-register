"""Silnik terminów zgłoszeń incydentu poważnego (UKSC art. 11 ust. 1 pkt 4–4c).

Czysta logika – bez bazy danych i HTTP, żeby dało się ją w pełni przetestować.

Zasady (docs/PLAN.md sekcja 3, decyzje autora z 29.11.2026):
- terminy 24 h i 72 h liczone są w rzeczywistych godzinach od momentu wykrycia
  (Kodeks cywilny nie reguluje terminów godzinowych); weekend i święta nic nie zmieniają,
- obliczenia odbywają się w UTC, a czas polski służy tylko do wpisywania i wyświetlania,
- art. 115 KC (przesunięcie końca terminu z soboty/święta) nie jest stosowany.

Porcja 1a: wczesne ostrzeżenie i zgłoszenie. Sprawozdania – porcja 1b.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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


@dataclass(frozen=True)
class Deadline:
    report_type: ReportType
    due_at: datetime  # zawsze w UTC
    legal_basis: str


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


def initial_deadlines(entity_type: EntityType, detected_at: datetime) -> list[Deadline]:
    """Terminy liczone od wykrycia incydentu poważnego (wczesne ostrzeżenie, zgłoszenie)."""
    if detected_at.tzinfo is None:
        raise ValueError("Moment wykrycia podano bez strefy czasowej (użyj local_to_utc)")

    detected_utc = detected_at.astimezone(UTC)
    return [
        Deadline(report_type, detected_utc + timedelta(hours=hours), basis)
        for report_type, hours, basis in _RULES[entity_type]
    ]
