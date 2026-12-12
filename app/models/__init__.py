"""Modele ORM. Encje z docs/PLAN.md sekcja 6 dochodzą w etapie 2 (migracje Alembic).

Każdy nowy moduł z modelami trzeba zaimportować tutaj, żeby Alembic widział jego tabele.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Jawne nazwy ograniczeń – migracje Alembic są wtedy powtarzalne i czytelne.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# rejestracja modeli w Base.metadata (Alembic); import na końcu, bo modele dziedziczą z Base
from app.models import guards  # noqa: E402, F401 – reguły przed zapisem (rejestracja)
from app.models.audit import AuditLog  # noqa: E402
from app.models.entity import Entity  # noqa: E402
from app.models.incident import (  # noqa: E402
    Incident,
    IncidentCounter,
    IncidentNote,
    StatusTransition,
)
from app.models.report import ClassificationAssessment, Report  # noqa: E402
from app.models.session import UserSession  # noqa: E402
from app.models.user import Role, User  # noqa: E402

__all__ = [
    "AuditLog",
    "Base",
    "ClassificationAssessment",
    "Entity",
    "Incident",
    "IncidentCounter",
    "IncidentNote",
    "Report",
    "Role",
    "StatusTransition",
    "User",
    "UserSession",
]
