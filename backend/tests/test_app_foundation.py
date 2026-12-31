"""Phase 0 foundation: health, error envelope, security headers, static frontend."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.middleware import SECURITY_HEADERS


def test_liveness(client: TestClient) -> None:
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_request_id_generated_and_echoed(client: TestClient) -> None:
    r = client.get("/api/v1/health/live")
    assert len(r.headers["x-request-id"]) == 32
    r2 = client.get("/api/v1/health/live", headers={"x-request-id": "abc-12345678"})
    assert r2.headers["x-request-id"] == "abc-12345678"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/api/v1/health/live", headers={"x-request-id": "<script>alert(1)</script>"})
    assert "<" not in r.headers["x-request-id"]


@pytest.mark.parametrize("path", ["/api/v1/health/live", "/", "/api/v1/nope"])
def test_security_headers_on_every_response(client: TestClient, path: str) -> None:
    r = client.get(path)
    for name, value in SECURITY_HEADERS.items():
        assert r.headers.get(name) == value, name
    assert "strict-transport-security" not in r.headers  # HSTS only in production


def test_csp_forbids_inline_and_third_party_scripts(client: TestClient) -> None:
    csp = client.get("/").headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "frame-ancestors 'none'" in csp


def test_unknown_api_path_returns_json_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    body = r.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"] == r.headers["x-request-id"]


def test_untrusted_host_rejected(client: TestClient) -> None:
    # /api/v1/health/live is the one path exempt from the host check, for platform health
    # probes (decision 0020; test_render_hosting.py covers it). Every other path rejects.
    for path in ("/api/v1/health/ready", "/api/v1/auth/csrf", "/", "/app/"):
        r = client.get(path, headers={"host": "evil.example"})
        assert r.status_code == 400, path


def test_unhandled_error_is_generic(settings) -> None:  # type: ignore[no-untyped-def]
    from app.main import create_app

    app = create_app(settings)

    @app.get("/api/v1/_boom")
    def boom() -> None:
        raise RuntimeError("secret-internal-detail postgresql://user:pw@host")

    # Re-order so the test route precedes the catch-all API 404 route.
    app.router.routes.insert(0, app.router.routes.pop())
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/v1/_boom")
    assert r.status_code == 500
    text = r.text
    assert "secret-internal-detail" not in text and "postgresql" not in text
    assert r.json()["error"]["code"] == "internal_error"


def test_landing_page_served(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "ULTRON AI" in r.text


@pytest.mark.parametrize(
    ("path", "ctype"),
    [
        ("/js/pages/landing.js", "text/javascript"),
        ("/js/core/theme-init.js", "text/javascript"),
        ("/css/tokens.css", "text/css"),
        ("/manifest.webmanifest", "application/manifest+json"),
        ("/icons/icon.svg", "image/svg+xml"),
        ("/icons/icon-192.png", "image/png"),
    ],
)
def test_static_assets_have_correct_mime_types(client: TestClient, path: str, ctype: str) -> None:
    r = client.get(path)
    assert r.status_code == 200, path
    assert r.headers["content-type"].startswith(ctype)


def test_manifest_is_installable(client: TestClient) -> None:
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and m["start_url"]
    sizes = {i["sizes"] for i in m["icons"] if i["type"] == "image/png"}
    assert {"192x192", "512x512"} <= sizes
    for icon in m["icons"]:
        assert client.get(icon["src"]).status_code == 200


@pytest.mark.parametrize("path", ["/privacy.html", "/browsers.html", "/app/"])
def test_linked_pages_exist(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 200


def test_static_path_traversal_blocked(client: TestClient) -> None:
    for path in ["/../.env", "/%2e%2e/.env", "/..%2f.env", "/css/../../.env"]:
        r = client.get(path)
        assert r.status_code == 404, path
        assert "ULTRON_SECRET_KEY" not in r.text


def test_openapi_available_outside_production(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200


def test_ready_reports_unavailable_without_leaking(settings) -> None:  # type: ignore[no-untyped-def]
    from app.db import session as db_session
    from app.main import create_app

    def fail() -> dict[str, bool]:
        # Fake credentials: the test checks they never reach the response.
        fake = "postgresql://ultron:SECRETPW@127.0.0.1"  # secret-scan: allow
        raise OSError(f"connection to {fake} refused")

    original = db_session.check_database
    import app.api.v1.health as health

    health.check_database = fail  # type: ignore[assignment]
    try:
        with TestClient(create_app(settings)) as c:
            r = c.get("/api/v1/health/ready")
    finally:
        health.check_database = original  # type: ignore[assignment]
    assert r.status_code == 503
    assert r.json() == {"status": "unavailable", "checks": {"database": False, "pgvector": False}}
    assert "SECRETPW" not in r.text


@pytest.mark.integration
def test_ready_with_real_database(client: TestClient, require_database: None) -> None:
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "checks": {"database": True, "pgvector": True}}
