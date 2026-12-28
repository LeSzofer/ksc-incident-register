"""Treść raportów do CSIRT – pola wg ustawy (FR-07, FR-11; moduły 6b1, 6b2, 6c).

Źródło pól (tekst ujednolicony UKSC, stan 9.11.2026) – nazwy pól to brzmienie ustawy:
- wczesne ostrzeżenie – art. 12 ust. 1 i 2, zgłoszenie – art. 12 ust. 3 i 4, końcowe – art. 12a,
- okresowe (art. 11 ust. 1 pkt 4b), z postępu (art. 12b ust. 1), uzupełnienie (art. 12 ust. 5) –
  ustawa nie podaje listy pól: założenie projektu (decyzja autora nr 1, DECYZJE-MODUL6.md).
Decyzje autora (4–10): przekazany – tylko do odczytu; niekompletny – blokada „przekazany”;
tajemnice oznaczane przy polach tekstowych (art. 12 ust. 8); podmiot ważny publiczny – zgłoszenie
z danymi z ust. 1 (art. 12c, interpretacja); pkt 5 zgłoszenia – zmiany wykrywane automatycznie.
Dane podmiotu, osób i momentów – z „Danych o firmie”, kont (tylko zweryfikowani – FR-17)
i incydentu, odświeżane przy zapisie i przy oznaczeniu „przekazany”.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ClassificationAssessment, Entity, Incident, Report, Role, User
from app.services.deadlines import EntityType, ReportType, interim_report_deadline, to_utc
from app.services.entity_profile import ENTITY_TYPE_NAMES
from app.services.incident_workflow import IncidentStatus

UNLAWFUL_CHOICES = {
    "tak": "tak",
    "nie": "nie",
    "nie_mozna": "nie jest możliwe dokonanie takiej oceny",
}
YES_NO = {"tak": "tak", "nie": "nie"}
ASSUMPTION = "założenie projektu – ustawa nie określa treści"
MAX_TEXT = 10_000  # na pole – baza i dziennik nie przyjmą wklejonych megabajtów logów


@dataclass(frozen=True)
class Field:
    key: str
    label: str  # brzmienie przepisu (albo opis założenia projektu)
    basis: str
    # entity | dpo | person | times | text | textarea | choice | changes | request | parent
    kind: str
    required: bool = True
    choices: dict | None = None
    secret: bool = False  # można oznaczyć tajemnicę (art. 12 ust. 8)
    required_if: tuple[str, str] | None = None  # wymagane, gdy inne pole ma daną wartość
    # krótki nagłówek w mianowniku i grupa; brzmienie przepisu (label) zostaje
    # słowo w słowo w linii podstawy – quote=False, gdy label to nasz opis, nie cytat z ustawy
    title: str = ""
    group: str = ""
    quote: bool = True

    @property
    def heading(self) -> str:
        return self.title or self.label[:1].upper() + self.label[1:]

    @property
    def optional(self) -> bool:
        return not self.required and not self.required_if


def _ew(pkt: str) -> str:
    return f"art. 12 ust. 1 pkt {pkt} UKSC"


EW_DATA = (  # art. 12 ust. 1 pkt 1–6 – wczesne ostrzeżenie; w zgłoszeniu podmiotu z art. 12c
    Field(
        "entity",
        "dane podmiotu zgłaszającego, w tym firmę przedsiębiorcy, numer z właściwego "
        "rejestru, siedzibę i adres",
        _ew("1"),
        "entity",
        title="Dane podmiotu zgłaszającego",
        group="Podmiot i osoby",
    ),
    Field(
        "reporter",
        "imię i nazwisko, numer telefonu służbowego oraz adres służbowej poczty "
        "elektronicznej osoby dokonującej zgłoszenia",
        _ew("2"),
        "person",
        title="Osoba dokonująca zgłoszenia",
    ),
    Field(
        "contact",
        "imię i nazwisko, numer telefonu służbowego oraz adres służbowej poczty "
        "elektronicznej osoby uprawnionej do składania wyjaśnień dotyczących zgłaszanych "
        "informacji",
        _ew("3"),
        "person",
        title="Osoba uprawniona do składania wyjaśnień",
    ),
    Field(
        "times",
        "wskazanie momentu wystąpienia i wykrycia incydentu poważnego",
        _ew("4"),
        "times",
        title="Moment wystąpienia i wykrycia",
        group="Incydent",
    ),
    Field("duration", "czas jego trwania", _ew("4"), "text", secret=True, title="Czas trwania"),
    Field(
        "unlawful",
        "wskazanie, czy incydent poważny został wywołany działaniem bezprawnym lub "
        "działaniem w złej wierze, jeżeli możliwe jest dokonanie takiej oceny",
        _ew("5"),
        "choice",
        choices=UNLAWFUL_CHOICES,
        title="Działanie bezprawne lub w złej wierze",
    ),
    Field(
        "other_states",
        "określenie, czy incydent dotyczy innych państw członkowskich Unii Europejskiej",
        _ew("6"),
        "choice",
        choices=YES_NO,
        title="Inne państwa członkowskie UE",
    ),
    Field(
        "other_states_list",
        "których państw członkowskich dotyczy",
        _ew("6"),
        "text",
        required=False,
        secret=True,
        required_if=("other_states", "tak"),
        title="Których państw dotyczy",
        quote=False,
    ),
)
EARLY_WARNING = (
    *EW_DATA,
    Field(
        "support_request",
        "wniosek o wskazanie wytycznych dotyczących możliwych do wdrożenia "
        "środków ograniczających skutki incydentu poważnego lub o dodatkowe wsparcie techniczne "
        "przy obsłudze incydentu",
        "art. 12 ust. 2 UKSC",
        "textarea",
        required=False,
        secret=True,
        title="Wniosek o wytyczne lub wsparcie techniczne",
        group="Wniosek do CSIRT",
    ),
)


def _n(pkt: str) -> str:
    return f"art. 12 ust. 3 pkt {pkt} UKSC"


NOTIFICATION_IMPACT = (  # art. 12 ust. 3 pkt 1–4
    Field(
        "service",
        "wskazanie usługi zgłaszającego, na którą incydent poważny miał wpływ",
        _n("1 lit. a"),
        "text",
        secret=True,
        title="Usługa, na którą incydent miał wpływ",
        group="Wpływ na świadczenie usługi",
    ),
    Field(
        "users",
        "liczbę użytkowników usługi, na których incydent poważny miał wpływ",
        _n("1 lit. b"),
        "text",
        secret=True,
        title="Liczba użytkowników, na których incydent miał wpływ",
    ),
    Field(
        "scope",
        "zasięg geograficzny obszaru, którego dotyczy incydent poważny",
        _n("1 lit. c"),
        "text",
        secret=True,
        title="Zasięg geograficzny",
    ),
    Field(
        "others_impact",
        "wpływ incydentu poważnego na świadczenie usługi przez inne podmioty",
        _n("1 lit. d"),
        "textarea",
        secret=True,
        title="Wpływ na świadczenie usług przez inne podmioty",
    ),
    Field(
        "causes",
        "opis przyczyn tego incydentu, sposób jego przebiegu oraz prawdopodobne "
        "skutki oddziaływania na systemy informacyjne lub świadczone usługi",
        _n("2"),
        "textarea",
        secret=True,
        title="Przyczyny, przebieg i prawdopodobne skutki",
        group="Przyczyny i działania",
    ),
    Field(
        "preventive",
        "informacje o podjętych działaniach zapobiegawczych",
        _n("3"),
        "textarea",
        secret=True,
        title="Działania zapobiegawcze",
    ),
    Field(
        "corrective",
        "informacje o podjętych działaniach naprawczych",
        _n("4"),
        "textarea",
        secret=True,
        title="Działania naprawcze",
    ),
)
NOTIFICATION_UPDATE = Field(
    "changes",
    "aktualizację informacji, o których mowa w ust. 1, jeżeli nastąpiła ich zmiana",
    _n("5"),
    "changes",
    required=False,
    secret=True,
    title="Aktualizacja danych z wczesnego ostrzeżenia",
    group="Pozostałe informacje",
)
NOTIFICATION_OTHER = Field(
    "other_info",
    "inne istotne informacje związane z przebiegiem incydentu poważnego lub podjętymi działaniami",
    "art. 12 ust. 4 UKSC",
    "textarea",
    required=False,
    secret=True,
    title="Inne istotne informacje",
    group="Pozostałe informacje",
)
FINAL = (
    Field(
        "description",
        "szczegółowy opis incydentu poważnego, w tym spowodowane zakłócenia i szkody",
        "art. 12a pkt 1 UKSC",
        "textarea",
        secret=True,
        title="Opis incydentu, zakłócenia i szkody",
        group="Opis i źródło",
    ),
    Field(
        "threat",
        "rodzaj zagrożenia lub przyczynę, która prawdopodobnie była źródłem incydentu",
        "art. 12a pkt 2 UKSC",
        "textarea",
        secret=True,
        title="Rodzaj zagrożenia lub przyczyna",
    ),
    Field(
        "measures",
        "zastosowane i wdrażane środki ograniczające ryzyko",
        "art. 12a pkt 3 UKSC",
        "textarea",
        secret=True,
        title="Środki ograniczające ryzyko",
        group="Środki i skutki",
    ),
    Field(
        "cross_border",
        "transgraniczne skutki incydentu – czy wystąpiły",
        "art. 12a pkt 4 UKSC",
        "choice",
        choices=YES_NO,
        title="Skutki transgraniczne – czy wystąpiły",
        quote=False,
    ),
    Field(
        "cross_border_desc",
        "transgraniczne skutki incydentu, jeżeli wystąpiły",
        "art. 12a pkt 4 UKSC",
        "textarea",
        required=False,
        secret=True,
        required_if=("cross_border", "tak"),
        title="Opis skutków transgranicznych",
    ),
)
_STATUS_FIELDS = (  # decyzja autora nr 1 – okresowe i z postępu
    Field(
        "status_now",
        "aktualny stan obsługi incydentu",
        ASSUMPTION,
        "textarea",
        secret=True,
        title="Aktualny stan obsługi",
        quote=False,
    ),
    Field(
        "actions",
        "podjęte działania",
        ASSUMPTION,
        "textarea",
        secret=True,
        title="Podjęte działania",
        quote=False,
    ),
    Field(
        "expected_end",
        "przewidywany termin zakończenia obsługi",
        ASSUMPTION,
        "text",
        title="Przewidywany termin zakończenia obsługi",
        quote=False,
    ),
)
INTERIM = (
    Field(
        "request",
        "wniosek CSIRT o sprawozdanie okresowe",
        "art. 11 ust. 1 pkt 4b UKSC",
        "request",
        required=False,
        title="Wniosek CSIRT o sprawozdanie okresowe",
        quote=False,
    ),
    *_STATUS_FIELDS,
)
PROGRESS = _STATUS_FIELDS
SUPPLEMENT = (
    Field(
        "parent",
        "którego raportu dotyczy uzupełnienie",
        "art. 12 ust. 5 UKSC",
        "parent",
        required=False,
        title="Raport, którego dotyczy uzupełnienie",
        quote=False,
    ),
    Field(
        "supplement_text",
        "informacje uzupełniające",
        "art. 12 ust. 5 UKSC",
        "textarea",
        secret=True,
        title="Informacje uzupełniające",
        quote=False,
    ),
)


def _rodo(lit: str) -> str:
    return f"art. 33 ust. 3 lit. {lit} RODO"


_UODO_GROUP = "Zgłoszenie naruszenia (art. 33 ust. 3 RODO)"
UODO = (  # decyzja autora nr 32 – pola art. 33 ust. 3 lit. a–d w brzmieniu rozporządzenia
    Field(
        "breach_nature",
        "opisywać charakter naruszenia ochrony danych osobowych, w tym w miarę możliwości "
        "wskazywać kategorie i przybliżoną liczbę osób, których dane dotyczą, oraz kategorie "
        "i przybliżoną liczbę wpisów danych osobowych, których dotyczy naruszenie",
        _rodo("a"),
        "textarea",
        title="Charakter naruszenia, kategorie i liczba osób oraz wpisów",
        group=_UODO_GROUP,
    ),
    Field(
        "dpo",
        "zawierać imię i nazwisko oraz dane kontaktowe inspektora ochrony danych lub oznaczenie "
        "innego punktu kontaktowego, od którego można uzyskać więcej informacji",
        _rodo("b"),
        "dpo",
        title="Inspektor ochrony danych albo punkt kontaktowy",
    ),
    Field(
        "breach_consequences",
        "opisywać możliwe konsekwencje naruszenia ochrony danych osobowych",
        _rodo("c"),
        "textarea",
        title="Możliwe konsekwencje",
    ),
    Field(
        "breach_measures",
        "opisywać środki zastosowane lub proponowane przez administratora w celu zaradzenia "
        "naruszeniu ochrony danych osobowych, w tym w stosownych przypadkach środki w celu "
        "zminimalizowania jego ewentualnych negatywnych skutków",
        _rodo("d"),
        "textarea",
        title="Środki zaradcze",
    ),
    Field(
        "delay_reasons",
        "wyjaśnienie przyczyn opóźnienia",
        "art. 33 ust. 1 RODO",
        "textarea",
        required=False,
        title="Przyczyny opóźnienia – gdy zgłoszenie po 72 godzinach",
        group="Po terminie",
    ),
)
FORMS: dict[ReportType, tuple[Field, ...]] = {
    ReportType.EARLY_WARNING: EARLY_WARNING,
    ReportType.NOTIFICATION: (*NOTIFICATION_IMPACT, NOTIFICATION_UPDATE, NOTIFICATION_OTHER),
    ReportType.FINAL: FINAL,
    ReportType.INTERIM: INTERIM,
    ReportType.PROGRESS: PROGRESS,
    ReportType.SUPPLEMENT: SUPPLEMENT,
    ReportType.UODO: UODO,
}
# decyzja autora nr 7 (art. 12c): bez wczesnego ostrzeżenia zgłoszenie podaje też dane z ust. 1
NOTIFICATION_PUBLIC = (*EW_DATA, *NOTIFICATION_IMPACT, NOTIFICATION_OTHER)
_KEPT = ("request",)  # dane ustalone poza formularzem – zapis treści ich nie kasuje


def _entity_type(db: Session) -> EntityType | None:
    entity = db.get(Entity, 1)
    return entity.entity_type if entity else None


def fields_for(db: Session, report: Report) -> tuple[Field, ...]:
    if report.report_type is ReportType.NOTIFICATION and _entity_type(db) is (
        EntityType.WAZNY_PUBLICZNY
    ):
        return NOTIFICATION_PUBLIC
    return FORMS.get(report.report_type, ())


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


def _entity_data(db: Session) -> dict:
    entity = db.get(Entity, 1)
    return {
        "name": entity.name if entity else None,
        "registry_number": entity.registry_number if entity else None,
        "address": entity.address if entity else None,
    }


def _dpo_data(db: Session) -> dict:
    entity = db.get(Entity, 1)
    return {
        "name": entity.dpo_name if entity else None,
        "email": entity.dpo_email if entity else None,
        "phone": entity.dpo_phone if entity else None,
    }


def _header(db: Session, report: Report) -> dict:
    """Nagłówek wydruku – kto, do kogo, o czym (poza polami z ustawy; założenie projektu).

    Zapisywany razem z treścią, więc w przekazanym raporcie zostaje stan z chwili przekazania.
    Ocena klasyfikacji (art. 11 ust. 4) – tylko w zgłoszeniu, które opisuje wpływ incydentu.
    """
    entity = db.get(Entity, 1)
    header = {
        # adresat: CSIRT albo – dla zgłoszenia naruszenia (art. 33 RODO) – organ nadzorczy
        "csirt": (
            "Prezes Urzędu Ochrony Danych Osobowych"
            if report.report_type is ReportType.UODO
            else entity.competent_csirt
            if entity
            else None
        ),
        "entity_type": ENTITY_TYPE_NAMES.get(entity.entity_type) if entity else None,
        "sector": entity.sector if entity else None,
        "subsector": entity.subsector if entity else None,
        "nip": entity.nip if entity else None,
        "regon": entity.regon if entity else None,
        "krs": entity.registry_number if entity else None,
    }
    if report.report_type is ReportType.NOTIFICATION:
        assessment = _assessment(db, report.incident_id)
        header["classification"] = (
            {
                "assessed_at": assessment.assessed_at.isoformat(),
                "affected_users": assessment.affected_users,
                "impact_duration_minutes": assessment.impact_duration_minutes,
                "geographic_scope": assessment.geographic_scope,
                "sector_factors": assessment.sector_factors,
                "justification": assessment.justification,
            }
            if assessment
            else None
        )
    return header


def _assessment(db: Session, incident_id: int) -> ClassificationAssessment | None:
    return db.scalars(
        select(ClassificationAssessment)
        .where(ClassificationAssessment.incident_id == incident_id)
        .order_by(ClassificationAssessment.id.desc())
    ).first()


def _times(incident: Incident) -> dict:
    return {
        "occurred_at": incident.occurred_at.isoformat() if incident.occurred_at else None,
        "detected_at": incident.detected_at.isoformat(),
    }


def _changes_since_early_warning(db: Session, report: Report) -> list[str]:
    """Art. 12 ust. 3 pkt 5 – co z danych z ust. 1 zmieniło się od przekazanego wczesnego
    ostrzeżenia (decyzja autora nr 10). Brak przekazanego wczesnego ostrzeżenia – brak listy."""
    early = db.scalars(
        select(Report).where(
            Report.incident_id == report.incident_id,
            Report.report_type == ReportType.EARLY_WARNING,
            Report.submitted_at.is_not(None),
        )
    ).first()
    if early is None:
        return []
    sent = early.content or {}
    changes = []
    labels = {
        "name": "firma",
        "registry_number": "numer z właściwego rejestru",
        "address": "siedziba i adres",
    }
    now_entity = _entity_data(db)
    for key, label in labels.items():
        before = (sent.get("entity") or {}).get(key)
        if before != now_entity[key]:
            changes.append(f"{label}: {before or '–'} → {now_entity[key] or '–'}")
    for key, label in (
        ("reporter", "osoba dokonująca zgłoszenia"),
        ("contact", "osoba uprawniona do składania wyjaśnień"),
    ):
        before = sent.get(key) or {}
        now = _person(db, before.get("user_id")) or {}
        for attr, attr_label in (
            ("name", "imię i nazwisko"),
            ("phone", "telefon"),
            ("email", "e-mail"),
        ):
            if before.get(attr) != now.get(attr):
                changes.append(
                    f"{label} – {attr_label}: {before.get(attr) or '–'} → {now.get(attr) or '–'}"
                )
    incident = db.get(Incident, report.incident_id)
    now_times = _times(incident)
    for key, label in (("occurred_at", "moment wystąpienia"), ("detected_at", "moment wykrycia")):
        before = (sent.get("times") or {}).get(key)
        if before != now_times[key]:
            changes.append(f"{label}: {_fmt(before)} → {_fmt(now_times[key])}")
    return changes


def _fmt(iso: str | None) -> str:
    if not iso:
        return "–"
    return datetime.fromisoformat(iso).astimezone(get_settings().tz).strftime("%d.%m.%Y %H:%M")


def refresh(db: Session, report: Report, content: dict) -> dict:
    """Aktualne dane z aplikacji – tylko dla pól, które raport ma (to, co pójdzie do CSIRT)."""
    content = dict(content)
    kinds = {f.kind: f for f in fields_for(db, report)}
    incident = db.get(Incident, report.incident_id)
    content["header"] = _header(db, report)
    if "entity" in kinds:
        content["entity"] = _entity_data(db)
    if "dpo" in kinds:
        content["dpo"] = _dpo_data(db)
    for field in fields_for(db, report):
        if field.kind == "person":
            content[field.key] = _person(db, (content.get(field.key) or {}).get("user_id"))
    if "times" in kinds:
        content["times"] = _times(incident)
    if "changes" in kinds:
        content["changes"] = _changes_since_early_warning(db, report)
    if "parent" in kinds:
        # przed przekazaniem – przewidywany: ostatni przekazany raport (jak w mark_submitted)
        parent = (
            db.get(Report, report.parent_report_id)
            if report.parent_report_id
            else (
                db.scalars(
                    select(Report)
                    .where(
                        Report.incident_id == report.incident_id,
                        Report.report_type.in_([ReportType.EARLY_WARNING, ReportType.NOTIFICATION]),
                        Report.submitted_at.is_not(None),
                    )
                    .order_by(Report.submitted_at.desc())
                ).first()
            )
        )
        content["parent"] = (
            {"report_type": parent.report_type.value, "reference_number": parent.reference_number}
            if parent
            else None
        )
    return content


def current_content(db: Session, report: Report) -> dict:
    """Treść do pokazania: przekazany – zamrożona; szkic – z aktualnymi danymi podmiotu, osób,
    momentów (bez zapisu), żeby ekran i kompletność nie zależały od tego, czy szkic zapisano."""
    content = report.content or {}
    if report.submitted_at is not None:
        return content
    return refresh(db, report, content)


def suggestions(db: Session, report: Report) -> dict[str, str]:
    """Podpowiedzi do pustych pól szkicu (tylko wartości w formularzu – liczy się to, co zapisano):
    zgłoszenie – liczba użytkowników i zasięg z oceny klasyfikacji (art. 11 ust. 4 pkt 1 i 3)."""
    if report.report_type is not ReportType.NOTIFICATION or report.submitted_at is not None:
        return {}
    assessment = _assessment(db, report.incident_id)
    if assessment is None:
        return {}
    hints = {"users": assessment.affected_users, "scope": assessment.geographic_scope}
    return {k: str(v) for k, v in hints.items() if v not in (None, "")}


@dataclass(frozen=True)
class Gap:
    """Brak pola obowiązkowego: najpierw co (nagłówek pola), potem przepis; `key` – kotwica pola
    na stronie raportu."""

    key: str
    text: str
    basis: str

    def __str__(self) -> str:
        return f"{self.text} – {self.basis}"


def missing_items(
    report: Report, content: dict | None = None, fields: tuple[Field, ...] | None = None
) -> list[Gap]:
    """Braki pól obowiązkowych (puste przy raporcie bez formularza)."""
    if content is None:
        content = report.content or {}
    if fields is None:
        fields = FORMS.get(report.report_type, ())
    missing = []
    for field in fields:
        value = content.get(field.key)
        text = None
        if field.kind == "entity":
            labels = {
                "name": "firma",
                "registry_number": "numer z właściwego rejestru",
                "address": "siedziba i adres",
            }
            gaps = [labels[k] for k in labels if not (value or {}).get(k)]
            if gaps:
                text = f"{field.heading}: brak – {', '.join(gaps)} (uzupełnij w „Dane o firmie”)"
        elif field.kind == "person":
            if not value:
                text = f"{field.heading}: wybierz osobę"
            elif not value.get("verified"):
                text = f"{field.heading}: {value['name']} nie jest zweryfikowany(a)"
        elif field.kind == "dpo":
            dpo = value or {}
            if not dpo.get("name") or not (dpo.get("email") or dpo.get("phone")):
                text = (
                    f"{field.heading}: brak imienia i nazwiska albo kontaktu "
                    "(uzupełnij w „Dane o firmie”)"
                )
        elif field.kind == "times":
            if not (value or {}).get("occurred_at"):
                text = f"{field.heading}: brak momentu wystąpienia (uzupełnij w danych incydentu)"
        elif field.kind in ("changes", "request", "parent"):
            continue  # wyliczane albo ustalone poza formularzem
        elif (field.required and not value) or (
            field.required_if
            and content.get(field.required_if[0]) == field.required_if[1]
            and not value
        ):
            text = field.heading
        if text:
            missing.append(Gap(field.key, text, field.basis))
    return missing


def missing_fields(
    report: Report, content: dict | None = None, fields: tuple[Field, ...] | None = None
) -> list[str]:
    """Braki jako tekst (komunikat błędu, liczniki): „Czas trwania – art. 12 ust. 1 pkt 4 UKSC”."""
    return [str(gap) for gap in missing_items(report, content, fields)]


def save_content(db: Session, report: Report, *, by: User, data: dict[str, str]) -> None:
    """Zapisuje treść (szkic – może być niekompletna); przekazany raport – tylko do odczytu."""
    if report.submitted_at is not None:
        raise ValueError(
            "Raport przekazany – treść tylko do odczytu. Nowe informacje przekaż w uzupełnieniu "
            + (
                "– sukcesywnie (art. 33 ust. 4 RODO)"
                if report.report_type is ReportType.UODO
                else "(art. 12 ust. 5 UKSC)"
            )
        )
    if by.role not in (Role.KIEROWNIK, Role.PRACOWNIK):
        raise PermissionError("Raporty przygotowują Kierownik i Pracownik")
    fields = fields_for(db, report)
    if not fields:
        raise ValueError("Ten raport nie ma formularza")

    old = report.content or {}
    content: dict = {"secret": {}} | {k: old[k] for k in _KEPT if k in old}
    people = {u.id for u in eligible_people(db)}
    for field in fields:
        raw = (data.get(field.key) or "").strip()
        if field.kind == "person":
            if raw:
                if not raw.isdecimal() or int(raw) not in people:
                    raise ValueError("Wybierz osobę zweryfikowaną przez Kierownika (FR-17)")
                content[field.key] = {"user_id": int(raw)}
        elif field.kind == "choice":
            if raw and raw not in field.choices:
                raise ValueError(f"Nieprawidłowa odpowiedź: {field.heading}")
            content[field.key] = raw or None
        elif field.kind in ("text", "textarea", "changes"):
            key = "changes_note" if field.kind == "changes" else field.key
            raw = (data.get(key) or "").strip()
            if len(raw) > MAX_TEXT:
                raise ValueError(f"{field.heading}: najwyżej {MAX_TEXT} znaków")
            content[key] = raw or None
            if field.secret and data.get(f"secret_{field.key}") == "tak":
                content["secret"][field.key] = True
    for field in fields:  # pole zależne bez warunku – czyścimy, żeby nie zostały stare dane
        if field.required_if and content.get(field.required_if[0]) != field.required_if[1]:
            content[field.key] = None
            content["secret"].pop(field.key, None)
    report.content = refresh(db, report, content)
    db.flush()


def finalize_before_submit(db: Session, report: Report) -> None:
    """Przy oznaczeniu „przekazany”: aktualne dane + blokada niekompletnego raportu (decyzja 6)."""
    fields = fields_for(db, report)
    if not fields:
        return
    report.content = refresh(db, report, report.content or {})
    missing = missing_fields(report, fields=fields)
    if missing:
        raise ValueError("Raport niekompletny – brakuje: " + "; ".join(missing))


# --- tworzenie raportów na żądanie (decyzje autora nr 8 i 9) ---------------------------------


def _notification_submitted(db: Session, incident: Incident) -> Report | None:
    return db.scalars(
        select(Report).where(
            Report.incident_id == incident.id,
            Report.report_type == ReportType.NOTIFICATION,
            Report.submitted_at.is_not(None),
        )
    ).first()


def _require_ongoing(db: Session, incident: Incident, by: User) -> EntityType:
    if by.role not in (Role.KIEROWNIK, Role.PRACOWNIK):
        raise PermissionError("Raporty przygotowują Kierownik i Pracownik")
    entity_type = _entity_type(db)
    if entity_type is EntityType.WAZNY_PUBLICZNY:
        raise ValueError("Podmiot ważny publiczny nie przekazuje sprawozdań (art. 12c UKSC)")
    if incident.status in (IncidentStatus.ZAMKNIETY, IncidentStatus.ODRZUCONY):
        raise ValueError("Incydent zamknięty albo odrzucony")
    if _notification_submitted(db, incident) is None:
        raise ValueError("Najpierw przekaż zgłoszenie incydentu (art. 11 ust. 1 pkt 4a UKSC)")
    return entity_type


def add_interim_request(
    db: Session,
    incident: Incident,
    *,
    by: User,
    now: datetime,
    requested_at: datetime,
    due_at: datetime,
    scope: str = "",
) -> Report:
    """Wniosek CSIRT o sprawozdanie okresowe (art. 11 ust. 1 pkt 4b) → raport z terminem."""
    entity_type = _require_ongoing(db, incident, by)
    requested, due = to_utc(requested_at, "Wpływ wniosku"), to_utc(due_at, "Termin z wniosku")
    if requested > to_utc(now, "Teraz"):
        raise ValueError("Wpływ wniosku nie może być w przyszłości")
    if requested < incident.detected_at:
        raise ValueError("Wpływ wniosku nie może być wcześniejszy niż wykrycie incydentu")
    if due <= requested:
        raise ValueError("Termin z wniosku musi być późniejszy niż jego wpływ")
    interim_report_deadline(entity_type, requested_at=requested, requested_due_at=due)
    report = Report(
        incident_id=incident.id,
        report_type=ReportType.INTERIM,
        content={
            "request": {
                "requested_at": requested.isoformat(),
                "due_at": due.isoformat(),
                "scope": scope.strip()[:MAX_TEXT] or None,
            }
        },
    )
    db.add(report)
    db.flush()
    return report


def can_add_progress(db: Session, incident: Incident) -> bool:
    """Przycisk „sprawozdanie z postępu”: zgłoszenie przekazane, obsługa trwa, końcowego jeszcze
    nie przekazano i nie ma już sprawozdania z postępu (art. 12b ust. 1)."""
    if _entity_type(db) is EntityType.WAZNY_PUBLICZNY or incident.status in (
        IncidentStatus.ZAMKNIETY,
        IncidentStatus.ODRZUCONY,
    ):
        return False
    if _notification_submitted(db, incident) is None:
        return False
    reports = db.scalars(select(Report).where(Report.incident_id == incident.id)).all()
    if any(r.report_type is ReportType.PROGRESS for r in reports):
        return False
    return not any(r.report_type is ReportType.FINAL and r.submitted_at for r in reports)


def can_add_interim(db: Session, incident: Incident) -> bool:
    """Formularz wniosku CSIRT: zgłoszenie przekazane, obsługa trwa, nie podmiot z art. 12c."""
    return (
        _entity_type(db) is not EntityType.WAZNY_PUBLICZNY
        and incident.status not in (IncidentStatus.ZAMKNIETY, IncidentStatus.ODRZUCONY)
        and _notification_submitted(db, incident) is not None
    )


def add_progress_report(db: Session, incident: Incident, *, by: User) -> Report:
    """Sprawozdanie z postępu – obsługa nie kończy się w terminie końcowego (art. 12b ust. 1)."""
    _require_ongoing(db, incident, by)
    if not can_add_progress(db, incident):
        raise ValueError("Sprawozdanie z postępu już istnieje albo nie jest potrzebne")
    report = Report(incident_id=incident.id, report_type=ReportType.PROGRESS)
    db.add(report)
    db.flush()
    return report
