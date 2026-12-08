"""„Dane o firmie” – profil podmiotu dla Kierownika i Pracownika (FR-02; moduł 6a).

Kierownik uzupełnia i zmienia (decyzja autora: dane podmiotu edytuje Kierownik i Administrator
z rejestracją zmian); Pracownik tylko ogląda. Nazwę, adres siedziby i NIP zmienia Administrator.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import check_csrf, current_session, render, require_role
from app.db import get_db
from app.models import Entity, Role, UserSession
from app.services.entity_profile import (
    CSIRT_HINTS,
    ENTITY_TYPE_NAMES,
    SECTOR_CHOICES,
    SIZE_NAMES,
    save_manager_profile,
    sector_choice_index,
)

router = APIRouter(
    prefix="/podmiot",
    include_in_schema=False,
    dependencies=[Depends(require_role(Role.KIEROWNIK, Role.PRACOWNIK))],
)

Db = Annotated[Session, Depends(get_db)]
Sess = Annotated[UserSession, Depends(current_session)]
Text = Annotated[str, Form()]
FIELDS = (
    "registry_number",
    "regon",
    "regulated_activity_number",
    "correspondence_address",
    "e_delivery_address",
    "email",
    "phone",
    "entity_type",
    "sector_choice",
    "entity_kind",
    "size_category",
    "competent_csirt",
    "dpo_name",
    "dpo_email",
    "dpo_phone",
)


def _page(request, session, entity, *, form=None, status_code=200, error=None, info=""):
    if form is None and entity is not None:
        form = {f: getattr(entity, f, None) or "" for f in FIELDS if f != "sector_choice"}
        form["entity_type"] = entity.entity_type.value if entity.entity_type else ""
        form["size_category"] = entity.size_category.value if entity.size_category else ""
        index = sector_choice_index(entity)
        form["sector_choice"] = "" if index is None else str(index)
        form["is_critical_entity"] = entity.is_critical_entity
    return render(
        request,
        "entity/profile.html",
        session,
        status_code=status_code,
        profile=entity,
        form=form or {},
        editable=session.user.role is Role.KIEROWNIK,
        entity_types=ENTITY_TYPE_NAMES,
        sizes=SIZE_NAMES,
        sector_choices=list(enumerate(SECTOR_CHOICES)),
        csirt_hints=CSIRT_HINTS,
        error=error,
        info=info,
    )


@router.get("")
def profile_page(request: Request, db: Db, session: Sess, info: str = ""):
    return _page(request, session, db.get(Entity, 1), info=info)


@router.post("", dependencies=[Depends(check_csrf)])
async def profile_submit(request: Request, db: Db, session: Sess):
    data = await request.form()
    form = {f: str(data.get(f, "")) for f in FIELDS}
    form["is_critical_entity"] = data.get("is_critical_entity") == "tak"
    try:
        save_manager_profile(db, by=session.user, **form)
    except PermissionError as error:
        return _page(
            request,
            session,
            db.get(Entity, 1),
            status_code=status.HTTP_403_FORBIDDEN,
            error=str(error),
        )
    except ValueError as error:
        db.rollback()
        return _page(
            request,
            session,
            db.get(Entity, 1),
            form=form,
            status_code=status.HTTP_400_BAD_REQUEST,
            error=str(error),
        )
    db.commit()
    return RedirectResponse("/podmiot?info=zapisano", status.HTTP_303_SEE_OTHER)
