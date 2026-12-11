"""Podział raportów na zakładce Raporty i czas do terminu (I18). Bez bazy danych."""

from datetime import UTC, datetime, timedelta

import pytest

from app.models import Incident, Report
from app.services.deadlines import Deadline, ReportType
from app.services.incident_workflow import IncidentStatus as S
from app.services.register import ReportDeadline, report_groups, time_left

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
R = ReportType


def _item(report_type, *, sent=None, skipped=False):
    report = Report(report_type=report_type, submitted_at=sent, not_applicable=skipped)
    deadline = Deadline(report_type, NOW, NOW + timedelta(days=30), "test")
    return ReportDeadline(report, report_type.value, deadline, None)


def _items():
    return [
        _item(R.NOTIFICATION, sent=NOW - timedelta(hours=1)),
        _item(R.EARLY_WARNING, sent=NOW - timedelta(hours=5)),
        _item(R.FINAL),
        _item(R.PROGRESS),
        _item(R.SUPPLEMENT, skipped=True),
    ]


def test_obsluga_trwa_koncowe_i_postep_jako_jedna_pozycja():
    groups = report_groups(Incident(status=S.OBSLUGA), _items())
    (card,) = groups.pending
    assert card.item.report.report_type is R.FINAL
    assert card.alternative.report.report_type is R.PROGRESS
    assert [i.report.report_type for i in groups.sent] == [R.EARLY_WARNING, R.NOTIFICATION]
    assert [i.report.report_type for i in groups.not_applicable] == [R.SUPPLEMENT]


def test_po_zamknieciu_osobne_pozycje():
    # zamknięcie po terminie: z postępu (zaległe) i końcowe z nowym terminem – dwa obowiązki
    groups = report_groups(Incident(status=S.ZAMKNIETY), _items())
    assert [c.item.report.report_type for c in groups.pending] == [R.FINAL, R.PROGRESS]
    assert all(c.alternative is None for c in groups.pending)


@pytest.mark.parametrize(
    ("delta", "text"),
    [
        (timedelta(days=3, hours=2), "zostało 3 dni 2 godz."),
        (timedelta(days=1, hours=23, minutes=59), "zostało 1 dzień 23 godz."),
        (timedelta(days=2), "zostało 2 dni"),
        (timedelta(days=8, hours=5), "zostało 8 dni"),  # przy dłuższych samymi dniami
        (timedelta(hours=5, minutes=59), "zostało 5 godz."),
        (timedelta(seconds=20), "zostało 1 min"),
        (-timedelta(days=2), "minął 2 dni temu"),
    ],
)
def test_czas_do_terminu(delta, text):
    assert time_left(NOW + delta, NOW) == text
