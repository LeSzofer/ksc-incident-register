"""Treść raportów do CSIRT – pola wg ustawy (FR-07, FR-11; moduł 6b1: wczesne ostrzeżenie).

Źródło pól: art. 12 ust. 1 i 2 UKSC (tekst ujednolicony, stan 9.11.2026) – nazwy pól to brzmienie
ustawy. Decyzje autora (KSC-notatki/DECYZJE-MODUL6.md, 4–7):
- treść przekazanego raportu jest tylko do odczytu (zmiany – uzupełnienie, art. 12 ust. 5),
- brak pól obowiązkowych blokuje oznaczenie „przekazany” (pola opcjonalne nie),
- przy polach tekstowych można oznaczyć tajemnicę prawnie chronioną (art. 12 ust. 8).
Dane podmiotu, osób i momentów są brane z „Danych o firmie”, kont (tylko zweryfikowani – FR-17)
i incydentu – odświeżane przy zapisie i przy oznaczeniu „przekazany”.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entity, Incident, Report, Role, User
from app.services.deadlines import ReportType

UNLAWFUL_CHOICES = {
    "tak": "tak",
    "nie": "nie",
    "nie_mozna": "nie jest możliwe dokonanie takiej oceny",
}
YES_NO = {"tak": "tak", "nie": "nie"}


@dataclass(frozen=True)
class Field:
    key: str
    label: str  # brzmienie przepisu
    basis: str
    kind: str  # entity | person | times | text | textarea | choice
    required: bool = True
    choices: dict | None = None
    secret: bool = False  # można oznaczyć tajemnicę (art. 12 ust. 8)


EARLY_WARNING = (
    Field(
        "entity",
        "dane podmiotu zgłaszającego, w tym firmę przedsiębiorcy, numer z właściwego rejestru, "
        "siedzibę i adres",
        "art. 12 ust. 1 pkt 1 UKSC",
        "entity",
    ),
    Field(
        "reporter",
        "imię i nazwisko, numer telefonu służbowego oraz adres służbowej poczty elektronicznej "
        "osoby dokonującej zgłoszenia",
        "art. 12 ust. 1 pkt 2 UKSC",
        "person",
    ),
    Field(
        "contact",
        "imię i nazwisko, numer telefonu służbowego oraz adres służbowej poczty elektronicznej "
        "osoby uprawnionej do składania wyjaśnień dotyczących zgłaszanych informacji",
        "art. 12 ust. 1 pkt 3 UKSC",
        "person",
    ),
    Field(
        "times",
        "wskazanie momentu wystąpienia i wykrycia incydentu poważnego",
        "art. 12 ust. 1 pkt 4 UKSC",
        "times",
    ),
    Field(
        "duration",
        "czas jego trwania",
        "art. 12 ust. 1 pkt 4 UKSC",
        "text",
        secret=True,
    ),
    Field(
        "unlawful",
        "wskazanie, czy incydent poważny został wywołany działaniem bezprawnym lub działaniem "
        "w złej wierze, jeżeli możliwe jest dokonanie takiej oceny",
        "art. 12 ust. 1 pkt 5 UKSC",
        "choice",
        choices=UNLAWFUL_CHOICES,
    ),
    Field(
        "other_states",
        "określenie, czy incydent dotyczy innych państw członkowskich Unii Europejskiej",
        "art. 12 ust. 1 pkt 6 UKSC",
        "choice",
        choices=YES_NO,
    ),
    Field(
        "other_states_list",
        "których państw członkowskich dotyczy (gdy „tak”)",
        "art. 12 ust. 1 pkt 6 UKSC",
        "text",
        required=False,  # wymagane tylko przy „tak” – sprawdza missing_fields
        secret=True,
    ),
    Field(
        "support_request",
        "wniosek o wskazanie wytycznych dotyczących możliwych do wdrożenia środków "
        "ograniczających skutki incydentu poważnego lub o dodatkowe wsparcie techniczne przy "
        "obsłudze incydentu (opcjonalnie)",
        "art. 12 ust. 2 UKSC",
        "textarea",
        required=False,
        secret=True,
    ),
)

# shortcut: zgłoszenie i sprawozdanie końcowe – porcja 6b2; okresowe, z postępu, uzupełnienie – 6c
FORMS: dict[ReportType, tuple[Field, ...]] = {ReportType.EARLY_WARNING: EARLY_WARNING}


def has_form(report: Report) -> bool:
    return report.report_type in FORMS


def eligible_people(db: Session) -> list[User]:
    """Osoby, które mogą być zgłaszającym / do wyjaśnień: aktywni, zweryfikowani K i P (FR-17)."""
    users = db.scalars(
        select(User)
        .where(User.is_active.is_(True), User.role.in_([Role.KIEROWNIK, Role.PRACOWNIK]))
        .order_by(User.last_name, User.first_name)
    )
    return [u for u in users if u.is_verified]


def _person(db: Session, user_id) -> dict | None:
    user = db.get(User, user_id) if isinstance(user_id, int) else None
    if user is None:
        return None
    return {
        "user_id": user.id,
        "name": f"{user.first_name} {user.last_name}",
        "phone": user.phone,
        "email": user.email,
        "verified": user.is_verified and user.is_active,
    }


def refresh(db: Session, report: Report, content: dict) -> dict:
    """Aktualne dane podmiotu, osób i momentów (to, co pójdzie do CSIRT)."""
    entity = db.get(Entity, 1)
    incident = db.get(Incident, report.incident_id)
    content = dict(content)
    content["entity"] = {
        "name": entity.name if entity else None,
        "registry_number": entity.registry_number if entity else None,
        "address": entity.address if entity else None,
    }
    for key in ("reporter", "contact"):
        current = content.get(key) or {}
        content[key] = _person(db, current.get("user_id"))
    content["times"] = {
        "occurred_at": incident.occurred_at.isoformat() if incident.occurred_at else None,
        "detected_at": incident.detected_at.isoformat(),
    }
    return content


def current_content(db: Session, report: Report) -> dict:
    """Treść do pokazania: przekazany – zamrożona; szkic – z aktualnymi danymi podmiotu, osób,
    momentów (bez zapisu), żeby ekran i kompletność nie zależały od tego, czy szkic zapisano."""
    content = report.content or {}
    return content if report.submitted_at is not None else refresh(db, report, content)


def missing_fields(report: Report, content: dict | None = None) -> list[str]:
    """Braki pól obowiązkowych (puste przy raporcie bez formularza)."""
    if content is None:
        content = report.content or {}
    missing = []
    for field in FORMS.get(report.report_type, ()):
        value = content.get(field.key)
        if field.kind == "entity":
            labels = {
                "name": "firma",
                "registry_number": "numer z właściwego rejestru",
                "address": "siedziba i adres",
            }
            gaps = [labels[k] for k in labels if not (value or {}).get(k)]
            if gaps:
                missing.append(f"{field.basis}: {', '.join(gaps)} (uzupełnij w „Dane o firmie”)")
        elif field.kind == "person":
            if not value:
                missing.append(f"{field.basis}: wybierz osobę")
            elif not value.get("verified"):
                missing.append(f"{field.basis}: {value['name']} nie jest zweryfikowany(a)")
        elif field.kind == "times":
            if not (value or {}).get("occurred_at"):
                missing.append(f"{field.basis}: moment wystąpienia (uzupełnij w danych incydentu)")
        elif field.required and not value:
            missing.append(f"{field.basis}: {field.label}")
    if report.report_type is ReportType.EARLY_WARNING and content.get("other_states") == "tak":
        if not content.get("other_states_list"):
            missing.append("art. 12 ust. 1 pkt 6 UKSC: których państw członkowskich dotyczy")
    return missing


def save_content(db: Session, report: Report, *, by: User, data: dict[str, str]) -> None:
    """Zapisuje treść (szkic – może być niekompletna); przekazany raport – tylko do odczytu."""
    if report.submitted_at is not None:
        raise ValueError(
            "Raport przekazany – treść tylko do odczytu. Nowe informacje przekaż w uzupełnieniu "
            "(art. 12 ust. 5 UKSC)"
        )
    if by.role not in (Role.KIEROWNIK, Role.PRACOWNIK):
        raise PermissionError("Raporty przygotowują Kierownik i Pracownik")
    fields = FORMS.get(report.report_type)
    if fields is None:
        raise ValueError("Formularz tego raportu jest w przygotowaniu")

    content: dict = {"secret": {}}
    people = {u.id for u in eligible_people(db)}
    for field in fields:
        raw = (data.get(field.key) or "").strip()
        if field.kind == "person":
            if raw:
                if not raw.isdigit() or int(raw) not in people:
                    raise ValueError("Wybierz osobę zweryfikowaną przez Kierownika (FR-17)")
                content[field.key] = {"user_id": int(raw)}
        elif field.kind == "choice":
            if raw and raw not in field.choices:
                raise ValueError(f"Nieprawidłowa odpowiedź: {field.label}")
            content[field.key] = raw or None
        elif field.kind in ("text", "textarea"):
            content[field.key] = raw or None
            if field.secret and data.get(f"secret_{field.key}") == "tak":
                content["secret"][field.key] = True
    if content.get("other_states") != "tak":
        content["other_states_list"] = None
        content["secret"].pop("other_states_list", None)
    report.content = refresh(db, report, content)
    db.flush()


def finalize_before_submit(db: Session, report: Report) -> None:
    """Przy oznaczeniu „przekazany”: aktualne dane + blokada niekompletnego raportu (decyzja 6)."""
    if not has_form(report):
        return
    report.content = refresh(db, report, report.content or {})
    missing = missing_fields(report)
    if missing:
        raise ValueError("Raport niekompletny – brakuje: " + "; ".join(missing))
