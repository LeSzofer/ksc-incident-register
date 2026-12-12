"""Notatki do incydentu (FR-18, decyzja autora nr 28 – prosta wersja) i informowanie
użytkowników usług o incydencie poważnym (art. 11 ust. 2b UKSC, FR-12, decyzja autora nr 29).

Notatek się nie edytuje ani nie usuwa – są śladem obsługi (każda trafia też do dziennika zmian).
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from app.services.deadlines import to_utc

MAX_NOTE = 2000


class NoteKind(StrEnum):
    CSIRT = "csirt"
    INFORMACJE = "informacje"
    WEWNETRZNA = "wewnetrzna"


NOTE_KINDS = {
    NoteKind.CSIRT: "Wysłane do CSIRT",
    NoteKind.INFORMACJE: "Zbieranie informacji",
    NoteKind.WEWNETRZNA: "Wewnętrzna / przekazanie sprawy",
}


def add_note(session: Session, incident, *, kind: str, text: str, by, at: datetime):
    from app.models import IncidentNote  # import tutaj – modele importują usługi

    if kind not in set(NoteKind):
        raise ValueError("Wybierz rodzaj notatki")
    text = (text or "").strip()
    if not text:
        raise ValueError("Wpisz treść notatki")
    if len(text) > MAX_NOTE:
        raise ValueError(f"Notatka: najwyżej {MAX_NOTE} znaków")
    note = IncidentNote(
        incident_id=incident.id,
        kind=NoteKind(kind),
        text=text,
        author_id=by.id,
        created_at=to_utc(at, "Moment notatki"),
    )
    session.add(note)
    session.flush()
    return note


def record_users_notice(
    session: Session,
    incident,
    *,
    adverse: bool,
    note: str,
    informed_at: datetime | None,
    now: datetime,
) -> None:
    """Art. 11 ust. 2b UKSC: przy niekorzystnym wpływie na świadczenie usług – kiedy i jak
    poinformowano użytkowników; bez wpływu – uzasadnienie. Można poprawić później."""
    if incident.is_serious is not True:
        raise ValueError("Informowanie użytkowników dotyczy incydentu poważnego (art. 11 ust. 2b)")
    note = (note or "").strip()
    if not note:
        raise ValueError(
            "Opisz, jak i o czym poinformowano użytkowników"
            if adverse
            else "Uzasadnij, dlaczego incydent nie ma niekorzystnego wpływu na usługi"
        )
    if len(note) > MAX_NOTE:
        raise ValueError(f"Opis: najwyżej {MAX_NOTE} znaków")
    moment = None
    if adverse:
        if informed_at is None:
            raise ValueError("Podaj, kiedy poinformowano użytkowników")
        moment = to_utc(informed_at, "Moment poinformowania")
        if moment < incident.detected_at:
            raise ValueError("Użytkowników nie można było poinformować przed wykryciem incydentu")
        if moment > to_utc(now, "Moment „teraz”"):
            raise ValueError("Moment poinformowania nie może być w przyszłości")
    incident.users_adverse_impact = adverse
    incident.users_informed_at = moment
    incident.users_notice = note
    session.flush()
