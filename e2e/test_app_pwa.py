"""PWA offline shell, notifications and service notices (CLAUDE.md §17, §19)."""

from __future__ import annotations

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, expect

from e2e.conftest import Mailpit, admin_cli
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


def test_offline_shell_never_caches_private_data(
    browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    page, _ = _user(browser, base_url, mailpit)
    page.goto(f"{base_url}/app/#/dashboard")
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    page.reload()  # now controlled by the worker; modules are cached on the way
    expect(page.get_by_role("heading", name=re.compile("^Hi"))).to_be_visible()

    page.context.set_offline(True)
    notices = page.get_by_role("complementary", name="App notices")
    expect(notices.get_by_text("You're offline")).to_be_visible()
    page.reload()
    # The shell still opens from the cache and explains the situation.
    expect(page.get_by_role("heading", name="Can't reach ULTRON")).to_be_visible()
    cached = page.evaluate(
        "caches.keys().then(ks => Promise.all(ks.map(k => caches.open(k)"
        ".then(c => c.keys())))).then(l => l.flat().map(r => r.url))"
    )
    assert cached, "nothing cached"
    assert not [u for u in cached if "/api/" in u], cached

    page.context.set_offline(False)
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name=re.compile("^Hi"))).to_be_visible()


def test_bell_shows_new_sign_in_and_dismisses(
    browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    page, email = _user(browser, base_url, mailpit)
    page.goto(f"{base_url}/app/#/dashboard")
    page.get_by_role("button", name="Notifications").click()
    expect(page.get_by_text("You're all caught up.")).to_be_visible()

    other = browser.new_context().new_page()
    other.goto(f"{base_url}/app/#/login")
    other.get_by_label("Email").fill(email)
    other.get_by_label("Password", exact=True).fill(PASSWORD)
    other.get_by_role("button", name="Log in").click()
    expect(other.get_by_role("heading", name=re.compile("^Hi"))).to_be_visible()

    page.reload()
    bell = page.get_by_role("button", name=re.compile(r"^Notifications, 1 new"))
    expect(bell).to_be_visible()
    bell.click()
    panel = page.get_by_role("region", name="Notifications")
    expect(panel.get_by_text(re.compile("^New sign-in"))).to_be_visible()
    results = Axe().run(page, options=AXE)
    assert results.violations_count == 0, results.generate_report()
    panel.get_by_role("button", name=re.compile("^Dismiss")).click()
    expect(panel.get_by_text("You're all caught up.")).to_be_visible()


def test_maintenance_notice_pauses_changes(
    browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    user, _ = _user(browser, base_url, mailpit)
    admin, admin_email = _user(browser, base_url, mailpit)
    admin_cli("grant", "--email", admin_email, "--perm", "all")
    try:
        _maintenance_round_trip(user, admin, base_url)
    finally:
        admin_cli("resolve-notices")  # never leave the shared e2e server in maintenance


def _maintenance_round_trip(user: Page, admin: Page, base_url: str) -> None:
    admin.goto(f"{base_url}/app/#/admin?tab=system")
    admin.get_by_label("Area").select_option("all")
    admin.get_by_label("Status").select_option("maintenance")
    admin.get_by_label("Message").fill("Database upgrade, back by 10:00.")
    admin.get_by_role("button", name="Post notice").click()
    dialog = admin.get_by_role("dialog", name="Confirm your password")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Confirm").click()
    expect(admin.get_by_role("cell", name="Database upgrade, back by 10:00.")).to_be_visible()

    user.goto(f"{base_url}/app/#/settings")
    user.reload()  # status is cached for a minute between page changes
    notices = user.get_by_role("complementary", name="App notices")
    expect(notices.get_by_text("ULTRON is under maintenance")).to_be_visible()
    profile = user.get_by_role("region", name="Profile")
    profile.get_by_label("Name").fill("Paused")
    profile.get_by_role("button", name="Save").click()
    expect(profile.get_by_text("under maintenance", exact=False)).to_be_visible()

    admin.get_by_role("button", name="Resolve: ULTRON").click()
    expect(admin.get_by_role("button", name="Resolve: ULTRON")).to_have_count(0)
    profile.get_by_role("button", name="Save").click()
    expect(profile.get_by_text("Saved.")).to_be_visible()


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_settings_notifications_and_install(
    browser: Browser, base_url: str, mailpit: Mailpit, scheme: str
) -> None:
    page, _ = _user(browser, base_url, mailpit, color_scheme=scheme)
    page.goto(f"{base_url}/app/#/settings")
    notify = page.get_by_role("region", name="Notifications")
    notify.get_by_label("Learning tasks and documents").uncheck()
    notify.get_by_label("Quiet hours (no browser notifications)").check()
    notify.get_by_role("button", name="Save notification settings").click()
    expect(notify.get_by_text("Saved.")).to_be_visible()
    expect(page.get_by_role("region", name="Install app")).to_be_visible()
    results = Axe().run(page, options=AXE)
    assert results.violations_count == 0, results.generate_report()
    page.reload()
    expect(
        page.get_by_role("region", name="Notifications").get_by_label(
            "Learning tasks and documents"
        )
    ).not_to_be_checked()
