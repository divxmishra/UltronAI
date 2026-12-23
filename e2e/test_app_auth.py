"""App shell + authentication journeys in a real browser, with real SMTP via Mailpit."""

from __future__ import annotations

import re
import uuid

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, BrowserContext, Page, expect

from e2e.conftest import Mailpit

pytestmark = pytest.mark.e2e

PASSWORD = "correct horse battery staple"
NAV = ["Dashboard", "Career", "Interview", "Learning", "Progress"]


def _email() -> str:
    return f"e2e-{uuid.uuid4().hex[:10]}@example.com"


def register(page: Page, base_url: str, email: str, name: str = "Asha Kumar") -> None:
    page.goto(f"{base_url}/app/#/register?start=resume")
    expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
    page.get_by_label("Your name").fill(name)
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
    expect(page.get_by_text(email)).to_be_visible()


def verify(page: Page, mailpit: Mailpit, email: str) -> None:
    page.goto(mailpit.latest_link(email, "verify"))
    expect(page.get_by_role("heading", name="Welcome, Asha!")).to_be_visible()
    expect(page).not_to_have_url(re.compile("token"))  # removed from the address bar


def test_full_signup_journey(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    expect(page.get_by_text("Build your profile")).to_be_visible()

    # Secrets never reachable from page scripts or web storage.
    assert "ultron_session" not in page.evaluate("document.cookie")
    storage = page.evaluate("JSON.stringify({...localStorage, ...sessionStorage})")
    assert "csrf" not in storage.lower() and "token" not in storage.lower()


def test_primary_navigation_has_exactly_five_destinations(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    side = page.locator(".app-side").get_by_role("link")
    expect(side).to_have_count(5)
    for label, heading in zip(
        NAV,
        ["Hi, Asha", "Career Intelligence", "Interview Studio", "Learning Hub", "Progress"],
        strict=True,
    ):
        page.locator(".app-side").get_by_role("link", name=label).click()
        expect(page.get_by_role("heading", level=1)).to_have_text(heading)
        current = page.locator('.app-side [aria-current="page"]')
        expect(current).to_have_count(1)
        expect(current).to_contain_text(label)
    # Admin is not reachable from ordinary navigation.
    expect(page.get_by_role("link", name="Admin")).to_have_count(0)


def test_mobile_bottom_navigation(browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    ctx = browser.new_context(viewport={"width": 360, "height": 780}, has_touch=True)
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    bottom = page.locator(".app-bottom")
    expect(bottom).to_be_visible()
    expect(page.locator(".app-side")).to_be_hidden()
    expect(bottom.get_by_role("link")).to_have_count(5)
    for label in NAV:
        link = bottom.get_by_role("link", name=label)
        box = link.bounding_box()
        assert box is not None and box["height"] >= 44 and box["width"] >= 44, label
    assert (
        page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        <= 0
    )
    ctx.close()


def test_sign_out_and_login_with_redirect(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)

    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()

    # Protected page redirects to login, then back after signing in.
    page.goto(f"{base_url}/app/#/progress")
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill("definitely wrong pw")
    page.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("alert")).to_contain_text("Email or password is incorrect")
    expect(page.get_by_label("Email")).to_have_value(email)  # input preserved on error

    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Progress")


def test_password_reset_journey(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page).to_have_url(re.compile("#/login"))

    page.get_by_role("link", name="Forgot password?").click()
    # Wait for the route change: the login page has an "Email" field too, and filling it
    # before the forgot-password view renders submits an empty form (failed on CI only).
    expect(page.get_by_role("heading", name="Reset your password")).to_be_visible()
    page.get_by_label("Email").fill(email)
    page.get_by_role("button", name="Send reset link").click()
    expect(page.get_by_role("alert")).to_contain_text("we've sent a link")

    page.goto(mailpit.latest_link(email, "reset"))
    expect(page).not_to_have_url(re.compile("token"))  # removed from the address bar
    page.get_by_label("New password").fill("short")
    page.get_by_role("button", name="Save new password").click()
    expect(page.get_by_text("Use at least 10 characters.")).to_be_visible()
    page.get_by_label("New password").fill("a fresh new passphrase")
    page.get_by_role("button", name="Save new password").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Hi, Asha")


def test_settings_profile_and_devices(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("link", name="Settings", exact=True).click()
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()
    expect(page.get_by_text("This device")).to_be_visible()

    profile = page.get_by_role("region", name="Profile")
    profile.get_by_label("Name").fill("Asha K")
    profile.get_by_role("button", name="Save").click()
    expect(profile.get_by_text("Saved.")).to_be_visible()
    expect(page.locator(".account__name")).to_have_text("Asha K")

    page.get_by_label("Current password").fill("wrong current pw")
    page.get_by_label("New password").fill("another fine passphrase")
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("Incorrect password.")).to_be_visible()  # inline, on the field
    expect(page.get_by_label("Current password")).to_have_attribute("aria-invalid", "true")


def test_existing_email_signup_looks_identical(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.get_by_role("button", name="Account menu").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    register(page, base_url, email)  # same screen as a brand-new address


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_app_accessibility(browser: Browser, base_url: str, mailpit: Mailpit, theme: str) -> None:
    ctx = browser.new_context(
        viewport={"width": 1366, "height": 860},
        color_scheme=theme,  # type: ignore[arg-type]
        reduced_motion="reduce",
    )
    page = ctx.new_page()
    axe = Axe()
    opts = {
        "runOnly": {
            "type": "tag",
            "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
        }
    }
    failures: list[str] = []
    for route in ["login", "register", "forgot"]:
        page.goto(f"{base_url}/app/#/{route}")
        page.wait_for_selector("h1")
        r = axe.run(page, options=opts)
        if r.violations_count:
            failures.append(f"{route}: {r.generate_report()}")
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    for route in ["dashboard", "career", "settings"]:
        page.goto(f"{base_url}/app/#/{route}")
        page.wait_for_selector("h1")
        page.wait_for_load_state("networkidle")
        r = axe.run(page, options=opts)
        if r.violations_count:
            failures.append(f"{route}: {r.generate_report()}")
    ctx.close()
    assert not failures, "\n\n".join(failures)


def test_app_screenshots(browser: Browser, base_url: str, mailpit: Mailpit, artifacts) -> None:  # type: ignore[no-untyped-def]
    for name, vp in [
        ("android-360", {"width": 360, "height": 780}),
        ("laptop-1366", {"width": 1366, "height": 860}),
    ]:
        ctx = browser.new_context(viewport=vp, reduced_motion="reduce")
        page = ctx.new_page()
        page.goto(f"{base_url}/app/#/login")
        page.wait_for_selector("h1")
        page.screenshot(path=str(artifacts / f"app-login-{name}.png"), full_page=True)
        email = _email()
        register(page, base_url, email)
        verify(page, mailpit, email)
        page.screenshot(path=str(artifacts / f"app-dashboard-{name}.png"), full_page=True)
        page.goto(f"{base_url}/app/#/settings")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(artifacts / f"app-settings-{name}.png"), full_page=True)
        ctx.close()


def test_google_sign_in_hidden_when_not_configured(ctx: BrowserContext, base_url: str) -> None:
    # The e2e server has no Google client, so no broken button is shown.
    page = ctx.new_page()
    page.goto(f"{base_url}/app/#/login")
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.get_by_role("link", name="Continue with Google")).to_have_count(0)
    # Coming back from a cancelled Google sign-in explains what happened.
    page.goto(f"{base_url}/app/#/login?google=cancelled")
    expect(page.get_by_text("Google sign-in was cancelled. Nothing changed.")).to_be_visible()
    # The start URL never sends anyone to Google when it isn't configured.
    page.goto(f"{base_url}/api/v1/auth/google/start")
    expect(page.get_by_text("Google sign-in isn't set up yet.")).to_be_visible()
