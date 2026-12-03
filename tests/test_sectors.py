"""Testy katalogu sektorów i podsektorów z załączników nr 1 i 2 do UKSC (moduł 3a-1)."""

import pytest

from app.services.sectors import SECTORS, Annex, sectors_for, validate_sector


def test_zalacznik_1_ma_wszystkie_sektory_kluczowe():
    assert [s.name for s in sectors_for(Annex.KLUCZOWE)] == [
        "Energia",
        "Transport",
        "Bankowość i infrastruktura rynków finansowych",
        "Ochrona zdrowia",
        "Zaopatrzenie w wodę pitną i jej dystrybucja",
        "Zbiorowe odprowadzanie ścieków",
        "Infrastruktura cyfrowa",
        "Zarządzanie usługami ICT",
        "Przestrzeń kosmiczna",
        "Podmioty publiczne",
    ]


def test_zalacznik_2_ma_wszystkie_sektory_wazne():
    assert [s.name for s in sectors_for(Annex.WAZNE)] == [
        "Usługi pocztowe",
        "Inwestycje energetyki jądrowej",
        "Gospodarowanie odpadami",
        "Produkcja, wytwarzanie i dystrybucja chemikaliów",
        "Produkcja, przetwarzanie i dystrybucja żywności",
        "Produkcja",
        "Dostawcy usług cyfrowych",
        "Badania naukowe",
        "Podmioty publiczne",
    ]


def test_energia_ma_siedem_podsektorow():
    (energia,) = [s for s in sectors_for(Annex.KLUCZOWE) if s.name == "Energia"]
    assert energia.subsectors == (
        "Wydobywanie kopalin",
        "Energia elektryczna",
        "Ciepło",
        "Ropa i paliwa",
        "Gaz",
        "Energetyka jądrowa",
        "Wodór",
    )


def test_energia_elektryczna_jest_poprawna():
    # EnergoSieć Testowa (OSD) – dane demonstracyjne
    validate_sector(Annex.KLUCZOWE, "Energia", "Energia elektryczna")


def test_sektor_bez_podsektorow():
    validate_sector(Annex.KLUCZOWE, "Zarządzanie usługami ICT", None)
    with pytest.raises(ValueError, match="nie ma podsektorów"):
        validate_sector(Annex.KLUCZOWE, "Zarządzanie usługami ICT", "Chmura")


def test_sektor_z_podsektorami_wymaga_podsektora():
    with pytest.raises(ValueError, match="wybierz podsektor"):
        validate_sector(Annex.KLUCZOWE, "Transport", None)


def test_podsektor_z_innego_sektora_jest_odrzucany():
    with pytest.raises(ValueError, match="nie należy"):
        validate_sector(Annex.KLUCZOWE, "Transport", "Gaz")


def test_sektor_z_niewlasciwego_zalacznika_jest_odrzucany():
    # Usługi pocztowe są w załączniku nr 2, nie nr 1
    with pytest.raises(ValueError, match="załączniku nr 1"):
        validate_sector(Annex.KLUCZOWE, "Usługi pocztowe", None)


def test_podmioty_publiczne_sa_w_obu_zalacznikach():
    validate_sector(Annex.KLUCZOWE, "Podmioty publiczne", None)
    validate_sector(Annex.WAZNE, "Podmioty publiczne", None)


def test_nazwy_sa_unikalne_w_zalaczniku_i_maja_podstawe_prawna():
    for annex in Annex:
        names = [s.name for s in sectors_for(annex)]
        assert len(names) == len(set(names))
    assert all(s.legal_basis.startswith("załącznik nr ") for s in SECTORS)
