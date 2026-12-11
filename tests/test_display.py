"""Wartości na stronie: e-mail, telefon, opis dziennika zmian (ocena F22, F27). Dane fikcyjne."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.help_texts import HELP, HELP_NAMES
from app.services.display import display_email, display_phone, history_rows


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("600100200", "600 100 200"),
        ("+48600100200", "+48 600 100 200"),
        ("0048 600-100-200", "+48 600 100 200"),
        ("+48 22 000 00 01", "+48 22 000 00 01"),  # stacjonarny – podział zostaje
        ("(22) 000-00-01", "22 000 00 01"),
        ("+49 30 1234567", "+49 30 1234567"),
    ],
)
def test_telefon(raw, shown):
    assert display_phone(raw) == shown


def test_email_z_polska_domena():
    assert display_email("ewa@xn--przykad-rjb.pl") == "ewa@przykład.pl"
    assert display_email("jan@firma.pl") == "jan@firma.pl"
    assert display_email("") == ""


def test_kazda_ikonka_ma_nazwe_pola():
    assert HELP_NAMES.keys() == HELP.keys()  # opis dla czytnika: „Wyjaśnienie: …” (F42)


AT = datetime(2026, 12, 4, 9, tzinfo=UTC)
WHO = SimpleNamespace(first_name="Jan", last_name="Kowalski")


def _entry(action, table, changes, record_id=1, comment=None):
    return SimpleNamespace(
        action=action,
        table_name=table,
        record_id=record_id,
        changes=changes,
        at=AT,
        comment=comment,
    )


def test_historia_po_ludzku():
    log = [
        (_entry("UPDATE", "incident", {"owner_id": [None, 7]}), WHO),
        (
            _entry(
                "INSERT",
                "incident",
                {
                    "id": [None, 1],
                    "title": [None, "DDoS"],
                    "description": [None, None],
                    "not_applicable": [None, False],
                },
            ),
            WHO,
        ),
        (
            _entry(
                "UPDATE",
                "report",
                {"content": [{"duration": "1 h"}, {"duration": "2 h"}]},
                record_id=5,
            ),
            None,
        ),
        (_entry("UPDATE", "incident", {"created_at": ["a", "b"]}), WHO),  # same techniczne
    ]
    rows = history_rows(log, {5: "Wczesne ostrzeżenie"}, {7: "Ewa Nowak"})
    assert [r["changes"] for r in rows] == [
        ["opiekun: – → Ewa Nowak"],  # osoba, nie numer konta
        ["tytuł: DDoS"],  # przy utworzeniu bez pustych pól
        ["treść: Czas trwania"],  # które pole treści się zmieniło
    ]
    assert (
        rows[2]["what"] == "zmieniono raport „Wczesne ostrzeżenie”" and rows[2]["who"] == "system"
    )
