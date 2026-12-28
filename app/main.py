"""Punkt wejścia aplikacji FastAPI."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __doc__ as app_description
from app.api import admin, audit, auth, entity, health, incidents, manager
from app.api.deps import (
    LoginRequired,
    SetupRequired,
    current_session,
    current_user,
    get_now,
    render,
    templates,
)
from app.config import get_settings
from app.db import get_db
from app.models import Role, User, UserSession
from app.services.register import TABS, in_tab, list_incidents, time_left

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent

# NFR-05. Tylko własne skrypty i style (bez wstawek w HTML), strona nie da się osadzić w ramce,
# przeglądarka nie zgaduje typu pliku, adres strony nie wycieka dalej, nic nie trafia do cache.
# HSTS ustawia serwer z TLS przed aplikacją – sama aplikacja działa po HTTP na 127.0.0.1.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
}


# najdłuższy formularz (wszystkie pola raportu po 10 000 znaków) mieści się z zapasem
MAX_BODY_BYTES = 2 * 1024 * 1024

ERROR_PAGES = {
    400: ("Nieprawidłowe żądanie", ""),
    403: ("Brak uprawnień", ""),
    404: ("Nie ma takiej strony", "Sprawdź adres albo wróć do strony głównej."),
    405: ("Niedozwolona operacja", "Tej strony nie można otworzyć w ten sposób."),
    409: ("Dane zmieniły się w międzyczasie", "Ktoś zapisał to samo – odśwież stronę."),
    413: ("Za duże żądanie", "Wysłano więcej danych, niż przyjmuje aplikacja."),
    422: ("Niepełne lub nieprawidłowe dane", "Wróć do formularza i uzupełnij pola."),
    500: ("Błąd aplikacji", "Nic nie zapisano. Spróbuj ponownie, a gdy się powtarza – zgłoś to."),
}


class BodyLimitMiddleware:
    """Przerywa czytanie żądania po MAX_BODY_BYTES – także przed zalogowaniem i bez podanej
    długości, żeby duże żądanie nie zajęło pamięci serwera."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        size = 0

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                raise StarletteHTTPException(413)
            return message

        await self.app(scope, limited_receive if scope["type"] == "http" else receive, send)


def _go_to(request: Request, url: str) -> Response:
    """Przeglądarka – przekierowanie; zapytanie z JavaScriptu (fetch) – sam kod 401."""
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url, status_code=303)
    return Response(status_code=401)


def create_app() -> FastAPI:
    # dokumentacja OpenAPI wyłączona: aplikacja ma strony, nie publiczne API (mniej do ataku)
    app = FastAPI(
        title="KSC Incident Register",
        description=app_description,
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(audit.router)
    app.include_router(admin.router)
    app.include_router(manager.router)
    app.include_router(incidents.router)
    app.include_router(entity.router)

    app.add_middleware(BodyLimitMiddleware)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_settings().allowed_host_list)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
        """Przeglądarka – czytelna strona błędu; żądania z JavaScriptu – jak dotąd (JSON)."""
        if "text/html" not in request.headers.get("accept", ""):
            return await http_exception_handler(request, exc)
        title, detail = ERROR_PAGES.get(exc.status_code, ("Błąd", exc.detail))
        return templates.TemplateResponse(
            request,
            "error.html",
            {"title": title, "detail": exc.detail if exc.status_code in (400, 403) else detail},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _invalid_form(request: Request, exc: RequestValidationError) -> Response:
        if "text/html" not in request.headers.get("accept", ""):
            return await request_validation_exception_handler(request, exc)
        in_path = any(error["loc"][0] == "path" for error in exc.errors())  # np. /incydenty/abc
        return await _http_error(request, StarletteHTTPException(404 if in_path else 422))

    @app.exception_handler(DataError)
    async def _bad_value(request: Request, exc: DataError) -> Response:
        """Baza nie przyjęła wartości: znak NUL, liczba spoza zakresu."""
        detail = "Podano wartość, której nie da się zapisać lub wyszukać."
        return await _http_error(request, StarletteHTTPException(400, detail))

    @app.exception_handler(IntegrityError)
    async def _conflict(request: Request, exc: IntegrityError) -> Response:
        """Dwa równoczesne zapisy tego samego (np. dwa konta z tym samym loginem)."""
        logger.warning("Konflikt zapisu w bazie: %s", type(exc.orig).__name__)
        return await _http_error(request, StarletteHTTPException(409))

    @app.exception_handler(Exception)
    async def _crash(request: Request, exc: Exception) -> Response:
        """Szczegóły tylko w logu serwera; ta odpowiedź omija middleware, więc nagłówki tutaj."""
        response = await _http_error(request, StarletteHTTPException(500))
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.exception_handler(LoginRequired)
    def _login_required(request: Request, exc: LoginRequired) -> Response:
        return _go_to(request, "/login?wygasla=1" if exc.expired else "/login")

    @app.exception_handler(SetupRequired)
    def _setup_required(request: Request, exc: SetupRequired) -> Response:
        return _go_to(request, exc.url)

    @app.get("/", include_in_schema=False)
    def index(
        request: Request,
        user: Annotated[User, Depends(current_user)],
        session: Annotated[UserSession, Depends(current_session)],
        db: Annotated[Session, Depends(get_db)],
        now: Annotated[datetime, Depends(get_now)],
        stan: str = "",
        q: str = "",
        opiekun: str = "",
    ):
        """Rejestr incydentów – strona startowa Kierownika i Pracownika (moduł 5b)."""
        if user.role is Role.ADMIN:  # decyzja autora: Administrator od razu w swoim panelu
            return RedirectResponse("/admin/uzytkownicy", status_code=303)
        tab = stan if stan in TABS else ""  # zły filtr = wszystkie
        people = db.scalars(
            select(User)
            .where(User.is_active.is_(True), User.role.in_([Role.KIEROWNIK, Role.PRACOWNIK]))
            .order_by(User.last_name, User.first_name)
        ).all()
        if opiekun not in {"", "ja", "brak"} | {str(p.id) for p in people}:
            opiekun = ""  # zły filtr = wszyscy
        owner_id = user.id if opiekun == "ja" else int(opiekun) if opiekun.isdigit() else None
        found = list_incidents(db, now=now, search=q, owner_id=owner_id, unowned=opiekun == "brak")
        extra = {"q": q} if q else {}
        if opiekun:
            extra["opiekun"] = opiekun
        tabs = [
            (value, label, sum(in_tab(r, value) for r in found), urlencode({"stan": value} | extra))
            for value, label in TABS.items()
        ]
        rows = [r for r in found if in_tab(r, tab)]
        filters = {"stan": tab, "q": q, "opiekun": opiekun}
        return render(
            request,
            "index.html",
            session,
            rows=rows,
            filters=filters,
            tabs=tabs,
            people=people,
            now=now,
            time_left=lambda due: time_left(due, now),
        )

    return app


app = create_app()
