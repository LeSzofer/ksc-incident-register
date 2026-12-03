"""Walidacja numerów identyfikacyjnych podmiotu: NIP, REGON, KRS (moduł 3a-1).

Numery trafiają do raportów dla CSIRT (art. 12 ust. 1 pkt 1 UKSC – „numer z właściwego
rejestru”) i do profilu podmiotu wg wykazu (art. 7 ust. 2 pkt 6–7 UKSC). Literówka
w numerze w raporcie urzędowym to realny błąd, dlatego NIP i REGON są sprawdzane
algorytmem sumy kontrolnej, a nie tylko długością.

Funkcje zwracają numer w postaci znormalizowanej (same cyfry) albo zgłaszają IdentifierError.
"""

import re

_SEPARATORS = re.compile(r"[\s-]")

_NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
_REGON9_WEIGHTS = (8, 9, 2, 3, 4, 5, 6, 7)
_REGON14_WEIGHTS = (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)


class IdentifierError(ValueError):
    """Numer identyfikacyjny ma zły format albo złą sumę kontrolną."""


def _digits(raw: str) -> str:
    return _SEPARATORS.sub("", raw or "")


def _weighted_mod11(digits: str, weights: tuple[int, ...]) -> int:
    return sum(int(d) * w for d, w in zip(digits, weights, strict=False)) % 11


def normalize_nip(raw: str) -> str:
    """NIP: 10 cyfr, ostatnia to suma kontrolna (wagi 6-5-7-2-3-4-5-6-7, modulo 11).

    Dopuszcza zapis z myślnikami, spacjami i prefiksem „PL” (NIP UE).
    """
    value = _digits(raw)
    if value.upper().startswith("PL"):
        value = value[2:]
    if not re.fullmatch(r"\d{10}", value):
        raise IdentifierError("NIP musi mieć 10 cyfr")
    checksum = _weighted_mod11(value, _NIP_WEIGHTS)
    if checksum == 10 or checksum != int(value[9]):
        raise IdentifierError("NIP: błędna suma kontrolna – sprawdź, czy nie ma literówki")
    return value


def _regon9_valid(value: str) -> bool:
    checksum = _weighted_mod11(value, _REGON9_WEIGHTS) % 10  # reszta 10 → 0
    return checksum == int(value[8])


def normalize_regon(raw: str) -> str:
    """REGON: 9 cyfr (jednostka) albo 14 cyfr (jednostka lokalna); obie wersje z sumą kontrolną.

    W 14-cyfrowym REGON-ie pierwsze 9 cyfr to REGON jednostki macierzystej – też musi być poprawny.
    """
    value = _digits(raw)
    if not re.fullmatch(r"\d{9}|\d{14}", value):
        raise IdentifierError("REGON musi mieć 9 albo 14 cyfr")
    valid = _regon9_valid(value[:9])
    if len(value) == 14:
        valid = valid and _weighted_mod11(value, _REGON14_WEIGHTS) % 10 == int(value[13])
    if not valid:
        raise IdentifierError("REGON: błędna suma kontrolna – sprawdź, czy nie ma literówki")
    return value


def normalize_krs(raw: str) -> str:
    """Numer KRS: do 10 cyfr, zapisywany z zerami wiodącymi (np. 0000123456).

    KRS nie ma sumy kontrolnej – sprawdzamy tylko format.
    """
    value = _digits(raw)
    if not re.fullmatch(r"\d{1,10}", value) or int(value) == 0:
        raise IdentifierError("Numer KRS musi składać się z 1–10 cyfr (np. 0000123456)")
    return value.zfill(10)
