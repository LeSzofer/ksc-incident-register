"""Dane demonstracyjne (FR-19, moduł 3e): fikcyjny podmiot EnergoSieć Testowa i 3 incydenty.

Uruchomienie (pusta baza, po migracjach):  python -m app.demo
W Dockerze:  docker compose exec app python -m app.demo

Momenty są liczone względem „teraz”, żeby na pulpicie zawsze był incydent z przekroczonym
terminem i incydent z terminem w toku. Wszystkie dane są fikcyjne.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entity, Report, Role, User
from app.models.entity import SizeCategory
from app.services.deadlines import EntityType, ReportType
from app.services.incident_workflow import IncidentStatus, TransitionRequest
from app.services.incidents import change_status, classify, mark_submitted, register_incident

# shortcut: konta demo bez hasła (skrót „!” nie pasuje do żadnego hasła) – hasła w module 4
_UNUSABLE_HASH = "!"


def _user(login: str, role: Role, first: str, last: str, phone: str) -> User:
    return User(
        login=login,
        password_hash=_UNUSABLE_HASH,
        role=role,
        first_name=first,
        last_name=last,
        phone=phone,
        email=f"{login}@energosiec.example",
    )


def load_demo(session: Session, now: datetime) -> None:
    """Wypełnia pustą bazę danymi demonstracyjnymi (bez commit – robi to wywołujący)."""
    if session.get(Entity, 1) is not None or session.scalars(select(User)).first():
        raise RuntimeError("Baza nie jest pusta – dane demonstracyjne ładuje się tylko do czystej")

    session.add(
        Entity(
            name="EnergoSieć Testowa sp. z o.o.",
            address="ul. Przykładowa 1, 00-001 Warszawa",
            nip="1234563218",
            regon="123456785",
            registry_number="0000123456",
            entity_type=EntityType.KLUCZOWY,
            annex=1,
            sector="Energia",
            subsector="Energia elektryczna",
            entity_kind="Operator systemu dystrybucyjnego energii elektrycznej",
            size_category=SizeCategory.DUZA,
            is_critical_entity=True,
            competent_csirt="CSIRT sektorowy – energia",
            email="cyber@energosiec.example",
            phone="+48 22 000 00 00",
            dpo_name="Inspektor Ochrony Danych",
            dpo_email="iod@energosiec.example",
        )
    )
    admin = _user("admin", Role.ADMIN, "Adam", "Administrator", "+48 22 000 00 10")
    manager = _user("kierownik", Role.KIEROWNIK, "Katarzyna", "Kierownik", "+48 22 000 00 11")
    worker = _user("pracownik", Role.PRACOWNIK, "Piotr", "Pracownik", "+48 22 000 00 12")
    session.add_all([admin, manager, worker])
    session.flush()
    for user in (manager, worker):
        user.verified_at, user.verified_by_id = now, manager.id
    session.info["user_id"] = worker.id

    def ago(hours: float) -> datetime:
        return now - timedelta(hours=hours)

    # 1. Rekonesans w sieci OT → modyfikacja logiki PLC: poważny rozpoznany po 72 h (przekroczony)
    plc = register_incident(
        session,
        title="Rekonesans w sieci OT i modyfikacja logiki sterownika PLC w GPZ",
        detected_at=ago(96),
        description="SIEM wykrył skanowanie z zainfekowanego urządzenia; po 3 dobach wykryto "
        "zmianę logiki PLC w głównym punkcie zasilającym.",
    )
    change_status(session, plc, IncidentStatus.ANALIZA, TransitionRequest(), at=ago(95))
    classify(
        session,
        plc,
        is_serious=True,
        justification="Ingerencja w sterowanie siecią dystrybucyjną – ryzyko przerw w dostawach",
        geographic_scope="GPZ Testowo i zasilane z niego stacje",
        at=ago(20),
    )
    change_status(session, plc, IncidentStatus.OBSLUGA, TransitionRequest(), at=ago(19))
    plc.owner_id = worker.id

    # 2. Ransomware na serwerze SCADA: wczesne ostrzeżenie przekazane, zgłoszenie w toku
    scada = register_incident(
        session,
        title="Ransomware na serwerze SCADA",
        detected_at=ago(10),
        occurred_at=ago(11),
        description="Zaszyfrowane pliki na serwerze nadzoru; sterowanie przejęte ręcznie.",
    )
    change_status(session, scada, IncidentStatus.ANALIZA, TransitionRequest(), at=ago(9.5))
    classify(
        session,
        scada,
        is_serious=True,
        justification="Utrata nadzoru nad siecią – ok. 20 000 odbiorców",
        affected_users=20000,
        impact_duration_minutes=240,
        at=ago(9),
    )
    warning = session.scalars(
        select(Report).where(
            Report.incident_id == scada.id, Report.report_type == ReportType.EARLY_WARNING
        )
    ).one()
    mark_submitted(session, warning, at=ago(8), reference_number="DEMO/2026/0001")
    change_status(session, scada, IncidentStatus.OBSLUGA, TransitionRequest(), at=ago(7))
    scada.owner_id = worker.id

    # 3. Fałszywy alarm: test zasilania awaryjnego
    ups = register_incident(
        session, title="Alarm z zasilacza UPS w stacji GPZ", detected_at=ago(48)
    )
    change_status(
        session,
        ups,
        IncidentStatus.ODRZUCONY,
        TransitionRequest(rejection_reason="Planowany test zasilania awaryjnego"),
        at=ago(47),
    )
    session.flush()


if __name__ == "__main__":
    from app.db import get_sessionmaker

    with get_sessionmaker()() as db:
        load_demo(db, datetime.now(UTC))
        db.commit()
    print("Załadowano dane demonstracyjne: EnergoSieć Testowa, 3 użytkowników, 3 incydenty.")
