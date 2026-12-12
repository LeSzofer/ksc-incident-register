"""Przypomnienie, gdzie szukać progów uznania incydentu za poważny – wg sektora."""

from app.services.thresholds import thresholds_pointer


def test_akt_wg_sektora():
    assert thresholds_pointer("Energia").kind == "covered"  # rozporządzenie z 2018 r.
    assert thresholds_pointer("Gospodarowanie odpadami").kind == "none"  # sektor z 2026 r.
    assert thresholds_pointer("Dostawcy usług cyfrowych").eu_note  # progi Komisji
    assert not thresholds_pointer("Energia").eu_note
    assert thresholds_pointer(None).kind == "unknown"
