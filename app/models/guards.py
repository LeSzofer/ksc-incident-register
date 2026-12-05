"""Reguły sprawdzane przed każdym zapisem do bazy (before_flush) – jedno miejsce dla tabel.

- dziennik zmian tylko do dopisywania (art. 10 ust. 6 UKSC),
- kont użytkowników nie usuwa się – dezaktywuje (wpisy dziennika muszą wskazywać autora),
- tekst dłuższy niż kolumna → czytelny błąd zamiast awarii bazy,
- sektor i podsektor profilu muszą pochodzić z właściwego załącznika do UKSC.
"""

from sqlalchemy import String, event, inspect
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.entity import Entity
from app.models.user import User
from app.services.sectors import Annex, validate_sector


def _check_lengths(obj) -> None:
    for column in inspect(obj).mapper.columns:
        limit = column.type.length if isinstance(column.type, String) else None
        value = getattr(obj, column.key, None)
        if limit and isinstance(value, str) and len(value) > limit:
            raise ValueError(f"Pole „{column.key}”: maksymalnie {limit} znaków (jest {len(value)})")


@event.listens_for(Session, "before_flush")
def _guards(session: Session, _context, _instances) -> None:
    if any(isinstance(o, AuditLog) for o in [*session.dirty, *session.deleted]):
        raise PermissionError("Dziennik zmian jest tylko do dopisywania")
    if any(isinstance(o, User) for o in session.deleted):
        raise PermissionError("Kont nie usuwa się – dezaktywuj konto (is_active = False)")
    for obj in [*session.new, *session.dirty]:
        _check_lengths(obj)
        if isinstance(obj, Entity) and obj.sector:
            validate_sector(Annex(obj.annex), obj.sector, obj.subsector)
