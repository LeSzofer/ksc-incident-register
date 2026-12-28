"""Profil podmiotu – część Kierownika („Dane o firmie”; FR-02, moduł 6a).

Pola z wykazu podmiotów (art. 7 ust. 2 UKSC – bez adresów IP, domen i PESEL), numer
z właściwego rejestru (art. 12 ust. 1 pkt 1 – dane podmiotu we wczesnym ostrzeżeniu), typ
i sektor podmiotu, właściwy CSIRT, inspektor ochrony danych. Nazwę, adres siedziby i NIP
wpisuje Administrator (moduł 4c1). Zapisuje tylko Kierownik; zmiany trafiają do dziennika.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import Entity, Role, User
from app.models.entity import SizeCategory
from app.services.deadlines import EntityType
from app.services.sectors import SECTORS, Annex

ENTITY_TYPE_NAMES = {
    EntityType.KLUCZOWY: "Podmiot kluczowy",
    EntityType.WAZNY: "Podmiot ważny",
    EntityType.WAZNY_PUBLICZNY: "Podmiot ważny będący podmiotem publicznym (art. 12c)",
    EntityType.DOSTAWCA_USLUG_ZAUFANIA: "Dostawca usług zaufania (art. 11 ust. 1a)",
}
SIZE_NAMES = {
    SizeCategory.MIKRO: "mikroprzedsiębiorca",
    SizeCategory.MALA: "mały przedsiębiorca",
    SizeCategory.SREDNIA: "średni przedsiębiorca",
    SizeCategory.DUZA: "przekracza kryteria średniego przedsiębiorcy",
}
# podpowiedzi – adresat do czasu zdolności CSIRT sektorowego: art. 44 noweli (Dz. U. 2026 poz. 252)
CSIRT_HINTS = ("CSIRT sektorowy", "CSIRT NASK", "CSIRT GOV", "CSIRT MON")


@dataclass(frozen=True)
class SectorChoice:
    """Jedna pozycja listy „sektor / podsektor” (załącznik ustala się z wyboru)."""

    annex: Annex
    sector: str
    subsector: str | None

    @property
    def label(self) -> str:
        return f"{self.sector} – {self.subsector}" if self.subsector else self.sector


SECTOR_CHOICES = tuple(
    SectorChoice(s.annex, s.name, sub) for s in SECTORS for sub in (s.subsectors or (None,))
)


def sector_choice_index(entity: Entity | None) -> int | None:
    if entity is None or not entity.sector:
        return None
    for index, choice in enumerate(SECTOR_CHOICES):
        if (choice.annex, choice.sector, choice.subsector) == (
            entity.annex,
            entity.sector,
            entity.subsector,
        ):
            return index
    return None


def _text(value: str) -> str | None:
    return value.strip() or None


def save_manager_profile(
    db: Session,
    *,
    by: User,
    registry_number: str = "",
    regon: str = "",
    regulated_activity_number: str = "",
    correspondence_address: str = "",
    e_delivery_address: str = "",
    email: str = "",
    phone: str = "",
    entity_type: str = "",
    sector_choice: str = "",
    entity_kind: str = "",
    size_category: str = "",
    is_critical_entity: bool = False,
    competent_csirt: str = "",
    dpo_name: str = "",
    dpo_email: str = "",
    dpo_phone: str = "",
) -> Entity:
    """Zapisuje część Kierownika; puste pole = brak danych (raport pokaże „do uzupełnienia”)."""
    if by.role is not Role.KIEROWNIK:
        raise PermissionError("Dane o firmie uzupełnia Kierownik")
    entity = db.get(Entity, 1)
    if entity is None:
        raise ValueError("Najpierw Administrator wpisuje nazwę, adres siedziby i NIP podmiotu")
    for label, value in (("E-mail podmiotu", email), ("E-mail inspektora", dpo_email)):
        if value.strip() and "@" not in value:
            raise ValueError(f"{label}: nieprawidłowy adres")
    if entity_type and entity_type not in EntityType.__members__:
        raise ValueError("Nieznany typ podmiotu")
    if size_category and size_category not in SizeCategory.__members__:
        raise ValueError("Nieznana kategoria wielkości")
    choice = None
    if sector_choice:
        if not sector_choice.isdecimal() or int(sector_choice) >= len(SECTOR_CHOICES):
            raise ValueError("Nieznany sektor")
        choice = SECTOR_CHOICES[int(sector_choice)]

    entity.registry_number = _text(registry_number)
    entity.regon = _text(regon)  # suma kontrolna – walidator w modelu
    entity.regulated_activity_number = _text(regulated_activity_number)
    entity.correspondence_address = _text(correspondence_address)
    entity.e_delivery_address = _text(e_delivery_address)
    entity.email = _text(email)
    entity.phone = _text(phone)
    entity.entity_type = EntityType(entity_type) if entity_type else None
    entity.annex = int(choice.annex) if choice else None
    entity.sector = choice.sector if choice else None
    entity.subsector = choice.subsector if choice else None
    entity.entity_kind = _text(entity_kind)
    entity.size_category = SizeCategory(size_category) if size_category else None
    entity.is_critical_entity = is_critical_entity
    entity.competent_csirt = _text(competent_csirt)
    entity.dpo_name = _text(dpo_name)
    entity.dpo_email = _text(dpo_email)
    entity.dpo_phone = _text(dpo_phone)
    db.flush()  # sektor z właściwego załącznika i długości pól – reguły przed zapisem (guards)
    return entity
