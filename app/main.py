"""Punkt wejścia aplikacji FastAPI."""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import __doc__ as app_description
from app.api import admin, auth, health, manager
from app.api.deps import (
    LoginRequired,
    SetupRequired,
    current_session,
    current_user,
    render,
)
from app.models import Role, User, UserSession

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
}


def _go_to(request: Request, url: str) -> Response:
    """Przeglądarka – przekierowanie; fetch/HTMX – 401 z adresem w nagłówku HX-Redirect."""
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url, status_code=303)
    return Response(status_code=401, headers={"HX-Redirect": url})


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
    app.include_router(admin.router)
    app.include_router(manager.router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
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
    ):
        if user.role is Role.ADMIN:  # decyzja autora: Administrator od razu w swoim panelu
            return RedirectResponse("/admin/uzytkownicy", status_code=303)
        return render(request, "index.html", session)

    return app


app = create_app()
