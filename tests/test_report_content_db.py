"""Treść wczesnego ostrzeżenia wg art. 12 ust. 1–2 UKSC (moduł 6b1). Dane fikcyjne."""

from datetime import timedelta

import pytest
from sqlalchemy import event, select

from app.models import Entity, Report
from app.services.deadlines import ReportType
from app.services.incidents import mark_submitted, update_incident
from app.services.report_content import EARLY_WARNING, missing_fields, save_content
from tests.test_register_db import DETECTED, _profile, _serious
from tests.web import NOW as VERIFIED_AT
from tests.web import csrf_of, login, make_user

SUBMIT_AT = DETECTED + timedelta(hours=3)


@pytest.fixture
def setup(db):
    """Profil z numerem z rejestru, zweryfikowany Pracownik, incydent poważny z wystąpieniem."""
    _profile(db)
    db.get(Entity, 1).registry_number = "KRS 0000123456"
    user = make_user(db, verified_at=VERIFIED_AT)
    incident = _serious(db)
    incident.occurred_at = DETECTED - timedelta(minutes=40)
    db.flush()
    report = db.scalars(
        select(Report).where(
            Report.incident_id == incident.id, Report.report_type == ReportType.EARLY_WARNING
        )
    ).one()
    return {"user": user, "incident": incident, "report": report}


def _full(user) -> dict[str, str]:
    return {
        "reporter": str(user.id),
        "contact": str(user.id),
        "duration": "trwa – 2 h 40 min do chwili zgłoszenia",
        "unlawful": "tak",
        "other_states": "nie",
    }


# --- pola wg ustawy -------------------------------------------------------------------------------


def test_pola_to_brzmienie_art_12_ust_1_i_2():
    bases = [f.basis for f in EARLY_WARNING]
    for pkt in range(1, 7):
        assert f"art. 12 ust. 1 pkt {pkt} UKSC" in bases
    assert "art. 12 ust. 2 UKSC" in bases
    labels = " ".join(f.label for f in EARLY_WARNING)
    assert "numer z właściwego rejestru" in labels
    assert "działaniem bezprawnym lub działaniem w złej wierze" in labels
    assert "innych państw członkowskich Unii Europejskiej" in labels


# --- zapis i kompletność --------------------------------------------------------------------------


def test_szkic_pokazuje_braki_a_pelny_jest_kompletny(db, setup):
    report, user = setup["report"], setup["user"]
    save_content(db, report, by=user, data={"duration": "1 h"})
    gaps = " ".join(missing_fields(report))
    assert "pkt 2" in gaps and "pkt 3" in gaps and "pkt 5" in gaps and "pkt 6" in gaps
    save_content(db, report, by=user, data=_full(user))
    assert missing_fields(report) == []
    assert report.content["entity"]["registry_number"] == "KRS 0000123456"
    assert report.content["reporter"]["phone"] == "+48 22 000 00 01"


def test_brak_numeru_z_rejestru_odsyla_do_danych_o_firmie(db, setup):
    db.get(Entity, 1).registry_number = None
    save_content(db, setup["report"], by=setup["user"], data=_full(setup["user"]))
    assert any("Dane o firmie" in m for m in missing_fields(setup["report"]))


def test_zapisany_szkic_sprawdzany_z_aktualnymi_danymi(db, setup):
    from app.services.report_content import current_content

    report, user = setup["report"], setup["user"]
    save_content(db, report, by=user, data=_full(user))
    db.get(Entity, 1).registry_number = None  # profil zmieniony po zapisie szkicu
    gaps = missing_fields(report, current_content(db, report))
    assert any("numer z właściwego rejestru" in m for m in gaps)


def test_tylko_osoba_zweryfikowana(db, setup):
    unverified = make_user(db, "niezweryfikowany")
    data = _full(setup["user"]) | {"reporter": str(unverified.id)}
    with pytest.raises(ValueError, match="zweryfikowaną"):
        save_content(db, setup["report"], by=setup["user"], data=data)


