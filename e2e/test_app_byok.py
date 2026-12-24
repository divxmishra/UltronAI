"""Optional own AI key in Settings: needs confirmation and consent; never shown back."""

from __future__ import annotations

import pytest
from playwright.sync_api import BrowserContext, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import PASSWORD
from e2e.test_app_profile import _signed_in

pytestmark = pytest.mark.e2e

KEY = "gsk_e2e_" + "k" * 40


def test_own_key_can_be_saved_and_removed(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    page.goto(f"{base_url}/app/#/settings")
    panel = page.get_by_role("region", name="Your own AI key (optional)")
    expect(panel).to_be_visible()

    panel.get_by_label("GroqCloud API key").fill(KEY)
    panel.get_by_role("button", name="Save key").click()
    expect(panel.get_by_role("alert")).to_contain_text("tick the box")

    panel.get_by_label("I understand").check()
    panel.get_by_role("button", name="Save key").click()
    dialog = page.get_by_role("dialog", name="Confirm your password")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Confirm").click()

    expect(panel.get_by_text("Key saved on")).to_be_visible()
    assert KEY not in page.content()

    panel.get_by_role("button", name="Remove key").click()
    expect(panel.get_by_label("GroqCloud API key")).to_be_visible()
