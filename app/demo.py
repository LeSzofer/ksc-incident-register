"""Dane demonstracyjne (FR-19): fikcyjny podmiot EnergoSieć Testowa z `testdata/demo.json`.

Uruchomienie (pusta baza, po migracjach):  python -m app.demo
W Dockerze:  docker compose exec app python -m app.demo

Momenty są liczone względem „teraz”, żeby na pulpicie zawsze był incydent z przekroczonym
terminem i incydent z terminem w toku. Konta dostają hasła jednorazowe (losowe, pokazywane raz
w terminalu, zmiana przy pierwszym logowaniu) – w repozytorium nie ma żadnych haseł.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Entity, Report, Role, User
from app.models.entity import SizeCategory
from app.services.auth import generate_one_time_password, hash_password
from app.services.breach import record_breach
from app.services.deadlines import EntityType, ReportType
from app.services.incident_workflow import IncidentStatus, TransitionRequest
from app.services.incidents import change_status, classify, mark_submitted, register_incident
from app.services.report_content import refresh

DEMO_FILE = Path(__file__).resolve().parent.parent / "testdata" / "demo.json"


def load_demo(session: Session, now: datetime, data: dict | None = None) -> dict[str, str]:
    """Wypełnia pustą bazę danymi demo (bez commit). Zwraca login → hasło jednorazowe."""
    if session.get(Entity, 1) is not None or session.scalars(select(User)).first():
        raise RuntimeError("Baza nie jest pusta – dane demonstracyjne ładuje się tylko do czystej")
    data = data or json.loads(DEMO_FILE.read_text(encoding="utf-8"))

    def ago(hours: float) -> datetime:
        return now - timedelta(hours=hours)

    entity = dict(data["podmiot"])
    entity["entity_type"] = EntityType[entity["entity_type"]]
    entity["size_category"] = SizeCategory[entity["size_category"]]
    session.add(Entity(**entity))

    users, passwords = {}, {}
    domain = entity["email"].split("@")[1]
    for row in data["uzytkownicy"]:
        fields = {k: v for k, v in row.items() if k != "zweryfikowany"}
        passwords[row["login"]] = generate_one_time_password()
        users[row["login"]] = User(
            **fields | {"role": Role[row["role"]]},
            email=f"{row['login']}@{domain}",
            password_hash=hash_password(passwords[row["login"]]),
            must_change_password=True,
        )
    session.add_all(users.values())
    session.flush()
    manager = next(u for u in users.values() if u.role is Role.KIEROWNIK)
    for row in data["uzytkownicy"]:
        if row["zweryfikowany"]:
            users[row["login"]].verified_at, users[row["login"]].verified_by_id = now, manager.id
    session.info["user_id"] = next(u for u in users.values() if u.role is Role.PRACOWNIK).id

    for item in data["incydenty"]:
        occurred = item.get("wystapilo_h_temu")
        incident = register_incident(
            session,
            title=item["title"],
            description=item.get("description", ""),
            detected_at=ago(item["wykryto_h_temu"]),
            occurred_at=ago(occurred) if occurred is not None else None,
        )
        for step in item["kroki"]:
            at = ago(step["h_temu"])
            if "status" in step:
                request = TransitionRequest(rejection_reason=step.get("powod"))
                change_status(session, incident, IncidentStatus[step["status"]], request, at=at)
            elif "klasyfikacja" in step:
                classify(session, incident, **step["klasyfikacja"], at=at)
            elif "przekazano" in step:
                report = session.scalars(
                    select(Report).where(
                        Report.incident_id == incident.id,
                        Report.report_type == ReportType[step["przekazano"]],
                    )
                ).one()
                content = {  # osoby w pliku jako loginy
                    key: {"user_id": users[value].id} if key in ("reporter", "contact") else value
                    for key, value in step.get("tresc", {}).items()
                }
                report.content = refresh(session, report, content)
                mark_submitted(session, report, at=at, reference_number=step["nr"])
            elif "naruszenie" in step:
                record_breach(
                    session, incident, breach="tak", found_at=at, now=now, **step["naruszenie"]
                )
            else:
                raise ValueError(f"Nieznany krok w danych demo: {step}")
        if "opiekun" in item:
            incident.owner_id = users[item["opiekun"]].id
    session.flush()
    return passwords


if __name__ == "__main__":
    from app.db import get_sessionmaker

    with get_sessionmaker()() as db:
        created = load_demo(db, datetime.now(UTC))
        db.commit()
    print("Załadowano dane demonstracyjne (fikcyjna EnergoSieć Testowa) z testdata/demo.json.")
    print("Hasła jednorazowe – pokazywane tylko teraz, zmiana przy pierwszym logowaniu:")
    for login, password in created.items():
        print(f"  {login:<10} {password}")
