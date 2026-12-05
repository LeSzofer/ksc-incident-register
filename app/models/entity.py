"""Profil podmiotu – dokładnie jeden rekord na instalację (docs/PLAN.md: FR-02, model danych).

Część Administratora: nazwa, adres siedziby, NIP.
Część Kierownika (do raportowania): pola z wykazu podmiotów (art. 7 ust. 2 UKSC, bez adresów IP,
domen i PESEL), numer z właściwego rejestru (art. 12 ust. 1 pkt 1 UKSC), typ i sektor podmiotu,
właściwy CSIRT, kategoria wielkości, inspektor ochrony danych (RODO art. 33 ust. 3 lit. b).
Pola Kierownika są puste, dopóki ich nie uzupełni.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.models import Base
from app.services.deadlines import EntityType
from app.services.identifiers import normalize_nip, normalize_regon


class SizeCategory(StrEnum):
    """Kategoria wielkości wg zał. I do rozporządzenia 651/2014 (art. 7 ust. 2 pkt 13 UKSC)."""

    MIKRO = "MIKRO"
    MALA = "MALA"
    SREDNIA = "SREDNIA"
    DUZA = "DUZA"


class Entity(Base):
    __tablename__ = "entity"
    # jeden podmiot na instalację (aplikacja uniwersalna: jedna instalacja = jeden podmiot)
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("annex IN (1, 2)", name="annex_1_or_2"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)

    # --- Administrator ---
    name: Mapped[str] = mapped_column(String(300))
    address: Mapped[str] = mapped_column(String(500))  # adres siedziby
    nip: Mapped[str] = mapped_column(String(10))

    # --- Kierownik ---
    registry_number: Mapped[str | None] = mapped_column(String(50))  # np. KRS
    regon: Mapped[str | None] = mapped_column(String(14))
    regulated_activity_number: Mapped[str | None] = mapped_column(String(100))
    correspondence_address: Mapped[str | None] = mapped_column(String(500))
    e_delivery_address: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(30))
    entity_type: Mapped[EntityType | None] = mapped_column(
        Enum(EntityType, native_enum=False, create_constraint=True)
    )
    annex: Mapped[int | None]  # 1 albo 2 – załącznik do UKSC
    sector: Mapped[str | None] = mapped_column(String(200))
    subsector: Mapped[str | None] = mapped_column(String(200))
    entity_kind: Mapped[str | None] = mapped_column(String(1000))  # rodzaj podmiotu (kol. III)
    size_category: Mapped[SizeCategory | None] = mapped_column(
        Enum(SizeCategory, native_enum=False, create_constraint=True)
    )
    is_critical_entity: Mapped[bool] = mapped_column(default=False)
    # shortcut: CSIRT jako tekst; słownik CSIRT (FR-02) gdy powstanie formularz profilu
    competent_csirt: Mapped[str | None] = mapped_column(String(100))
    dpo_name: Mapped[str | None] = mapped_column(String(200))  # IOD albo punkt kontaktowy
    dpo_email: Mapped[str | None] = mapped_column(String(254))
    dpo_phone: Mapped[str | None] = mapped_column(String(30))

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @validates("nip")
    def _check_nip(self, _key: str, value: str) -> str:
        return normalize_nip(value)

    @validates("regon")
    def _check_regon(self, _key: str, value: str | None) -> str | None:
        return normalize_regon(value) if value else None
