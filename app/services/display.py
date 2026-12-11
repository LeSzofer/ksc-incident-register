"""Wartości do pokazania na stronie: czas polski, wartości z dziennika zmian, e-mail, telefon
i opis wpisów dziennika na zakładce Historia (ocena wyglądu F22, F27)."""

import re
from datetime import datetime

from app.config import get_settings
from app.services.deadlines import ReportType
from app.services.incident_workflow import IncidentStatus
from app.services.register import REPORT_NAMES
from app.services.report_content import FORMS, NOTIFICATION_PUBLIC

FIELD_LABELS = {
    "title": "tytuł",
    "description": "opis",
    "status": "status",
    "detected_at": "wykryto",
    "occurred_at": "wystąpienie",
    "closed_at": "zakończenie obsługi",
    "owner_id": "opiekun",
    "is_serious": "poważny",
    "is_unlawful": "działanie bezprawne",
    "affects_other_member_states": "wpływ na inne państwa UE",
    "is_critical_by_csirt": "krytyczny (CSIRT)",
    "lessons_learned": "wnioski",
    "rejection_reason": "uzasadnienie odrzucenia",
    "related_incident_id": "powiązany incydent",
    "report_type": "rodzaj raportu",
    "not_applicable": "nie dotyczy",
    "content": "treść",
    "submitted_at": "przekazano",
    "reference_number": "nr referencyjny",
    "parent_report_id": "raport uzupełniany",
}
HIDDEN_FIELDS = {"id", "number", "incident_id", "created_at"}  # techniczne – nie w historii
CONTENT_LABELS = {f.key: f.heading for f in (*NOTIFICATION_PUBLIC, *sum(FORMS.values(), ()))} | {
    "changes_note": "Uwagi do aktualizacji",
    "secret": "Oznaczenie tajemnicy",
    "header": "Dane identyfikacyjne",
}


def local_time(value: datetime | None) -> str:
    """Czas w strefie aplikacji (Europe/Warsaw), np. 05.12.2026 10:15."""
    return value.astimezone(get_settings().tz).strftime("%d.%m.%Y %H:%M") if value else ""


def audit_value(value) -> str:
    """Wartość z dziennika zmian po polsku: daty w czasie polskim, tak/nie, puste jako –."""
    if value is None or value == "" or value == {} or value == []:
        return "–"
    if isinstance(value, bool):
        return "tak" if value else "nie"
    if isinstance(value, dict | list):  # treść raportu (JSON) – opisana w history_rows
        return "(dane formularza)"
    if isinstance(value, str):
        if value in IncidentStatus.__members__:
            return IncidentStatus(value).label
        if value in ReportType.__members__:
            return REPORT_NAMES[ReportType(value)]
        if len(value) >= 19 and value[4] == "-" and "T" in value:
            try:
                return local_time(datetime.fromisoformat(value))
            except ValueError:
                pass
    return str(value)


def display_email(value: str | None) -> str:
    """Domena zapisana przez przeglądarkę w punycode (xn--…) – z polskimi znakami."""
    if not value or "@" not in value:
        return value or ""
    local, domain = value.rsplit("@", 1)
    try:
        decoded = domain.encode("ascii").decode("idna")
        if decoded.encode("idna") != domain.lower().encode("ascii"):
            return value  # niepoprawny punycode – pokazujemy jak zapisano
    except UnicodeError:
        return value
    return f"{local}@{decoded}"


def display_phone(value: str | None) -> str:
    """Jednolity zapis: kreski i nawiasy → spacje, „0048” → „+48”; sam ciąg 9 cyfr dzielony
    3-3-3. Podział wpisany przez człowieka zostaje (stacjonarne „22 000 00 01” ≠ komórkowe)."""
    if not value:
        return value or ""
    text = re.sub(r"[\-()/.]+", " ", value.strip())
    text = re.sub(r"^0048\s*", "+48 ", text)
    text = re.sub(r"^\+48(?=\d)", "+48 ", text)
    match = re.fullmatch(r"(\+48 )?(\d{9})", text)
    if match:
        number = match.group(2)
        text = f"{match.group(1) or ''}{number[:3]} {number[3:6]} {number[6:]}"
    return re.sub(r"\s+", " ", text).strip()


def _content_keys(before, after) -> list[str]:
    before, after = before or {}, after or {}
    keys = [k for k in {**before, **after} if before.get(k) != after.get(k)]
    return [CONTENT_LABELS.get(k, k) for k in keys]


def _person(people: dict[int, str]):
    return lambda user_id: people.get(user_id, f"konto nr {user_id}") if user_id else "–"


def history_rows(log, report_names: dict[int, str], people: dict[int, str]) -> list[dict]:
    """Wpisy dziennika do zakładki Historia: kto, co (incydent / który raport), lista zmian
    z nazwami pól i osób; przy utworzeniu bez pustych pól; wpis bez widocznych zmian – pominięty."""
    rows = []
    for entry, who in log:
        update = entry.action == "UPDATE"
        items = []
        for field, (before, after) in entry.changes.items():
            # przy utworzeniu pomijamy pola puste i domyślne „nie” (np. „nie dotyczy: nie”)
            if field in HIDDEN_FIELDS or (
                not update and (after is False or audit_value(after) == "–")
            ):
                continue
            label = FIELD_LABELS.get(field, field)
            if field == "content":
                keys = _content_keys(before, after) if update else []
                items.append(f"{label}: {', '.join(keys)}" if keys else label)
                continue
            show = _person(people) if field == "owner_id" else audit_value
            text = f"{show(before)} → {show(after)}" if update else show(after)
            items.append(f"{label}: {text}")
        if not items and not entry.comment:
            continue
        what = "incydent"
        if entry.table_name == "report":
            what = f"raport „{report_names.get(entry.record_id, 'usunięty')}”"
        rows.append(
            {
                "at": entry.at,
                "who": f"{who.first_name} {who.last_name}" if who else "system",
                "what": f"{AUDIT_ACTIONS.get(entry.action, entry.action)} {what}",
                "changes": items,
                "comment": entry.comment,
            }
        )
    return rows


AUDIT_ACTIONS = {"INSERT": "utworzono", "UPDATE": "zmieniono", "DELETE": "usunięto"}
