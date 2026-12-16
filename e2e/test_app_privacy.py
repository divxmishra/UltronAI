"""Settings → Data and privacy (CLAUDE.md §16): export download, retention, account deletion."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import PASSWORD, _email, register, verify

pytestmark = pytest.mark.e2e

AXE = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
    }
}


def _user(browser: Browser, base_url: str, mailpit: Mailpit, **ctx: object) -> tuple[Page, str]:
    c = browser.new_context(viewport={"width": 1366, "height": 860}, **ctx)  # type: ignore[arg-type]
    page = c.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    return page, email


def _confirm_password(page: Page) -> None:
    dialog = page.get_by_role("dialog", name="Confirm your password")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Confirm").click()


def test_export_download_and_retention(browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    page, email = _user(browser, base_url, mailpit)
    page.goto(f"{base_url}/app/#/settings")
    data = page.get_by_role("region", name="Data and privacy")
    expect(data.get_by_role("heading", name="Download your data")).to_be_visible()

    data.get_by_role("button", name="Export my data").click()
    _confirm_password(page)
    # The worker prepares the file; the page updates by itself.
    download_button = data.get_by_role("button", name="Download")
    expect(download_button).to_be_visible(timeout=30_000)
    with page.expect_download() as info:
        download_button.click()
    path = info.value.path()
    assert info.value.suggested_filename.startswith("ultron-export-")
    with open(path, "rb") as fh:
        zf = zipfile.ZipFile(io.BytesIO(fh.read()))
    assert json.loads(zf.read("account.json"))["user"][0]["email"] == email
    assert "password_hash" not in zf.read("account.json").decode()

    data.get_by_label("Speaking practice").select_option("30")
    data.get_by_role("button", name="Save history settings").click()
    expect(data.get_by_text("Saved.")).to_be_visible()
    page.reload()
    expect(
        page.get_by_role("region", name="Data and privacy").get_by_label("Speaking practice")
    ).to_have_value("30")


def test_delete_account(browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    page, email = _user(browser, base_url, mailpit)
    page.goto(f"{base_url}/app/#/settings")
    page.get_by_role("button", name="Delete my account…").click()
    dialog = page.get_by_role("dialog", name="Delete your account?")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_label("Type DELETE to confirm").fill("delete it")
    dialog.get_by_role("button", name="Delete account").click()
    expect(dialog.get_by_text("Type DELETE to confirm.")).to_be_visible()

    # Cancel keeps everything.
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("dialog")).to_have_count(0)

    page.get_by_role("button", name="Delete my account…").click()
    dialog = page.get_by_role("dialog", name="Delete your account?")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_label("Type DELETE to confirm").fill("DELETE")
    dialog.get_by_role("button", name="Delete account").click()
    main = page.locator("#main")
    expect(main.get_by_text("Your account was deleted. A confirmation")).to_be_visible()
    expect(page).to_have_url(f"{base_url}/app/#/login?deleted=1")

    # The old password no longer signs in, and going back to the app asks to sign in.
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    expect(page.locator("#main").get_by_text("Email or password is incorrect.")).to_be_visible()
    page.goto(f"{base_url}/app/#/dashboard")
    expect(page).to_have_url(f"{base_url}/app/#/login?next=%2Fdashboard")


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_privacy_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, scheme: str
) -> None:
    page, _ = _user(browser, base_url, mailpit, color_scheme=scheme)
    page.goto(f"{base_url}/app/#/settings")
    expect(page.get_by_role("heading", name="Delete account")).to_be_visible()
    results = Axe().run(page, options=AXE)
    assert results.violations_count == 0, results.generate_report()
    page.get_by_role("button", name="Delete my account…").click()
    expect(page.get_by_role("dialog", name="Delete your account?")).to_be_visible()
    results = Axe().run(page, options=AXE)
    assert results.violations_count == 0, results.generate_report()
