"""Global search from the top bar: keyboard-usable dialog, contextual scope, real results."""

from __future__ import annotations

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import BrowserContext, expect

from e2e.conftest import Mailpit
from e2e.test_app_profile import _signed_in

pytestmark = pytest.mark.e2e


def test_search_dialog_finds_and_navigates(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    page.goto(f"{base_url}/app/#/career")
    page.get_by_role("button", name="Open search").click()
    dialog = page.get_by_role("dialog", name="Search")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_label("Search in")).to_have_value("career")
    expect(dialog.get_by_label("Search for")).to_be_focused()

    dialog.get_by_label("Search for").fill("zzqx-nothing")
    expect(dialog.get_by_role("status")).to_contain_text("Nothing found")

    dialog.get_by_label("Search for").fill("data analyst")
    hit = dialog.get_by_role("link", name=re.compile("Data Analyst"))
    expect(hit.first).to_be_visible()
    results = Axe().run(page, context=".search")
    assert results.violations_count == 0, results.generate_report()

    hit.first.click()
    expect(dialog).to_be_hidden()
    expect(page).to_have_url(re.compile(r"#/career$"))

    page.get_by_role("button", name="Open search").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog", name="Search")).to_be_hidden()
    expect(page.get_by_role("button", name="Open search")).to_be_focused()
