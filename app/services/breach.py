"""Tor RODO: naruszenie ochrony danych osobowych przy incydencie (decyzje autora nr 31–33).

- art. 33 ust. 1 RODO: zgłoszenie Prezesowi UODO w 72 godziny od stwierdzenia naruszenia,
  chyba że jest mało prawdopodobne, by naruszenie skutkowało ryzykiem naruszenia praw lub
  wolności osób fizycznych (wtedy – uzasadnienie w dokumentacji, art. 33 ust. 5),
- art. 34 RODO: przy wysokim ryzyku zawiadomienie osób, których dane dotyczą, albo wyjątek
  z art. 34 ust. 3 lit. a–c.

Tor jest niezależny od klasyfikacji UKSC – incydent niepoważny w rozumieniu UKSC może być
naruszeniem ochrony danych osobowych.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.deadlines import ReportType, to_utc

MAX_TEXT = 2000


class BreachRisk(StrEnum):
    BRAK = "brak"  # mało prawdopodobne ryzyko – bez zgłoszenia (art. 33 ust. 1 in fine)
    RYZYKO = "ryzyko"
    WYSOKIE = "wysokie"  # także zawiadomienie osób (art. 34 ust. 1)


RISK_LABELS = {
    BreachRisk.BRAK: "mało prawdopodobne ryzyko dla praw lub wolności osób",
    BreachRisk.RYZYKO: "ryzyko dla praw lub wolności osób",
    BreachRisk.WYSOKIE: "wysokie ryzyko dla praw lub wolności osób",
}
# art. 34 ust. 3 RODO – kiedy zawiadomienie osób nie jest wymagane (skrót; pełne brzmienie w PDF)
EXEMPTIONS = {
    "a": "lit. a – zastosowane środki ochrony (np. szyfrowanie) uniemożliwiają odczyt danych",
    "b": "lit. b – zastosowane następnie środki eliminują prawdopodobieństwo wysokiego ryzyka",
    "c": "lit. c – niewspółmiernie duży wysiłek; wydano publiczny komunikat lub podobny środek",
}


def _text(value: str, message: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError(message)
    if len(value) > MAX_TEXT:
        raise ValueError(f"Opis: najwyżej {MAX_TEXT} znaków")
    return value


def _uodo(session: Session, incident):
    from app.models import Report  # import tutaj – modele importują usługi

    return session.scalars(
        select(Report).where(
            Report.incident_id == incident.id, Report.report_type == ReportType.UODO
        )
    ).first()


def record_breach(
    session: Session,
    incident,
    *,
    breach: str,
    found_at: datetime | None,
    risk: str,
    justification: str,
    now: datetime,
) -> None:
    """Ocena naruszenia: tak / nie / nie wiadomo; przy „tak” – moment stwierdzenia i ryzyko.
    Zgłoszenie do Prezesa UODO powstaje albo przestaje być wymagane według oceny."""
    from app.models import Report

    if breach not in ("tak", "nie", "nie_wiadomo"):
        raise ValueError("Wybierz, czy doszło do naruszenia ochrony danych osobowych")
    uodo = _uodo(session, incident)
    is_breach = {"tak": True, "nie": False, "nie_wiadomo": None}[breach]
    moment = level = None
    note = (justification or "").strip() or None
    if is_breach:
        if found_at is None:
            raise ValueError("Podaj moment stwierdzenia naruszenia – od niego biegną 72 godziny")
        moment = to_utc(found_at, "Moment stwierdzenia naruszenia")
        if moment < incident.detected_at:
            raise ValueError("Naruszenie stwierdza się najwcześniej w chwili wykrycia incydentu")
        if moment > to_utc(now, "Moment „teraz”"):
            raise ValueError("Moment stwierdzenia naruszenia nie może być w przyszłości")
        if risk not in set(BreachRisk):
            raise ValueError("Oceń ryzyko dla praw lub wolności osób fizycznych")
        level = BreachRisk(risk)
        if level is BreachRisk.BRAK:
            note = _text(
                justification,
                "Uzasadnij, dlaczego ryzyko jest mało prawdopodobne (art. 33 ust. 1 i 5 RODO)",
            )
    if note and len(note) > MAX_TEXT:
        raise ValueError(f"Opis: najwyżej {MAX_TEXT} znaków")
    if (
        uodo is not None
        and uodo.submitted_at is not None
        and (not is_breach or moment != incident.breach_found_at)
    ):
        raise ValueError(
            "Zgłoszenie do Prezesa UODO zostało już przekazane – stwierdzenia naruszenia "
            "i jego momentu nie można zmienić (dalsze informacje – art. 33 ust. 4 RODO)"
        )

    incident.personal_data_breach = is_breach
    incident.breach_found_at = moment
    incident.breach_risk = level
    incident.breach_justification = note

    needed = level in (BreachRisk.RYZYKO, BreachRisk.WYSOKIE)
    if needed and uodo is None:
        session.add(Report(incident_id=incident.id, report_type=ReportType.UODO))
    elif uodo is not None and uodo.submitted_at is None:
        uodo.not_applicable = not needed
    session.flush()


def record_subjects_notice(
    session: Session,
    incident,
    *,
    notified: bool,
    exemption: str,
    notified_at: datetime | None,
    note: str,
    now: datetime,
) -> None:
    """Art. 34 RODO: kiedy i jak zawiadomiono osoby albo wyjątek z ust. 3 z uzasadnieniem."""
    if incident.breach_risk is not BreachRisk.WYSOKIE:
        raise ValueError("Zawiadomienie osób dotyczy naruszenia z wysokim ryzykiem (art. 34 RODO)")
    moment = None
    if notified:
        if notified_at is None:
            raise ValueError("Podaj, kiedy zawiadomiono osoby, których dane dotyczą")
        moment = to_utc(notified_at, "Moment zawiadomienia")
        if moment < incident.breach_found_at:
            raise ValueError("Osoby zawiadamia się po stwierdzeniu naruszenia")
        if moment > to_utc(now, "Moment „teraz”"):
            raise ValueError("Moment zawiadomienia nie może być w przyszłości")
        text = _text(note, "Opisz, jak i o czym zawiadomiono osoby (art. 34 ust. 2 RODO)")
        exemption = None
    else:
        if exemption not in EXEMPTIONS:
            raise ValueError("Wskaż wyjątek z art. 34 ust. 3 RODO")
        text = _text(note, "Uzasadnij zastosowanie wyjątku z art. 34 ust. 3 RODO")
    incident.subjects_notified_at = moment
    incident.subjects_exemption = exemption
    incident.subjects_notice = text
    session.flush()
