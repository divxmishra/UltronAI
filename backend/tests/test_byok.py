"""Bring Your Own Key (CLAUDE.md §12, §16, §21).

Keys are encrypted at rest, never returned, bound to their owner, only usable for approved
providers, stopped by the admin kill switch, counted apart from the platform quota, and
removed for good (ledger) when deleted.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import new_session
from app.domains.auth.models import User
from app.domains.privacy import ledger
from app.domains.privacy.models import DeletionLedger, LedgerKind
from app.ops.crypto_stream import new_key
from app.providers import byok, llm
from app.providers.guard import (
    PermanentProviderError,
    ProviderCircuit,
    ProviderControl,
    ProviderUsage,
)
from app.providers.registry import ProviderRegistry, ProviderUnavailableError, default_registry
from tests.auth_helpers import API, STRONG, register_and_verify
from tests.conftest import Outbox

pytestmark = pytest.mark.usefixtures("clean_db")

USER_KEY = "gsk_" + "u" * 40


@pytest.fixture
def keyed(settings: Settings) -> Settings:
    return settings.model_copy(update={"secrets_key": SecretStr(new_key())})


@pytest.fixture
def keyed_client(keyed: Settings) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(keyed)) as c:
        yield c


def _req(client: TestClient, token: str, method: str, path: str, json: Any = None) -> Any:
    return client.request(method, f"{API}{path}", json=json, headers={"x-csrf-token": token})


def _reauth(client: TestClient, token: str) -> None:
    assert _req(client, token, "POST", "/account/reauth", {"password": STRONG}).status_code == 200


def _user_id(email: str) -> uuid.UUID:
    with new_session() as db:
        return db.scalars(select(User.id).where(User.email == email)).one()


class _Out(BaseModel):
    ok: bool


class _Spy:
    def __init__(self, fail: Exception | None = None) -> None:
        self.keys: list[str] = []
        self.fail = fail

    def __call__(self, *, system: str, user: str, model: str, settings: Settings) -> str:
        self.keys.append(settings.groq_api_key.get_secret_value())
        if self.fail:
            raise self.fail
        return json.dumps({"ok": True})


def test_unavailable_without_server_secret(client: TestClient, outbox: Outbox) -> None:
    t = register_and_verify(client, outbox, "b0@example.com")
    assert client.get(f"{API}/account/provider-keys").json()["available"] is False
    _reauth(client, t)
    r = _req(
        client, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True}
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "byok_unavailable"


def test_saving_needs_reauth_consent_and_known_provider(
    keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b1@example.com")
    body = {"api_key": USER_KEY, "consent": True}
    assert _req(c, t, "PUT", "/account/provider-keys/groq", body).status_code == 403
    _reauth(c, t)
    no_consent = {"api_key": USER_KEY, "consent": False}
    assert _req(c, t, "PUT", "/account/provider-keys/groq", no_consent).status_code == 422
    assert _req(c, t, "PUT", "/account/provider-keys/openai", body).status_code == 422
    bad = {"api_key": "short", "consent": True}
    r = _req(c, t, "PUT", "/account/provider-keys/groq", bad)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_key"


def test_key_is_encrypted_and_never_returned(keyed_client: TestClient, outbox: Outbox) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b2@example.com")
    _reauth(c, t)
    r = _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    assert r.status_code == 200
    assert USER_KEY not in r.text
    listed = c.get(f"{API}/account/provider-keys")
    assert USER_KEY not in listed.text
    groq = next(p for p in listed.json()["providers"] if p["provider_id"] == "groq")
    assert groq["has_key"] is True and groq["added_at"] and groq["features"]
    with new_session() as db:
        row = db.scalars(select(byok.UserProviderKey)).one()
        assert USER_KEY.encode() not in row.ciphertext
        assert USER_KEY.encode() not in row.nonce


def test_ciphertext_is_bound_to_its_owner(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b3@example.com")
    _reauth(c, t)
    _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    c.cookies.clear()
    register_and_verify(c, outbox, "b4@example.com")
    owner, other = _user_id("b3@example.com"), _user_id("b4@example.com")
    with new_session() as db:
        row = db.scalars(select(byok.UserProviderKey)).one()
        db.add(
            byok.UserProviderKey(
                user_id=other, provider_id="groq", nonce=row.nonce, ciphertext=row.ciphertext
            )
        )
        db.commit()
        reg = default_registry().with_settings(keyed)
        _, used_owner = byok.overlay(db, owner, reg)
        _, used_other = byok.overlay(db, other, reg)
    assert used_owner == {"groq"}
    assert used_other == set()  # a copied row does not decrypt for someone else


def test_generate_uses_own_key_with_separate_accounting(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b5@example.com")
    _reauth(c, t)
    _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    uid = _user_id("b5@example.com")
    spy = _Spy()
    reg = default_registry().with_settings(keyed)  # the server itself has no Groq key
    with new_session() as db:
        assert llm.available(reg) is None
        assert llm.available(reg, db, uid) == "groq"
        out = llm.generate(
            db,
            feature="test",
            system="s",
            user="u",
            model_cls=_Out,
            user_id=uid,
            registry=reg,
            transports={"groq": (spy, "m")},
        )
        assert out.ok and spy.keys == [USER_KEY]
        usage = db.scalars(select(ProviderUsage)).all()
        assert [u.provider_id for u in usage] == ["groq:byok"]
        assert db.get(ProviderCircuit, "groq") is None
        assert db.scalars(select(byok.UserProviderKey)).one().last_used_at is not None
        # Someone without a key gets nothing from this user's key.
        assert llm.available(reg, db, uuid.uuid4()) is None


def test_wrong_own_key_does_not_trip_platform_circuit(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b6@example.com")
    _reauth(c, t)
    _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    uid = _user_id("b6@example.com")
    spy = _Spy(fail=PermanentProviderError("http_401"))
    reg = default_registry().with_settings(keyed)
    with new_session() as db:
        for _ in range(4):
            with pytest.raises(ProviderUnavailableError, match="your own key"):
                llm.generate(
                    db,
                    feature="test",
                    system="s",
                    user="u",
                    model_cls=_Out,
                    user_id=uid,
                    registry=reg,
                    transports={"groq": (spy, "m")},
                )
        assert db.get(ProviderCircuit, "groq") is None
        assert db.get(ProviderCircuit, "groq:byok") is None


def test_kill_switches_still_stop_own_key_calls(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b7@example.com")
    _reauth(c, t)
    _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    uid = _user_id("b7@example.com")
    spy = _Spy()

    def run(reg: ProviderRegistry) -> None:
        with new_session() as db:
            llm.generate(
                db,
                feature="test",
                system="s",
                user="u",
                model_cls=_Out,
                user_id=uid,
                registry=reg,
                transports={"groq": (spy, "m")},
            )

    with new_session() as db:
        db.add(ProviderControl(provider_id="groq", disabled=True, reason="test"))
        db.commit()
    with pytest.raises(ProviderUnavailableError, match="administrator"):
        run(default_registry().with_settings(keyed))
    with new_session() as db:
        db.delete(db.get(ProviderControl, "groq"))
        db.commit()
    env_off = keyed.model_copy(update={"provider_kill_switch": ["groq"]})
    with pytest.raises(ProviderUnavailableError):
        run(default_registry().with_settings(env_off))
    assert spy.keys == []


def test_delete_is_ledgered_and_replayed_after_restore(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b8@example.com")
    _reauth(c, t)
    _req(c, t, "PUT", "/account/provider-keys/groq", {"api_key": USER_KEY, "consent": True})
    uid = _user_id("b8@example.com")
    with new_session() as db:
        row = db.scalars(select(byok.UserProviderKey)).one()
        snapshot = (row.id, row.nonce, row.ciphertext)
    r = _req(c, t, "DELETE", "/account/provider-keys/groq")
    assert r.status_code == 200
    assert _req(c, t, "DELETE", "/account/provider-keys/groq").status_code == 404
    with new_session() as db:
        entry = db.scalars(select(DeletionLedger)).one()
        assert entry.kind == LedgerKind.PROVIDER_KEY and entry.subject == str(snapshot[0])
        # Simulate a backup restore that brings the deleted key back.
        db.add(
            byok.UserProviderKey(
                id=snapshot[0],
                user_id=uid,
                provider_id="groq",
                nonce=snapshot[1],
                ciphertext=snapshot[2],
            )
        )
        db.commit()
        result = ledger.apply(db, keyed)
        assert result["failed"] == 0
        assert db.scalars(select(byok.UserProviderKey)).all() == []


def test_replacing_a_key_ledgers_the_old_one_only(
    keyed: Settings, keyed_client: TestClient, outbox: Outbox
) -> None:
    c = keyed_client
    t = register_and_verify(c, outbox, "b9@example.com")
    _reauth(c, t)
    body = {"api_key": USER_KEY, "consent": True}
    _req(c, t, "PUT", "/account/provider-keys/groq", body)
    _req(c, t, "PUT", "/account/provider-keys/groq", {**body, "api_key": "gsk_" + "n" * 40})
    with new_session() as db:
        current = db.scalars(select(byok.UserProviderKey)).one()
        entry = db.scalars(select(DeletionLedger)).one()
        assert entry.subject != str(current.id)
        ledger.apply(db, keyed)
        assert db.scalars(select(byok.UserProviderKey)).one().id == current.id
