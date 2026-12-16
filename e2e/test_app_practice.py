"""Speaking practice (CLAUDE.md §9 communication coaching, §4 accessibility)."""

from __future__ import annotations

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, BrowserContext, Page, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import _email, register, verify

pytestmark = pytest.mark.e2e

AXE = {
    "runOnly": {
        "type": "tag",
        "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
    }
}


def _signed_in(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> Page:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    return page


def _open_practice(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/app/#/interview")
    page.get_by_role("link", name="Open speaking practice").click()
    expect(page.get_by_role("heading", name="Speaking practice", level=1)).to_be_visible()


def test_structured_practice_text(browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    c = browser.new_context(viewport={"width": 1366, "height": 860})
    page = _signed_in(c, base_url, mailpit)
    _open_practice(page, base_url)
    page.get_by_label("Practice mode").select_option("structured")
    expect(
        page.locator("#main").get_by_text("Tell me about a time you had to finish")
    ).to_be_visible()
    page.get_by_label("Your answer").fill(
        "When our demo moved up a week, I split the work into small tasks and we finished on "
        "time, which reduced risk for the launch."
    )
    page.get_by_role("button", name="Get feedback").click()
    fb = page.locator("section", has=page.get_by_role("heading", name="Feedback"))
    expect(fb).to_be_visible()
    expect(fb.get_by_text("Structure: result")).to_be_visible()
    expect(fb.get_by_text(re.compile("not measured \\(voice only\\)"))).to_be_visible()
    expect(
        fb.get_by_text(re.compile("Not assessed: grammar, vocabulary, relevance"))
    ).to_be_visible()
    # History lists it; delete removes it.
    hist = page.locator("section", has=page.get_by_role("heading", name="Your attempts"))
    expect(hist.locator(".iv-history__item")).to_have_count(1)
    hist.get_by_role("button", name=re.compile("^Delete attempt")).click()
    expect(hist.get_by_text("No attempts in this mode yet.")).to_be_visible()
    # The answer stays for another try; empty answers are refused with a clear message.
    expect(page.get_by_label("Your answer")).not_to_have_value("")
    page.get_by_label("Your answer").fill("")
    page.get_by_role("button", name="Get feedback").click()
    expect(page.locator("#main").get_by_text("Say or type something first.")).to_be_visible()
    c.close()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_practice_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, theme: str
) -> None:
    c = browser.new_context(
        viewport={"width": 1366, "height": 860}, color_scheme=theme, reduced_motion="reduce"
    )  # type: ignore[arg-type]
    page = _signed_in(c, base_url, mailpit)
    _open_practice(page, base_url)
    page.get_by_label("Practice mode").select_option("summarize")
    page.get_by_label("Your answer").fill("Customers left at payment; fixes raised orders.")
    page.get_by_role("button", name="Get feedback").click()
    expect(page.get_by_role("heading", name="Feedback")).to_be_visible()
    r = Axe().run(page, options=AXE)
    c.close()
    assert not r.violations_count, r.generate_report()


def test_practice_mobile_layout(
    browser: Browser, base_url: str, mailpit: Mailpit, artifacts
) -> None:  # type: ignore[no-untyped-def]
    c = browser.new_context(viewport={"width": 360, "height": 780}, reduced_motion="reduce")
    page = _signed_in(c, base_url, mailpit)
    _open_practice(page, base_url)
    page.get_by_label("Practice mode").select_option("technical")
    page.get_by_label("Your answer").fill(
        "An API lets programs talk, for example a weather app requests data because it needs it."
    )
    page.get_by_role("button", name="Get feedback").click()
    expect(page.get_by_role("heading", name="Feedback")).to_be_visible()
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 0
    page.screenshot(path=str(artifacts / "app-practice-android-360.png"), full_page=True)
    c.close()
