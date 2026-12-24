"""Learning Hub in a real browser: upload, index, cited search, abstention, delete."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, BrowserContext, Page, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import _email, register, verify

pytestmark = pytest.mark.e2e

NOTES = (
    "# Networking notes\n\n"
    "A subnet mask divides an IP address into a network part and a host part.\n\n"
    "Routers forward packets between networks using routing tables.\n"
)


def _signed_in(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> Page:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    return page


def _upload_ready(page: Page, base_url: str, tmp_path: Path) -> None:
    f = tmp_path / "networking.md"
    f.write_text(NOTES, encoding="utf-8")
    page.goto(f"{base_url}/app/#/learning")
    expect(page.get_by_role("heading", name="Your library")).to_be_visible()
    page.get_by_label("Add a document").set_input_files(str(f))
    page.get_by_role("button", name="Upload", exact=True).click()
    expect(page.locator(".facts__title", has_text="networking").locator(".pill")).to_have_text(
        "Ready", timeout=30_000
    )


def test_upload_search_cite_delete(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit, tmp_path: Path
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    page.on("dialog", lambda d: d.accept())
    _upload_ready(page, base_url, tmp_path)
    # No AI provider is approved, so summaries and quizzes say so instead of pretending.
    study = page.get_by_role("region", name="Summaries and quizzes")
    expect(study.get_by_text("Not available yet")).to_be_visible()
    expect(study.get_by_role("button", name="Create quiz")).to_have_count(0)

    page.get_by_label("Your question").fill("What does a subnet mask divide?")
    page.get_by_role("button", name="Search", exact=True).click()
    result = page.locator(".lh-result").first
    expect(result.locator("mark").first).to_be_visible()
    expect(result.locator(".lh-result__cite")).to_contain_text("networking")
    result.get_by_text(re.compile("^Open in networking")).click()
    expect(page.locator(".lh-chunk--cited")).to_contain_text("subnet mask")

    page.get_by_label("Your question").fill("Who won the cricket world cup?")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.locator("#main").get_by_text("No grounded answer.")).to_be_visible()
    expect(page.locator(".iv-history__item")).to_have_count(0)  # history refreshes on reload
    page.reload()
    expect(page.locator(".iv-history__item")).to_have_count(2)

    page.get_by_role("button", name=re.compile("^Delete networking")).click()
    expect(page.get_by_text("No documents yet")).to_be_visible()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_learning_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, theme: str, tmp_path: Path
) -> None:
    c = browser.new_context(
        viewport={"width": 1366, "height": 860}, color_scheme=theme, reduced_motion="reduce"
    )  # type: ignore[arg-type]
    page = _signed_in(c, base_url, mailpit)
    axe = Axe()
    opts = {
        "runOnly": {
            "type": "tag",
            "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
        }
    }
    failures = []
    page.goto(f"{base_url}/app/#/learning")
    expect(page.get_by_role("heading", name="Your library")).to_be_visible()
    r = axe.run(page, options=opts)
    if r.violations_count:
        failures.append(f"empty: {r.generate_report()}")
    _upload_ready(page, base_url, tmp_path)
    page.get_by_label("Your question").fill("subnet mask")
    page.get_by_role("button", name="Search", exact=True).click()
    page.locator(".lh-result").first.get_by_text(re.compile("^Open in")).click()
    expect(page.locator(".lh-chunk--cited")).to_be_visible()
    r = axe.run(page, options=opts)
    if r.violations_count:
        failures.append(f"results: {r.generate_report()}")
    c.close()
    assert not failures, "\n\n".join(failures)


def test_learning_screenshots(
    browser: Browser, base_url: str, mailpit: Mailpit, artifacts, tmp_path: Path
) -> None:  # type: ignore[no-untyped-def]
    for name, vp in [
        ("android-360", {"width": 360, "height": 780}),
        ("laptop-1366", {"width": 1366, "height": 860}),
    ]:
        c = browser.new_context(viewport=vp, reduced_motion="reduce")
        page = _signed_in(c, base_url, mailpit)
        _upload_ready(page, base_url, tmp_path)
        page.get_by_label("Your question").fill("What does a subnet mask divide?")
        page.get_by_role("button", name="Search", exact=True).click()
        expect(page.locator(".lh-result").first).to_be_visible()
        assert (
            page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            <= 0
        )
        page.screenshot(path=str(artifacts / f"app-learning-{name}.png"), full_page=True)
        c.close()