def test_inne_panstwa_wymagaja_listy(db, setup):
    report, user = setup["report"], setup["user"]
    save_content(db, report, by=user, data=_full(user) | {"other_states": "tak"})
    assert any("Których państw" in m for m in missing_fields(report))
    save_content(
        db,
        report,
        by=user,
        data=_full(user) | {"other_states": "tak", "other_states_list": "Litwa"},
    )
    assert missing_fields(report) == []
    save_content(db, report, by=user, data=_full(user) | {"other_states_list": "Litwa"})
    assert report.content["other_states_list"] is None  # „nie” czyści listę


def test_oznaczenie_tajemnicy_tylko_przy_polach_tekstowych(db, setup):
    report, user = setup["report"], setup["user"]
    data = _full(user) | {
        "secret_duration": "tak",
        "secret_unlawful": "tak",
        "support_request": "Prosimy o wsparcie",
        "secret_support_request": "tak",
    }
    save_content(db, report, by=user, data=data)
    assert report.content["secret"] == {"duration": True, "support_request": True}


def test_zla_odpowiedz_wyboru(db, setup):
    with pytest.raises(ValueError, match="Nieprawidłowa odpowiedź"):
        save_content(db, setup["report"], by=setup["user"], data={"unlawful": "może"})


# --- przekazanie: blokada niekompletnego, zamrożenie treści --------------------------------------


def test_niekompletny_nie_moze_byc_przekazany(db, setup):
    report, user = setup["report"], setup["user"]
    with pytest.raises(ValueError, match="Raport niekompletny"):
        mark_submitted(db, report, at=SUBMIT_AT, reference_number="EW-1", by=user)
    assert report.submitted_at is None


def test_kompletny_przekazany_jest_tylko_do_odczytu(db, setup):
    report, user = setup["report"], setup["user"]
    save_content(db, report, by=user, data=_full(user))
    db.get(Entity, 1).address = "ul. Nowa 2"  # zmiana po zapisie – do CSIRT idzie aktualny adres
    mark_submitted(db, report, at=SUBMIT_AT, reference_number="EW-1", by=user)
    assert report.submitted_at is not None
    assert report.content["entity"]["address"] == "ul. Nowa 2"
    with pytest.raises(ValueError, match="tylko do odczytu"):
        save_content(db, report, by=user, data=_full(user))


def test_operacja_systemowa_bez_sprawdzania_tresci(db, setup):
    mark_submitted(db, setup["report"], at=SUBMIT_AT, reference_number="DEMO")  # by=None – demo
    assert setup["report"].submitted_at is not None


# --- strona ---------------------------------------------------------------------------------------


def test_strona_raportu_zapis_i_odczyt(web, db, clock, setup):
    login(web)
    clock.now = SUBMIT_AT
    incident, report = setup["incident"], setup["report"]
    url = f"/incydenty/{incident.id}/raporty/{report.id}"
    page = web.get(url).text
    assert "Do oznaczenia „przekazany” brakuje" in page and "art. 12 ust. 1 pkt 5 UKSC" in page
    assert '<div class="notice" role="note">' in page  # przy wejściu bez alarmu
    # błąd z przeglądarki: niezapisany szkic pokazywał puste dane podmiotu i zgłaszał je jako braki
    assert "KRS 0000123456" in page and "uzupełnij w „Dane o firmie”" not in page
    tab = web.get(f"/incydenty/{incident.id}?zakladka=raporty").text
    assert "brakuje pól:" in tab
    response = web.post(
        url,
        data=_full(setup["user"]) | {"csrf_token": csrf_of(web.get(url)), "secret_duration": "tak"},
    )
    assert response.headers["location"].endswith("info=zapisano")
    assert "Raport kompletny" in web.get(url).text
    assert "treść kompletna" in web.get(f"/incydenty/{incident.id}?zakladka=raporty").text

    mark_submitted(db, report, at=SUBMIT_AT, reference_number="EW-1", by=setup["user"])
    page = web.get(url).text
    assert "treść tylko do odczytu" in page and "Zapisz treść" not in page
    assert "Oznaczone jako tajemnica prawnie chroniona" in page


