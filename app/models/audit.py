"""Dziennik zmian – kto, kiedy, co (art. 10 ust. 4 i 6 UKSC, FR-10; moduł 3d).

Zapis jest automatyczny: po każdym `flush` sesji każdy dodany, zmieniony i usunięty rekord
(poza samym dziennikiem i licznikiem numerów) trafia do `audit_log` z różnicą wartości.
Użytkownika ustawia warstwa żądań: `session.info["user_id"] = ...` (moduł 4).
"""

from datetime import date, datetime
from enum import Enum

from sqlalchemy import DateTime, ForeignKey, String, event, func, insert, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.models import Base

_MASKED = {"password_hash", "pin_hash"}  # w dzienniku tylko informacja, że się zmieniło
_NOT_TRACKED = {"audit_log", "incident_counter"}


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))  # None = system
    action: Mapped[str] = mapped_column(String(10))  # INSERT / UPDATE / DELETE
    table_name: Mapped[str] = mapped_column(String(50))
    record_id: Mapped[int | None]
    changes: Mapped[dict] = mapped_column(JSONB)  # {pole: [przed, po]}


def _json(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def _changes(obj, only_modified: bool) -> dict:
    changes = {}
    for attr in inspect(obj).mapper.column_attrs:
        history = inspect(obj).attrs[attr.key].history
        if only_modified and not history.has_changes():
            continue
        before = history.deleted[0] if history.deleted else None
        after = (history.added or history.unchanged or [None])[0]
        if attr.key in _MASKED:
            before, after = ("***" if before else None), ("***" if after else None)
        changes[attr.key] = [_json(before), _json(after)]
    return changes


@event.listens_for(Session, "before_flush")
def _protect_audit_log(session: Session, _context, _instances) -> None:
    if any(isinstance(o, AuditLog) for o in [*session.dirty, *session.deleted]):
        raise PermissionError("Dziennik zmian jest tylko do dopisywania")


@event.listens_for(Session, "after_flush")
def _write_audit_log(session: Session, _context) -> None:
    rows = []
    for action, objects, only_modified in (
        ("INSERT", session.new, False),
        ("UPDATE", session.dirty, True),
        ("DELETE", session.deleted, False),
    ):
        for obj in objects:
            table = obj.__table__.name
            if table in _NOT_TRACKED:
                continue
            changes = _changes(obj, only_modified)
            if action == "UPDATE" and not changes:
                continue
            rows.append(
                {
                    "user_id": session.info.get("user_id"),
                    "action": action,
                    "table_name": table,
                    "record_id": getattr(obj, "id", None),
                    "changes": changes,
                }
            )
    if rows:  # przez połączenie – w trakcie flush nie wolno dodawać obiektów do sesji
        session.connection().execute(insert(AuditLog), rows)
