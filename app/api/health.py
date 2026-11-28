"""Healthcheck.

- `/health`       – liveness: proces działa (bez dotykania bazy),
- `/health/ready` – readiness: aplikacja ma połączenie z bazą.

Odpowiedzi nie ujawniają szczegółów błędu (np. adresu bazy) – trafiają one tylko do logu.
"""

import logging

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:  # noqa: B008
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Brak połączenia z bazą danych")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "error"}
    return {"status": "ok", "database": "ok"}