def test_przekazany_pokazuje_momenty_wyslane_do_csirt(web, db, clock, setup):
    """Recenzja, pkt 1: zmiana wystąpienia w incydencie po przekazaniu nie zmienia raportu."""
    incident, report, user = setup["incident"], setup["report"], setup["user"]
    save_content(db, report, by=user, data=_full(user))
    mark_submitted(db, report, at=SUBMIT_AT, reference_number="EW-1", by=user)
    update_incident(
        db,
        incident,
        by=user,
        now=SUBMIT_AT,
        title=incident.title,
        description="",
        detected_at=incident.detected_at,
        occurred_at=DETECTED - timedelta(hours=5),
        owner_id=incident.owner_id,
    )
    login(web)
    clock.now = SUBMIT_AT
    page = web.get(f"/incydenty/{incident.id}/raporty/{report.id}").text
    shown = page.split("Moment wystąpienia</dt><dd>")[1][:16]
    assert shown == "04.12.2026 07:35"  # wysłano: 40 min przed wykryciem (08:15), nie 03:15


def test_zapis_i_przekazanie_blokuja_wiersz_raportu(web, db, db_engine, clock, setup):
    """Recenzja, pkt 2: zapis szkicu i „przekazany” pobierają raport z blokadą (FOR UPDATE),
    więc równoczesny zapis szkicu nie nadpisze treści raportu oznaczanego jako przekazany."""
    sql: list[str] = []

    def collect(_conn, _cursor, statement, *_args):
        sql.append(statement)

    login(web)
    clock.now = SUBMIT_AT
    incident, report = setup["incident"], setup["report"]
    url = f"/incydenty/{incident.id}/raporty/{report.id}"
    token = csrf_of(web.get(url))
    event.listen(db_engine, "before_cursor_execute", collect)
    try:
        web.post(url, data=_full(setup["user"]) | {"csrf_token": token})
        saved = [s for s in sql if "FROM report" in s and "FOR UPDATE" in s]
        sql.clear()
        web.post(
            f"{url}/przekazany",
            data={
                "csrf_token": token,
                "reference_number": "EW-1",
                "submitted_at": "2026-12-04T11:00",
                "confirm": "tak",
            },
        )
        submitted = [s for s in sql if "FROM report" in s and "FOR UPDATE" in s]
    finally:
        event.remove(db_engine, "before_cursor_execute", collect)
    assert saved and submitted
    assert report.submitted_at is not None


def test_blad_zapisu_zostawia_dane(web, db, clock, setup):
    login(web)
    url = f"/incydenty/{setup['incident'].id}/raporty/{setup['report'].id}"
    data = {"csrf_token": csrf_of(web.get(url)), "duration": "3 h", "reporter": "999999"}
    response = web.post(url, data=data)
    assert response.status_code == 400 and 'value="3 h"' in response.text


def test_zmiana_statusu_blokuje_wiersz_incydentu(web, db, db_engine, clock, setup):
    """Audyt 12.12: zmiana statusu pobiera incydent z blokadą (FOR UPDATE) – dwie równoczesne
    zmiany (np. zamknięcie i cofnięcie) nie przejdą obie z tego samego statusu."""
    sql: list[str] = []

    def collect(_conn, _cursor, statement, *_args):
        sql.append(statement)

    login(web)
    clock.now = SUBMIT_AT
    incident = setup["incident"]
    token = csrf_of(web.get(f"/incydenty/{incident.id}"))
    event.listen(db_engine, "before_cursor_execute", collect)
    try:
        web.post(
            f"/incydenty/{incident.id}/status",
            data={"csrf_token": token, "target": "OBSLUGA"},
        )
    finally:
        event.remove(db_engine, "before_cursor_execute", collect)
    assert any("FROM incident" in s and "FOR UPDATE" in s for s in sql)
