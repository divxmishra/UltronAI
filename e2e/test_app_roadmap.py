"""Roadmap and Progress journeys (CLAUDE.md §8, §3, §4)."""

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


def _with_goal(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> Page:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.goto(f"{base_url}/app/#/profile")
    page.get_by_label("Target role").fill("Data Analyst")
    page.get_by_role("button", name="Add goal").click()
    expect(page.locator(".facts__title", has_text="Data Analyst")).to_be_visible()
    return page


def _accepted_roadmap(page: Page, base_url: str) -> None:
    page.goto(f"{base_url}/app/#/career")
    page.get_by_role("link", name="Roadmap for Data Analyst").click()
    page.get_by_label("Hours you can spend per week").fill("7")
    page.get_by_role("button", name="Propose a roadmap").click()
    expect(page.get_by_role("heading", name=re.compile("Proposed roadmap"))).to_be_visible()
    page.get_by_role("button", name="Accept").click()
    expect(page.get_by_role("heading", name="Learning progress")).to_be_visible()


def test_roadmap_approval_progress_and_update(
    browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    c = browser.new_context(viewport={"width": 1366, "height": 860})
    page = _with_goal(c, base_url, mailpit)
    # Progress starts honest: a goal but no roadmap.
    page.goto(f"{base_url}/app/#/progress")
    expect(page.locator("#main").get_by_text("No roadmap yet.")).to_be_visible()

    _accepted_roadmap(page, base_url)
    first = page.locator(".rm-task").first
    expect(first).to_contain_text("Learn the core ideas of sql")
    expect(page.locator(".rm-task")).to_have_count(6)  # short list first
    first.locator("summary").click()
    first.get_by_label("Status").select_option("done")
    first.get_by_role("button", name="Save").click()
    # Done tasks leave the "next" list; "Show all" brings them back.
    expect(page.locator(".rm-task").first).not_to_contain_text("Learn the core ideas of sql")
    page.get_by_role("button", name=re.compile("^Show all")).click()
    expect(page.locator(".rm-task").first).to_contain_text("Done")
    expect(page.locator("#main").get_by_text(re.compile("^1 of \\d+ tasks done"))).to_be_visible()
    # Learning progress never claims the skill.
    expect(page.locator(".skill-row", has_text="sql:")).to_contain_text("Not in profile")

    # Adding a confirmed skill doesn't edit the roadmap; it offers an update with a diff.
    page.goto(f"{base_url}/app/#/profile")
    page.get_by_role("button", name="Add skill").first.click()
    page.get_by_label("Skill", exact=True).fill("SQL")
    page.locator("form").get_by_role("button", name="Add skill").click()
    expect(page.locator(".facts__title", has_text="SQL")).to_be_visible()
    page.goto(f"{base_url}/app/#/career")
    page.get_by_role("link", name="Roadmap for Data Analyst").click()
    page.get_by_role("button", name="Review the update").click()
    prop = page.locator(".rm-proposal")
    expect(prop.get_by_text("Learn the core ideas of sql")).to_be_visible()  # in "Removed"
    prop.get_by_role("button", name="Reject").click()
    expect(page.get_by_role("heading", name="Next tasks")).to_be_visible()  # old roadmap kept

    page.goto(f"{base_url}/app/#/progress")
    expect(page.locator("#main").get_by_text(re.compile("1 of \\d+ tasks done"))).to_be_visible()
    c.close()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_roadmap_and_progress_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, theme: str
) -> None:
    c = browser.new_context(
        viewport={"width": 1366, "height": 860}, color_scheme=theme, reduced_motion="reduce"
    )  # type: ignore[arg-type]
    page = _with_goal(c, base_url, mailpit)
    _accepted_roadmap(page, base_url)
    page.locator(".rm-task").first.locator("summary").click()
    failures = []
    r = Axe().run(page, options=AXE)
    if r.violations_count:
        failures.append(f"roadmap: {r.generate_report()}")
    page.goto(f"{base_url}/app/#/progress")
    expect(page.get_by_role("heading", name="Roadmaps")).to_be_visible()
    r = Axe().run(page, options=AXE)
    if r.violations_count:
        failures.append(f"progress: {r.generate_report()}")
    c.close()
    assert not failures, "\n\n".join(failures)


def test_roadmap_mobile(browser: Browser, base_url: str, mailpit: Mailpit, artifacts) -> None:  # type: ignore[no-untyped-def]
    c = browser.new_context(viewport={"width": 360, "height": 780}, reduced_motion="reduce")
    page = _with_goal(c, base_url, mailpit)
    _accepted_roadmap(page, base_url)
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 0
    page.screenshot(path=str(artifacts / "app-roadmap-android-360.png"), full_page=True)
    page.goto(f"{base_url}/app/#/progress")
    expect(page.get_by_role("heading", name="Roadmaps")).to_be_visible()
    page.screenshot(path=str(artifacts / "app-progress-android-360.png"), full_page=True)
    c.close()
