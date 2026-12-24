"""Admin Console and feedback (CLAUDE.md §17, §4)."""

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


def test_feedback_and_admin_restriction(browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    user, user_email = _user(browser, base_url, mailpit)
    # Ordinary users: no admin link, and the console answers "not found".
    user.get_by_role("button", name=re.compile("^Account menu")).click()
    expect(user.get_by_role("link", name="Admin console")).to_have_count(0)
    user.goto(f"{base_url}/app/#/admin")
    expect(user.locator("#main").get_by_text("Not found.")).to_be_visible()
    # Feedback from Settings.
    user.goto(f"{base_url}/app/#/settings")
    user.get_by_label("Message").fill("The roadmap page could use a print view.")
    user.get_by_role("button", name="Send feedback").click()
    expect(user.locator("#main").get_by_text("Thanks. Your feedback was sent.")).to_be_visible()

    admin, admin_email = _user(browser, base_url, mailpit)
    admin_cli("grant", "--email", admin_email, "--perm", "all")
    admin.reload()
    admin.get_by_role("button", name=re.compile("^Account menu")).click()
    admin.get_by_role("link", name="Admin console").click()
    expect(admin.get_by_role("heading", name="Admin console")).to_be_visible()

    admin.get_by_role("link", name="Feedback").click()
    expect(admin.get_by_text("The roadmap page could use a print view.")).to_be_visible()

    admin.get_by_role("link", name="Users").click()
    admin.get_by_label("Email contains").fill(user_email)
    admin.get_by_role("button", name="Search", exact=True).click()
    admin.get_by_role("button", name=f"Open {user_email}").click()
    admin.get_by_label("Reason").fill("Spam reports")
    admin.get_by_role("button", name="Restrict temporarily").click()
    # Sensitive: asks for the password first.
    dialog = admin.get_by_role("dialog")
    dialog.get_by_label("Password").fill(PASSWORD)
    dialog.get_by_role("button", name="Confirm").click()
    expect(admin.get_by_role("button", name="Lift restriction")).to_be_visible()

    # The restricted user is signed out on their next request.
    user.goto(f"{base_url}/app/#/progress")
    expect(user).to_have_url(re.compile("#/login"))

    admin.get_by_role("link", name="Audit log").click()
    expect(admin.get_by_text(re.compile("Integrity check passed"))).to_be_visible()
    expect(admin.locator("td", has_text="user.restrict")).to_be_visible()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_admin_accessibility(browser: Browser, base_url: str, mailpit: Mailpit, theme: str) -> None:
    page, email = _user(browser, base_url, mailpit, color_scheme=theme, reduced_motion="reduce")
    admin_cli("grant", "--email", email, "--perm", "all")
    failures = []
    for tab in ("overview", "users", "providers", "system", "audit"):
        page.goto(f"{base_url}/app/#/admin?tab={tab}")
        expect(page.locator(".ad-tab[aria-current='page']")).to_be_visible()
        page.wait_for_load_state("networkidle")
        r = Axe().run(page, options=AXE)
        if r.violations_count:
            failures.append(f"{tab}: {r.generate_report()}")
    assert not failures, "\n\n".join(failures)
