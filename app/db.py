"""Połączenie z bazą danych (SQLAlchemy 2).

Silnik tworzony jest leniwie przy pierwszym użyciu, żeby import aplikacji
(np. w testach jednostkowych) nie wymagał działającej bazy.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping – wykrywa zerwane połączenia; connect_timeout – nie wisi, gdy baza milczy
    return create_engine(
        get_settings().database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5}
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Zależność FastAPI: jedna sesja na żądanie, zawsze zamykana."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
