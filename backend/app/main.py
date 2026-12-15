"""ULTRON AI — FastAPI application factory (modular monolith entry point).

Run locally (from the repository root):
    .venv\\Scripts\\python -m uvicorn app.main:app --app-dir backend --reload
"""

from __future__ import annotations

import mimetypes

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import error_body, register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

# Python's mimetypes reads the Windows registry, which can map .js to text/plain and break
# ES modules. Register the types the frontend depends on explicitly.
for _type, _ext in (
    ("text/javascript", ".js"),
    ("text/javascript", ".mjs"),
    ("text/css", ".css"),
    ("application/manifest+json", ".webmanifest"),
    ("image/svg+xml", ".svg"),
):
    mimetypes.add_type(_type, _ext)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="ULTRON AI API",
        version="0.0.1",
        # Interactive docs only outside production; the schema stays reviewable in docs/API.md.
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    app.state.settings = settings
    register_error_handlers(app)
    app.include_router(api_router)

    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def api_not_found(rest: str, request: Request) -> JSONResponse:
        # Unknown API paths get a JSON 404 instead of falling through to static files.
        return JSONResponse(error_body("not_found", "Not found."), status_code=404)

    # Static frontend (HTML5/CSS3/ES modules, no build step). Mounted last.
    app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    # The last middleware added runs first: request context + security headers wrap everything,
    # including host-check rejections.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(RequestContextMiddleware, enable_hsts=settings.is_production)
    return app


app = create_app()
