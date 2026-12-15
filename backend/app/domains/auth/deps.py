"""Request-level auth: session cookies, CSRF enforcement, current-user dependencies.

CSRF model (cookie-authenticated API, CLAUDE.md §5):
* Every state-changing request (POST/PUT/PATCH/DELETE) must send ``X-CSRF-Token`` equal to the
  HttpOnly CSRF cookie (double submit). The token is obtained from ``GET /auth/csrf`` or the
  login/verify response and kept in memory by the frontend.
* When a session exists, the token must additionally match the hash stored on that session
  (signed/bound double submit), so a token planted before login is useless after it.
* SameSite=Lax cookies plus the absence of CORS add defence in depth.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.domains.auth import service
from app.domains.auth.models import User, UserSession, UserStatus
from app.domains.auth.security import new_token, token_hash

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "x-csrf-token"


def app_settings(request: Request) -> Settings:
    """Settings bound to the running app (tests build apps with custom settings)."""
    return request.app.state.settings  # type: ignore[no-any-return]


def session_cookie_name(settings: Settings) -> str:
    # __Host- prefix (production) pins the cookie to this exact host, HTTPS, path=/.
    return "__Host-ultron_session" if settings.cookie_secure else "ultron_session"


def csrf_cookie_name(settings: Settings) -> str:
    return "__Host-ultron_csrf" if settings.cookie_secure else "ultron_csrf"


def set_session_cookies(
    response: Response, settings: Settings, issued: service.IssuedSession
) -> None:
    max_age = settings.session_absolute_days * 86400
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax", "path": "/"}
    response.set_cookie(session_cookie_name(settings), issued.token, max_age=max_age, **common)  # type: ignore[arg-type]
    response.set_cookie(csrf_cookie_name(settings), issued.csrf_token, max_age=max_age, **common)  # type: ignore[arg-type]


def clear_session_cookies(response: Response, settings: Settings) -> None:
    for name in (session_cookie_name(settings), csrf_cookie_name(settings)):
        response.delete_cookie(
            name, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax"
        )


def ensure_csrf_cookie(request: Request, response: Response, settings: Settings) -> str:
    """Return the current CSRF token, issuing an anonymous one if absent."""
    existing = request.cookies.get(csrf_cookie_name(settings))
    if existing:
        return existing
    token = new_token()
    response.set_cookie(
        csrf_cookie_name(settings),
        token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=86400,
    )
    return token


@dataclass(frozen=True, slots=True)
class AuthContext:
    user: User
    session: UserSession


def _load_auth(request: Request, db: Session, settings: Settings) -> AuthContext | None:
    if hasattr(request.state, "auth"):
        return request.state.auth  # type: ignore[no-any-return]
    ctx: AuthContext | None = None
    token = request.cookies.get(session_cookie_name(settings))
    if token:
        session = service.resolve_session(db, settings, token)
        if session is not None and session.user.status == UserStatus.ACTIVE:
            ctx = AuthContext(session.user, session)
    request.state.auth = ctx
    return ctx


def csrf_protect(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> None:
    """Router-level dependency applied to every /api/v1 route."""
    if request.method in SAFE_METHODS:
        return
    cookie = request.cookies.get(csrf_cookie_name(settings))
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise AppError(
            403, "csrf_failed", "Your session security check failed. Reload the page and try again."
        )
    ctx = _load_auth(request, db, settings)
    if ctx is not None and not hmac.compare_digest(token_hash(header), ctx.session.csrf_hash):
        raise AppError(
            403, "csrf_failed", "Your session security check failed. Reload the page and try again."
        )


def optional_auth(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> AuthContext | None:
    return _load_auth(request, db, settings)


def require_auth(ctx: Annotated[AuthContext | None, Depends(optional_auth)]) -> AuthContext:
    if ctx is None:
        raise AppError(401, "unauthenticated", "Please sign in to continue.")
    return ctx


def require_recent_reauth(
    ctx: Annotated[AuthContext, Depends(require_auth)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> AuthContext:
    if not service.has_recent_reauth(settings, ctx.session):
        raise AppError(403, "reauth_required", "Please confirm your password to continue.")
    return ctx


def client_ip(request: Request) -> str:
    # Direct peer address. A trusted-proxy setting is added with the reverse proxy (Phase 5).
    return request.client.host if request.client else "unknown"


CurrentAuth = Annotated[AuthContext, Depends(require_auth)]
DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(app_settings)]
