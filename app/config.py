"""Konfiguracja aplikacji – wyłącznie ze zmiennych środowiskowych (NFR-02).

Wartości są czytane z otoczenia procesu albo z pliku `.env` (lokalnie, poza repozytorium).
Wzór wszystkich zmiennych: `.env.example`.
"""

from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", description="development | test | production")
    app_timezone: str = Field(default="Europe/Warsaw", description="Strefa wyświetlania czasu")

    # Połączenie z PostgreSQL. Te same zmienne czyta kontener bazy (docker-compose.yml),
    # więc hasło jest zdefiniowane w jednym miejscu.
    postgres_host: str = "127.0.0.1"  # nie "localhost": na Windows ::1 (IPv6) zawiesza połączenie
    postgres_port: int = 5432
    postgres_db: str = "ksc"
    postgres_user: str = "ksc"
    postgres_password: SecretStr

    # ciasteczko sesji tylko po HTTPS; przeglądarki traktują http://localhost jak bezpieczne,
    # więc lokalnie też działa. false – tylko gdy aplikacja jest dostępna po zwykłym HTTP z sieci
    session_cookie_secure: bool = True

    # adresy, pod którymi wolno otwierać aplikację (nagłówek Host), po przecinku – obca domena
    # skierowana na 127.0.0.1 (DNS rebinding) dostaje odmowę
    allowed_hosts: str = "localhost,127.0.0.1"

    @property
    def database_url(self) -> URL:
        """URL połączenia budowany przez SQLAlchemy – znaki specjalne w haśle są escapowane."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)


@lru_cache
def get_settings() -> Settings:
    """Jedna instancja ustawień na proces (w testach można ją podmienić)."""
    return Settings()
