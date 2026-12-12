"""Przypomnienie, gdzie szukać progów uznania incydentu za poważny (decyzja autora 12.12).

Bez ściągi z wartościami – progi zna i stosuje zespół; aplikacja wskazuje tylko akt właściwy
dla sektora z „Danych o firmie”:
- art. 11 ust. 4 UKSC – progi określa Rada Ministrów w rozporządzeniu (z wyłączeniem podmiotów,
  dla których progi określiła Komisja Europejska w akcie wykonawczym do art. 23 ust. 11
  dyrektywy 2022/2555);
- do wydania nowego rozporządzenia obowiązuje rozporządzenie Rady Ministrów z dnia 31 października
  2018 r. (Dz. U. poz. 2180) – art. 32 pkt 1 ustawy z dnia 23 stycznia 2026 r. (Dz. U. poz. 252),
  nie dłużej niż 12 miesięcy od jej wejścia w życie; obejmuje sektory dawnego załącznika nr 1.
"""

from dataclasses import dataclass

# sektory dawnego załącznika nr 1 – w załączniku do rozporządzenia z 2018 r. (nazwy jak w UKSC)
COVERED_2018 = {
    "Energia",
    "Transport",
    "Bankowość i infrastruktura rynków finansowych",
    "Ochrona zdrowia",
    "Zaopatrzenie w wodę pitną i jej dystrybucja",
    "Infrastruktura cyfrowa",
}
# art. 11 ust. 4 UKSC: bez progów krajowych dla podmiotów, którym progi określiła Komisja
DIGITAL = {"Infrastruktura cyfrowa", "Zarządzanie usługami ICT", "Dostawcy usług cyfrowych"}


@dataclass(frozen=True)
class Pointer:
    """Gdzie szukać progów dla sektora: covered (rozporządzenie z 2018 r.), none (brak aktu
    z progami do czasu nowego rozporządzenia), unknown (sektor nieuzupełniony)."""

    kind: str
    eu_note: bool = False


def thresholds_pointer(sector: str | None) -> Pointer:
    if not sector:
        return Pointer("unknown")
    return Pointer("covered" if sector in COVERED_2018 else "none", sector in DIGITAL)
