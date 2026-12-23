"""Sign in with Google (CLAUDE.md §5), OpenID Connect authorization-code flow.

- PKCE (S256), a random ``state`` and a ``nonce``. All three live in a short-lived HttpOnly
  cookie signed with HMAC-SHA256 under the app secret, bound to the browser that started the
  flow. Nothing is stored server-side until the callback succeeds.
- The ID token comes straight from Google's token endpoint over TLS, using our client secret.
  OpenID Connect Core §3.1.3.7 allows TLS validation of the issuer in place of a signature
  check for tokens received this way, so we validate the claims (issuer, audience, expiry,
  nonce, verified email) and do not fetch Google's signing keys.
- Scopes: ``openid email profile`` only. We keep the Google subject id, email and name.
- Two modes. ``signin`` creates or links an account. ``reauth`` lets an account without a
  password confirm sensitive actions: the Google account must be the one already linked.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Literal

from app.core.config import Settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 — a public URL, not a secret
ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
FLOW_TTL_SECONDS = 600
CLOCK_SKEW_SECONDS = 120
USER_AGENT = "ultron-ai/1.0"
CALLBACK_PATH = "/api/v1/auth/google/callback"
_SAFE_NEXT = re.compile(r"^/[a-z0-9/_-]{0,80}$", re.I)

Mode = Literal["signin", "reauth"]


class GoogleError(Exception):
    """Sign-in failed. ``code`` is a short, non-sensitive reason shown to the user."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Flow:
    state: str
    nonce: str
    verifier: str
    mode: Mode
    next: str
    expires: int


@dataclass(frozen=True, slots=True)
class Claims:
    subject: str
    email: str
    name: str | None


def configured(settings: Settings) -> bool:
    return bool(settings.google_client_id and settings.google_client_secret.get_secret_value())


def flow_cookie_name(settings: Settings) -> str:
    return "__Host-ultron_google" if settings.cookie_secure else "ultron_google"


def redirect_uri(settings: Settings) -> str:
    return settings.public_base_url.rstrip("/") + CALLBACK_PATH


def safe_next(value: str | None) -> str:
    """Only in-app paths like ``/settings``; never another site."""
    if value and _SAFE_NEXT.match(value) and not value.startswith("//"):
        return value
    return "/dashboard"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(settings: Settings, data: str) -> str:
    key = settings.secret_key.get_secret_value().encode()
    return _b64(hmac.new(key, b"google-flow:" + data.encode(), hashlib.sha256).digest())


def begin(settings: Settings, mode: Mode, next_path: str | None) -> tuple[str, str]:
    """Return (Google authorization URL, signed flow cookie value)."""
    flow = Flow(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        verifier=secrets.token_urlsafe(64),
        mode=mode,
        next=safe_next(next_path),
        expires=int(time.time()) + FLOW_TTL_SECONDS,
    )
    data = _b64(json.dumps(_asdict(flow)).encode())
    cookie = f"{data}.{_mac(settings, data)}"
    challenge = _b64(hashlib.sha256(flow.verifier.encode()).digest())
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri(settings),
        "response_type": "code",
        "scope": "openid email profile",
        "state": flow.state,
        "nonce": flow.nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        # Always show the account chooser, so confirming is a deliberate step.
        "prompt": "select_account",
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(params)}", cookie


def _asdict(flow: Flow) -> dict[str, Any]:
    return {k: getattr(flow, k) for k in Flow.__slots__}


def read_flow(settings: Settings, cookie: str | None, state: str | None) -> Flow:
    if not cookie or "." not in cookie or not state:
        raise GoogleError("expired")
    data, mac = cookie.rsplit(".", 1)
    if not hmac.compare_digest(mac, _mac(settings, data)):
        raise GoogleError("expired")
    try:
        raw = json.loads(_unb64(data))
        flow = Flow(**raw)
    except (ValueError, TypeError):
        raise GoogleError("expired") from None
    if flow.expires < time.time():
        raise GoogleError("expired")
    if not hmac.compare_digest(flow.state, state):
        raise GoogleError("expired")
    return flow


def _post_token(form: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(
        TOKEN_URL,
        data=urllib.parse.urlencode(form).encode(),
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
            return dict(json.loads(resp.read().decode()))
    except urllib.error.HTTPError:
        raise GoogleError("rejected") from None  # body never logged: may echo the request
    except (TimeoutError, urllib.error.URLError, ValueError):
        raise GoogleError("unreachable") from None


def exchange(settings: Settings, flow: Flow, code: str) -> Claims:
    payload = _post_token(
        {
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret.get_secret_value(),
            "redirect_uri": redirect_uri(settings),
            "grant_type": "authorization_code",
            "code_verifier": flow.verifier,
        }
    )
    token = payload.get("id_token")
    if not isinstance(token, str) or token.count(".") != 2:
        raise GoogleError("rejected")
    try:
        claims = json.loads(_unb64(token.split(".")[1]))
    except ValueError:
        raise GoogleError("rejected") from None
    return validate(settings, flow, claims)


def validate(settings: Settings, flow: Flow, c: dict[str, Any]) -> Claims:
    now = time.time()
    aud = c.get("aud")
    audiences = aud if isinstance(aud, list) else [aud]
    if c.get("iss") not in ISSUERS or settings.google_client_id not in audiences:
        raise GoogleError("rejected")
    if isinstance(aud, list) and c.get("azp") != settings.google_client_id:
        raise GoogleError("rejected")
    exp, iat = c.get("exp"), c.get("iat")
    if not isinstance(exp, int | float) or exp + CLOCK_SKEW_SECONDS < now:
        raise GoogleError("rejected")
    if not isinstance(iat, int | float) or iat - CLOCK_SKEW_SECONDS > now:
        raise GoogleError("rejected")
    if not isinstance(c.get("nonce"), str) or not hmac.compare_digest(c["nonce"], flow.nonce):
        raise GoogleError("rejected")
    sub, email = c.get("sub"), c.get("email")
    if not isinstance(sub, str) or not sub or not isinstance(email, str) or "@" not in email:
        raise GoogleError("rejected")
    if c.get("email_verified") is not True:
        raise GoogleError("unverified_email")
    name = c.get("name")
    return Claims(sub, email, name[:120] if isinstance(name, str) and name.strip() else None)
