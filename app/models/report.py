"""Ocena klasyfikacji i raporty incydentu (docs/PLAN.md: FR-03, FR-06, FR-06a; moduł 3c)."""

from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base
from app.services.deadlines import ReportType


class ClassificationAssessment(Base):
    """Ocena wg kryteriów art. 11 ust. 4 UKSC – każda (re)klasyfikacja to nowy wpis."""

    __tablename__ = "classification_assessment"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident.id"), index=True)
    affected_users: Mapped[int | None]  # pkt 1 – liczba użytkowników
    impact_duration_minutes: Mapped[int | None]  # pkt 2 – czas oddziaływania
    geographic_scope: Mapped[str | None] = mapped_column(String(500))  # pkt 3 – zasięg
    sector_factors: Mapped[str | None] = mapped_column(Text)  # pkt 4 – czynniki sektorowe
    is_serious: Mapped[bool]  # wynik oceny
    justification: Mapped[str] = mapped_column(Text)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Report(Base):
    """Raport do CSIRT. Termin i stan liczy silnik terminów – tu tylko fakty (kiedy przekazano)."""

    __tablename__ = "report"
    __table_args__ = (
        # raporty pojedyncze – co najwyżej jeden danego typu; okresowe i uzupełnienia – wiele
        Index(
            "uq_report_incident_type_single",
            "incident_id",
            "report_type",
            unique=True,
            postgresql_where=text("report_type NOT IN ('INTERIM', 'SUPPLEMENT')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incident.id"), index=True)
    report_type: Mapped[ReportType] = mapped_column(
        Enum(ReportType, native_enum=False, create_constraint=True)
    )
    not_applicable: Mapped[bool] = mapped_column(default=False)
    content: Mapped[dict] = mapped_column(JSONB, default=dict)  # pola wg szablonu (moduł 6)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reference_number: Mapped[str | None] = mapped_column(String(100))  # nr z systemu art. 46
    parent_report_id: Mapped[int | None] = mapped_column(ForeignKey("report.id"))  # uzupełnienie
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
