"""Sektory i podsektory z załączników nr 1 i 2 do UKSC (moduł 3a-1).

Źródło: tekst ujednolicony UKSC (Kancelaria Sejmu, stan na 9.11.2026), załącznik nr 1
„Sektory kluczowe” i załącznik nr 2 „Sektory ważne” – kolumny I (sektor) i II (podsektor).
Kolumnę III (rodzaj podmiotu) Kierownik wpisuje w profilu podmiotu jako tekst, bo jej
pozycje są długie i odsyłają do innych ustaw.

Przynależność do załącznika ma znaczenie prawne (art. 5 ust. 1–2 UKSC): duży podmiot
z załącznika nr 1 jest kluczowy, a z załącznika nr 2 – ważny.
"""

from dataclasses import dataclass
from enum import IntEnum


class Annex(IntEnum):
    KLUCZOWE = 1  # załącznik nr 1 – sektory kluczowe
    WAZNE = 2  # załącznik nr 2 – sektory ważne


@dataclass(frozen=True)
class Sector:
    annex: Annex
    name: str
    subsectors: tuple[str, ...] = ()

    @property
    def legal_basis(self) -> str:
        return f"załącznik nr {int(self.annex)} do UKSC"


_K = Annex.KLUCZOWE
_W = Annex.WAZNE

SECTORS: tuple[Sector, ...] = (
    # --- załącznik nr 1 – sektory kluczowe ---
    Sector(
        _K,
        "Energia",
        (
            "Wydobywanie kopalin",
            "Energia elektryczna",
            "Ciepło",
            "Ropa i paliwa",
            "Gaz",
            "Energetyka jądrowa",
            "Wodór",
        ),
    ),
    Sector(
        _K,
        "Transport",
        ("Transport lotniczy", "Transport kolejowy", "Transport wodny", "Transport drogowy"),
    ),
    Sector(_K, "Bankowość i infrastruktura rynków finansowych"),
    Sector(
        _K,
        "Ochrona zdrowia",
        (
            "Udzielanie świadczeń zdrowotnych i zdrowie publiczne",
            "Produkcja i dystrybucja substancji czynnych, produktów leczniczych "
            "i wyrobów medycznych",
        ),
    ),
    Sector(_K, "Zaopatrzenie w wodę pitną i jej dystrybucja"),
    Sector(_K, "Zbiorowe odprowadzanie ścieków"),
    Sector(
        _K,
        "Infrastruktura cyfrowa",
        (
            "Infrastruktura cyfrowa z wyłączeniem komunikacji elektronicznej",
            "Komunikacja elektroniczna",
        ),
    ),
    Sector(_K, "Zarządzanie usługami ICT"),
    Sector(_K, "Przestrzeń kosmiczna"),
    Sector(_K, "Podmioty publiczne"),
    # --- załącznik nr 2 – sektory ważne ---
    Sector(_W, "Usługi pocztowe"),
    Sector(_W, "Inwestycje energetyki jądrowej"),
    Sector(
        _W,
        "Gospodarowanie odpadami",
        (
            "Zbieranie odpadów",
            "Transport odpadów",
            "Przetwarzanie odpadów, w tym sortowanie, wraz z nadzorem nad wymienionymi "
            "działaniami, a także późniejsze postępowanie z miejscami unieszkodliwiania odpadów",
            "Działania wykonywane w charakterze sprzedawcy odpadów lub pośrednika "
            "w obrocie odpadami",
        ),
    ),
    Sector(_W, "Produkcja, wytwarzanie i dystrybucja chemikaliów"),
    Sector(_W, "Produkcja, przetwarzanie i dystrybucja żywności"),
    Sector(
        _W,
        "Produkcja",
        (
            "Produkcja wyrobów medycznych i wyrobów medycznych do diagnostyki in vitro",
            "Produkcja komputerów, wyrobów elektronicznych i optycznych",
            "Produkcja urządzeń elektrycznych",
            "Produkcja maszyn i urządzeń, gdzie indziej niesklasyfikowana",
            "Produkcja pojazdów samochodowych, przyczep i naczep",
            "Produkcja pozostałego sprzętu transportowego",
        ),
    ),
    Sector(_W, "Dostawcy usług cyfrowych"),
    Sector(_W, "Badania naukowe"),
    Sector(_W, "Podmioty publiczne"),
)


def sectors_for(annex: Annex) -> list[Sector]:
    """Sektory z danego załącznika – w kolejności z ustawy (do listy wyboru w formularzu)."""
    return [s for s in SECTORS if s.annex is annex]


def validate_sector(annex: Annex, sector_name: str, subsector: str | None) -> Sector:
    """Sprawdza, czy sektor jest w danym załączniku i czy podsektor do niego należy."""
    sector = next((s for s in sectors_for(annex) if s.name == sector_name), None)
    if sector is None:
        raise ValueError(f"Sektora „{sector_name}” nie ma w załączniku nr {int(annex)} do UKSC")
    if not sector.subsectors:
        if subsector:
            raise ValueError(f"Sektor „{sector_name}” nie ma podsektorów")
        return sector
    if not subsector:
        raise ValueError(f"Sektor „{sector_name}” ma podsektory – wybierz podsektor")
    if subsector not in sector.subsectors:
        raise ValueError(f"Podsektor „{subsector}” nie należy do sektora „{sector_name}”")
    return sector
