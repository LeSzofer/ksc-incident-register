# Changelog

Format oparty na [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/), wersjonowanie zgodne z [SemVer](https://semver.org/lang/pl/).

## [Unreleased]

### Added
- Opis projektu (README), plan projektu z wymaganiami i harmonogramem (docs/PLAN.md).
- Licencja MIT, .gitignore.
- Szkielet aplikacji FastAPI: konfiguracja ze zmiennych środowiskowych, połączenie z PostgreSQL (SQLAlchemy 2), Alembic, healthcheck `/health` i `/health/ready`.
- Docker Compose (aplikacja + PostgreSQL 16), `.env.example`.
- CI w GitHub Actions: ruff i pytest.
