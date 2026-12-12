"""Zgłoszenie, sprawozdania i uzupełnienie wg ustawy; wniosek CSIRT; wydruk (moduły 6b2, 6c).

Dane fikcyjne. Pola: art. 12 ust. 3–4 (zgłoszenie), art. 12a (końcowe); okresowe, z postępu
i uzupełnienie – założenie projektu (decyzja autora nr 1).
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Entity, Report, User
from app.services.deadlines import EntityType, ReportType
from app.services.incident_workflow import IncidentStatus as S
from app.services.incident_workflow import TransitionRequest
from app.services.incidents import change_status, mark_submitted
from app.services.register import list_incidents
from app.services.report_content import (
    MAX_TEXT,
    add_interim_request,
    add_progress_report,
    can_add_progress,
    current_content,
    fields_for,
    missing_fields,
    save_content,
    suggestions,
)
from tests.test_register_db import DETECTED, _profile, _serious, _t
from tests.web import NOW as VERIFIED_AT
from tests.web import csrf_of, login, make_user

EW_AT = DETECTED + timedelta(hours=3)
NOTIFY_AT = DETECTED + timedelta(hours=30)
NOTIFICATION = {
    "service": "dystrybucja energii elektrycznej",
    "users": "20 000",
    "scope": "powiat testowy",
    "others_impact": "brak",
    "causes": "ransomware na stacji inżynierskiej",
    "preventive": "segmentacja sieci",
    "corrective": "odtworzenie z kopii",
}


def _report(db, incident, report_type) -> Report:
    return db.scalars(
        select(Report).where(Report.incident_id == incident.id, Report.report_type == report_type)
    ).first()


def _fill_and_submit(db, report, user, data, at, ref):
    save_content(db, report, by=user, data=data)
    mark_submitted(db, report, at=at, reference_number=ref, by=user)


def _close(db, incident, at):
    if incident.status is not S.OBSLUGA:
        change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=at)
    change_status(db, incident, S.ZAMKNIETY, TransitionRequest(lessons_learned="kopie"), at=at)


def _ew_data(user):
    return {
        "reporter": str(user.id),
        "contact": str(user.id),
        "duration": "trwa",
        "unlawful": "tak",
        "other_states": "nie",
    }


@pytest.fixture
def case(db):
    """Podmiot kluczowy, zweryfikowany Pracownik, incydent poważny z momentem wystąpienia."""
    _profile(db)
    db.get(Entity, 1).registry_number = "KRS 0000123456"
    user = make_user(db, verified_at=VERIFIED_AT)
    incident = _serious(db)
    incident.occurred_at = DETECTED - timedelta(minutes=40)
    db.flush()
    return {"user": user, "incident": incident}


@pytest.fixture
def notified(db, case):
    """Wczesne ostrzeżenie i zgłoszenie przekazane (kompletne)."""
    user, incident = case["user"], case["incident"]
    _fill_and_submit(
        db, _report(db, incident, ReportType.EARLY_WARNING), user, _ew_data(user), EW_AT, "EW-1"
    )
    _fill_and_submit(
        db, _report(db, incident, ReportType.NOTIFICATION), user, NOTIFICATION, NOTIFY_AT, "ZG-1"
    )
    return case


# --- zgłoszenie (art. 12 ust. 3–4) --------------------------------------------------------------


def test_pola_zgloszenia_wg_art_12_ust_3_i_4(db, case):
    report = _report(db, case["incident"], ReportType.NOTIFICATION)
    bases = {f.basis for f in fields_for(db, report)}
    for pkt in ("1 lit. a", "1 lit. b", "1 lit. c", "1 lit. d", "2", "3", "4", "5"):
        assert f"art. 12 ust. 3 pkt {pkt} UKSC" in bases
    assert "art. 12 ust. 4 UKSC" in bases
    assert not any(b.startswith("art. 12 ust. 1") for b in bases)  # dane z ust. 1 – we wcz. ostrz.


def test_zgloszenie_podmiotu_publicznego_zawiera_dane_z_ust_1(db):
    _profile(db, EntityType.WAZNY_PUBLICZNY)
    incident = _serious(db)
    report = _report(db, incident, ReportType.NOTIFICATION)
    bases = {f.basis for f in fields_for(db, report)}
    for pkt in "123456":
        assert f"art. 12 ust. 1 pkt {pkt} UKSC" in bases  # decyzja autora nr 7 (art. 12c)
    assert "art. 12 ust. 3 pkt 5 UKSC" not in bases  # nie było wczesnego ostrzeżenia


def test_zgloszenie_niekompletne_zablokowane_kompletne_przechodzi(db, case):
    user, incident = case["user"], case["incident"]
    _fill_and_submit(
        db, _report(db, incident, ReportType.EARLY_WARNING), user, _ew_data(user), EW_AT, "EW-1"
    )
    report = _report(db, incident, ReportType.NOTIFICATION)
    save_content(db, report, by=user, data={"service": "dystrybucja"})
    with pytest.raises(ValueError, match="Raport niekompletny"):
        mark_submitted(db, report, at=NOTIFY_AT, reference_number="ZG-1", by=user)
    _fill_and_submit(db, report, user, NOTIFICATION, NOTIFY_AT, "ZG-1")
    assert report.submitted_at is not None
    # przekazanie zgłoszenia tworzy sprawozdanie końcowe (moduł 3)
    assert _report(db, incident, ReportType.FINAL) is not None


def test_pkt_5_zmiany_od_wczesnego_ostrzezenia_wykrywane_automatycznie(db, case):
    user, incident = case["user"], case["incident"]
    _fill_and_submit(
        db, _report(db, incident, ReportType.EARLY_WARNING), user, _ew_data(user), EW_AT, "EW-1"
    )
    db.get(Entity, 1).address = "ul. Nowa 2"
    db.get(User, user.id).phone = "+48 22 999 99 99"  # zmiana danych osoby (kasuje weryfikację)
    db.flush()
    report = _report(db, incident, ReportType.NOTIFICATION)
    changes = current_content(db, report)["changes"]
    assert any("siedziba i adres" in c and "ul. Nowa 2" in c for c in changes)
    assert any("telefon" in c and "+48 22 999 99 99" in c for c in changes)


def test_podpowiedz_z_klasyfikacji_nie_udaje_zapisanej_tresci(db, case):
    from app.models import ClassificationAssessment

    assessment = db.scalars(select(ClassificationAssessment)).first()
    assessment.affected_users, assessment.geographic_scope = 20000, "powiat testowy"
    db.flush()
    report = _report(db, case["incident"], ReportType.NOTIFICATION)
    assert suggestions(db, report) == {"users": "20000", "scope": "powiat testowy"}
    gaps = " ".join(missing_fields(report, current_content(db, report), fields_for(db, report)))
    assert "pkt 1 lit. b" in gaps  # dopóki nie zapisano – brak (spójnie z blokadą „przekazany”)


def test_podpowiedz_oznaczona_na_stronie_raportu(web, db, clock, case):
    from app.models import ClassificationAssessment

    clock.now = DETECTED + timedelta(hours=2)
    login(web)
    assessment = db.scalars(select(ClassificationAssessment)).first()
    assessment.affected_users = 20000
    db.flush()
    report = _report(db, case["incident"], ReportType.NOTIFICATION)
    page = web.get(f"/incydenty/{case['incident'].id}/raporty/{report.id}").text
    assert page.count('class="suggested"') == 1 and 'value="20000"' in page


# --- sprawozdanie końcowe (art. 12a) -------------------------------------------------------------


def test_koncowe_skutki_transgraniczne_wymagaja_opisu_przy_tak(db, notified):
    user = notified["user"]
    report = _report(db, notified["incident"], ReportType.FINAL)
    data = {"description": "opis", "threat": "ransomware", "measures": "segmentacja"}
    save_content(db, report, by=user, data=data | {"cross_border": "tak"})
    gaps = missing_fields(report, fields=fields_for(db, report))
    assert any("Opis skutków transgranicznych" in m for m in gaps)
    save_content(db, report, by=user, data=data | {"cross_border": "nie", "cross_border_desc": "x"})
    assert report.content["cross_border_desc"] is None
    _close(db, notified["incident"], NOTIFY_AT + timedelta(days=4))
    mark_submitted(db, report, at=NOTIFY_AT + timedelta(days=5), reference_number="SK-1", by=user)
    assert report.submitted_at is not None


# --- sprawozdanie okresowe – wniosek CSIRT (art. 11 ust. 1 pkt 4b) --------------------------------


def test_wniosek_csirt_tworzy_okresowe_z_terminem(db, notified):
    incident, user = notified["incident"], notified["user"]
    now = NOTIFY_AT + timedelta(days=1)
    report = add_interim_request(
        db,
        incident,
        by=user,
        now=now,
        requested_at=now,
        due_at=now + timedelta(days=3),
        scope="stan odtwarzania",
    )
    assert report.content["request"]["scope"] == "stan odtwarzania"
    (row,) = list_incidents(db, now=now)
    assert row.next_deadline.report_name == "Sprawozdanie okresowe"
    assert row.next_deadline.due_at == now + timedelta(days=3)
    save_content(
        db, report, by=user, data={"status_now": "trwa", "actions": "x", "expected_end": "do 20.12"}
    )
    assert report.content["request"]["scope"] == "stan odtwarzania"  # zapis nie kasuje wniosku


@pytest.mark.parametrize(
    ("shift_req", "shift_due", "message"),
    [
        (timedelta(hours=1), timedelta(days=1), "w przyszłości"),
        (timedelta(0), timedelta(0), "późniejszy niż jego wpływ"),
    ],
)
def test_wniosek_csirt_bledy(db, notified, shift_req, shift_due, message):
    now = NOTIFY_AT + timedelta(days=1)
    with pytest.raises(ValueError, match=message):
        add_interim_request(
            db,
            notified["incident"],
            by=notified["user"],
            now=now,
            requested_at=now + shift_req,
            due_at=now + shift_req + shift_due,
        )


def test_wniosek_csirt_dopiero_po_zgloszeniu(db, case):
    now = NOTIFY_AT
    with pytest.raises(ValueError, match="Najpierw przekaż zgłoszenie"):
        add_interim_request(
            db,
            case["incident"],
            by=case["user"],
            now=now,
            requested_at=now,
            due_at=now + timedelta(days=2),
        )


# --- sprawozdanie z postępu (art. 12b ust. 1) ----------------------------------------------------


def test_postep_przycisk_i_termin(db, case):
    incident, user = case["incident"], case["user"]
    assert not can_add_progress(db, incident)  # przed zgłoszeniem
    for report_type, data, at, ref in (
        (ReportType.EARLY_WARNING, _ew_data(user), EW_AT, "EW-1"),
        (ReportType.NOTIFICATION, NOTIFICATION, NOTIFY_AT, "ZG-1"),
    ):
        _fill_and_submit(db, _report(db, incident, report_type), user, data, at, ref)
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=NOTIFY_AT)
    assert can_add_progress(db, incident)
    report = add_progress_report(db, incident, by=user)
    assert not can_add_progress(db, incident)
    with pytest.raises(ValueError, match="już istnieje"):
        add_progress_report(db, incident, by=user)
    (row,) = list_incidents(db, now=NOTIFY_AT + timedelta(days=1))
    final_due = _t("2027-01-05 23:59:59.999999")  # zgłoszenie 05.12 → do 05.01
    assert row.next_deadline.due_at == final_due
    assert report.report_type is ReportType.PROGRESS


def test_po_terminie_koncowego_lista_przypomina_o_postepie(db, notified):
    incident = notified["incident"]
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=NOTIFY_AT)
    (row,) = list_incidents(db, now=_t("2027-01-06 10:00"))
    assert row.next_deadline.report_name == "Sprawozdanie z postępu – utwórz"


# --- uzupełnienie (art. 12 ust. 5) ---------------------------------------------------------------


def test_uzupelnienie_wskazuje_ostatni_przekazany_raport(db, notified):
    incident, user = notified["incident"], notified["user"]
    supplement = Report(incident_id=incident.id, report_type=ReportType.SUPPLEMENT)
    db.add(supplement)
    db.flush()
    content = current_content(db, supplement)
    assert content["parent"] == {"report_type": "NOTIFICATION", "reference_number": "ZG-1"}
    assert missing_fields(supplement, content, fields_for(db, supplement))  # brak treści
    _fill_and_submit(
        db,
        supplement,
        user,
        {"supplement_text": "fałszywy alarm"},
        NOTIFY_AT + timedelta(hours=2),
        "UZ-1",
    )
    assert supplement.parent_report_id == _report(db, incident, ReportType.NOTIFICATION).id


# --- limit długości, wydruk, strony ---------------------------------------------------------------


def test_limit_dlugosci_tekstu(db, notified):
    report = _report(db, notified["incident"], ReportType.FINAL)
    with pytest.raises(ValueError, match=f"najwyżej {MAX_TEXT}"):
        save_content(db, report, by=notified["user"], data={"description": "x" * (MAX_TEXT + 1)})


def test_wydruk_z_oznaczeniem_tajemnicy(web, db, clock, notified):
    clock.now = NOTIFY_AT  # najpierw zegar, potem logowanie – inaczej sesja „wygasa” (65 min)
    login(web)
    incident, user = notified["incident"], notified["user"]
    report = _report(db, incident, ReportType.FINAL)
    save_content(
        db, report, by=user, data={"description": "Szczegóły sieci OT", "secret_description": "tak"}
    )
    html = web.get(f"/incydenty/{incident.id}/raporty/{report.id}/druk").text
    assert "Opis incydentu, zakłócenia i szkody" in html  # nagłówek w mianowniku
    assert "art. 12a pkt 1 UKSC: „szczegółowy opis incydentu poważnego" in html  # słowo w słowo
    assert '<h2 class="print-group">Opis i źródło</h2>' in html  # grupa pól
    # sprawozdanie końcowe: art. 12 ust. 8 mówi o wczesnym ostrzeżeniu i zgłoszeniu – „odpowiednio”
    assert "Tajemnica prawnie chroniona – art. 12 ust. 8 UKSC stosowany odpowiednio" in html
    assert "Szkic – nieprzekazany" not in html and "data-print" in html  # raz, w pasku
    assert '<p class="print-draft">Szkic – nie przekazano do CSIRT</p>' in html


def test_strony_wniosku_i_postepu(web, db, clock, notified):
    clock.now = NOTIFY_AT + timedelta(days=1)
    login(web)
    incident = notified["incident"]
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=NOTIFY_AT)
    tab = web.get(f"/incydenty/{incident.id}?zakladka=raporty")
    assert "Zapisz wniosek CSIRT" in tab.text and "Utwórz sprawozdanie z postępu" in tab.text
    token = csrf_of(tab)
    response = web.post(
        f"/incydenty/{incident.id}/wniosek-csirt",
        data={
            "csrf_token": token,
            "requested_at": "2026-12-06T09:00",
            "due_at": "2026-12-09T12:00",
            "scope": "stan",
        },
    )
    assert response.status_code == 303 and response.headers["location"].endswith("info=utworzono")
    bad = web.post(
        f"/incydenty/{incident.id}/wniosek-csirt",
        data={
            "csrf_token": token,
            "requested_at": "2026-12-06T09:00",
            "due_at": "2026-12-05T09:00",
        },
    )
    assert bad.status_code == 400 and "późniejszy niż jego wpływ" in bad.text
    response = web.post(
        f"/incydenty/{incident.id}/sprawozdanie-z-postepu", data={"csrf_token": token}
    )
    assert response.status_code == 303
    assert _report(db, incident, ReportType.PROGRESS) is not None


# --- nagłówek wydruku i zaległe raporty po zamknięciu (I17) -----------------------------------


def test_wydruk_z_naglowkiem_zamrozonym_przy_przekazaniu(web, db, clock, notified):
    clock.now = NOTIFY_AT + timedelta(days=1)
    login(web)
    incident = notified["incident"]
    entity = db.get(Entity, 1)
    entity.registry_number, entity.competent_csirt = "KRS 0000999999", "CSIRT NASK"
    db.flush()
    notification = _report(db, incident, ReportType.NOTIFICATION)
    html = web.get(f"/incydenty/{incident.id}/raporty/{notification.id}/druk").text
    assert "Dane identyfikacyjne" in html and "Podmiot kluczowy" in html
    assert "KRS 0000123456" in html and "KRS 0000999999" not in html  # stan z chwili przekazania
    assert "Ocena klasyfikacji" in html and "20 000 odbiorców" in html  # art. 11 ust. 4
    final = _report(db, incident, ReportType.FINAL)  # szkic – dane aktualne, bez oceny
    html = web.get(f"/incydenty/{incident.id}/raporty/{final.id}/druk").text
    assert "CSIRT NASK" in html and "KRS 0000999999" in html
    assert "Ocena klasyfikacji" not in html


def test_zamkniecie_przypomina_o_zaleglych_raportach(web, db, clock, notified):
    clock.now = NOTIFY_AT + timedelta(days=1)
    login(web)
    incident = notified["incident"]
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=NOTIFY_AT)
    page = web.get(f"/incydenty/{incident.id}").text
    assert "Po zamknięciu nadal trzeba przekazać" in page and "Sprawozdanie końcowe" in page
    final = _report(db, incident, ReportType.FINAL)
    report_url = f"/incydenty/{incident.id}/raporty/{final.id}"
    page = web.get(report_url).text
    assert "Przekazuje się po zakończeniu obsługi" in page  # końcowe – bez formularza „przekazany”
    assert 'name="reference_number"' not in page
    assert 'zakladka=raporty">Przejdź do raportów incydentu' in page  # dalszy krok
    _close(db, incident, NOTIFY_AT + timedelta(hours=1))
    page = web.get(f"/incydenty/{incident.id}").text
    assert "nadal czekają na przekazanie" in page and "termin biegnie" in page
    page = web.get(report_url).text
    assert "Przekazuje się po zakończeniu obsługi" not in page
    assert 'name="reference_number"' in page


# --- zakładka Raporty: do przekazania / przekazane (I18) --------------------------------------


def test_zakladka_raporty_dwie_sekcje(web, db, clock, notified):
    clock.now = NOTIFY_AT + timedelta(days=1)
    login(web)
    incident = notified["incident"]
    change_status(db, incident, S.OBSLUGA, TransitionRequest(), at=NOTIFY_AT)
    add_progress_report(db, incident, by=notified["user"])
    tab = web.get(f"/incydenty/{incident.id}?zakladka=raporty").text
    pending, sent = tab.split("<h2>Do przekazania</h2>")[1].split("<h2>Przekazane</h2>")
    # końcowe i z postępu – jedna pozycja (art. 12b), z czasem do terminu
    assert "Sprawozdanie końcowe albo z postępu" in pending and "zostało" in pending
    assert "EW-1" not in pending and 'name="reference_number"' not in tab  # formularz – w raporcie
    assert sent.index("EW-1") < sent.index("ZG-1") and "w terminie" in sent
    card = pending.split("Sprawozdanie końcowe albo z postępu")[0].rsplit("<li", 1)[1]
    assert "<a " not in card  # nagłówek „albo” bez odnośnika – oba raporty niżej
    basics = web.get(f"/incydenty/{incident.id}").text  # formularz zamknięcia
    assert "</a> albo <a " in basics.split("Po zamknięciu nadal trzeba przekazać")[1]


def test_przekazanie_ze_strony_raportu(web, db, clock, notified):
    clock.now = NOTIFY_AT + timedelta(days=1)
    login(web)
    incident = notified["incident"]
    _close(db, incident, NOTIFY_AT)
    final = _report(db, incident, ReportType.FINAL)
    url = f"/incydenty/{incident.id}/raporty/{final.id}"
    token = csrf_of(web.get(url))
    bad = web.post(
        f"{url}/przekazany",
        data={"csrf_token": token, "submitted_at": "2026-12-05T15:00", "reference_number": "SK"},
    )
    assert bad.status_code == 400 and "Raport niekompletny" in bad.text
    assert 'value="SK"' in bad.text  # wpisany numer zostaje na stronie raportu
    data = {"description": "opis", "threat": "ransomware", "measures": "segm."}
    data["cross_border"] = "nie"
    save_content(db, final, by=notified["user"], data=data)
    form = {"csrf_token": token, "submitted_at": "2026-12-05T15:00", "reference_number": "SK"}
    check = web.post(f"{url}/przekazany", data=form)
    assert "Sprawdź przed zapisem" in check.text and final.submitted_at is None
    ok = web.post(f"{url}/przekazany", data=form | {"confirm": "tak"})
    assert ok.status_code == 303 and ok.headers["location"] == f"{url}?info=przekazany"
