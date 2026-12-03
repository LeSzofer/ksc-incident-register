"""Testy walidacji numerów identyfikacyjnych podmiotu (moduł 3a-1).

Wyłącznie numery fikcyjne: NIP 123-456-32-18 (wzorcowy numer testowy) i REGON-y
wygenerowane algorytmem sumy kontrolnej.
"""

import pytest

from app.services.identifiers import IdentifierError, normalize_krs, normalize_nip, normalize_regon

# --- NIP -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("raw", ["1234563218", "123-456-32-18", " 123 456 32 18 ", "PL1234563218"])
def test_nip_poprawny_w_roznych_zapisach(raw):
    assert normalize_nip(raw) == "1234563218"


def test_nip_z_bledna_suma_kontrolna():
    with pytest.raises(IdentifierError, match="suma kontrolna"):
        normalize_nip("1234563219")


def test_nip_z_reszta_10_jest_zawsze_bledny():
    # reszta z dzielenia przez 11 równa 10 oznacza, że taki NIP nie może istnieć
    with pytest.raises(IdentifierError, match="suma kontrolna"):
        normalize_nip("1234560020")


@pytest.mark.parametrize("raw", ["123456321", "12345632189", "12345A3218", ""])
def test_nip_zly_format(raw):
    with pytest.raises(IdentifierError, match="10 cyfr"):
        normalize_nip(raw)


# --- REGON ---------------------------------------------------------------------------------------


def test_regon_9_cyfr():
    assert normalize_regon("123-456-785") == "123456785"


def test_regon_14_cyfr():
    assert normalize_regon("12345678512347") == "12345678512347"


def test_regon_9_z_bledna_suma():
    with pytest.raises(IdentifierError, match="suma kontrolna"):
        normalize_regon("123456786")


def test_regon_14_z_bledna_suma():
    with pytest.raises(IdentifierError, match="suma kontrolna"):
        normalize_regon("12345678512348")


def test_regon_14_wymaga_poprawnego_regon_9_na_poczatku():
    # pierwsze 9 cyfr 14-cyfrowego REGON-u to REGON jednostki macierzystej
    with pytest.raises(IdentifierError, match="suma kontrolna"):
        normalize_regon("12345678612340")


@pytest.mark.parametrize("raw", ["12345678", "1234567851", "abcdefghi"])
def test_regon_zly_format(raw):
    with pytest.raises(IdentifierError, match="9 albo 14 cyfr"):
        normalize_regon(raw)


# --- KRS -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"), [("0000123456", "0000123456"), ("123456", "0000123456")]
)
def test_krs_uzupelniany_zerami_do_10_cyfr(raw, expected):
    assert normalize_krs(raw) == expected


@pytest.mark.parametrize("raw", ["12345678901", "12a456", "0", ""])
def test_krs_zly_format(raw):
    with pytest.raises(IdentifierError, match="KRS"):
        normalize_krs(raw)
