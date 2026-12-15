"""Interview Studio in a real browser: plan, answer, pause, reload recovery, report."""

from __future__ import annotations

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, BrowserContext, Page, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import _email, register, verify

pytestmark = pytest.mark.e2e

ANSWER = (
    "When I worked on a college project I built the backend API and wrote tests. I chose a "
    "simple design so the team could follow it, and the result was fewer bugs at the demo."
)


def _signed_in(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> Page:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    return page


def _plan(page: Page, base_url: str, kind: str = "hr", duration: str = "5") -> None:
    page.goto(f"{base_url}/app/#/interview")
    expect(page.get_by_role("heading", name="New interview")).to_be_visible()
    page.get_by_label("Target role").select_option("__other")
    page.get_by_label("Role title").fill("Backend Developer")
    page.get_by_label("Interview type").select_option(kind)
    page.get_by_label("Duration").select_option(duration)
    page.get_by_label("Follow-up questions").select_option("0")
    page.get_by_role("button", name="Plan interview").click()
    expect(page.get_by_role("heading", name="Your plan")).to_be_visible()


def test_text_interview_end_to_end(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    page.on("dialog", lambda d: d.accept())
    _plan(page, base_url, duration="10")
    expect(page.locator("#main").get_by_text("Voice interviews arrive")).to_have_count(
        0
    )  # setup is gone
    page.get_by_role("button", name="Start interview").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of \d+"))).to_be_visible()

    # Draft survives a reload; the reload pauses the clock and needs an explicit resume.
    page.get_by_label("Your answer").fill("Partial draft about myself")
    page.wait_for_timeout(1800)  # draft autosave debounce
    page.reload()
    expect(
        page.locator("#main").get_by_text(re.compile("paused because the page reloaded"))
    ).to_be_visible()
    expect(page.get_by_label("Your answer")).to_have_value("Partial draft about myself")
    expect(page.get_by_role("button", name="Submit answer")).to_be_disabled()
    page.get_by_role("button", name="Resume").click()

    # Short answer → one neutral reminder, same question.
    page.get_by_label("Your answer").fill("ok")
    page.get_by_role("button", name="Submit answer").click()
    expect(page.locator("#main").get_by_text("That answer looks very short")).to_be_visible()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of"))).to_be_visible()
    page.get_by_label("Your answer").fill(ANSWER)
    page.get_by_role("button", name="Submit answer").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 2 of"))).to_be_visible()

    # Pause keeps the question; skip is recorded as not answered.
    page.get_by_role("button", name="Pause").click()
    expect(
        page.locator("#main").get_by_text(re.compile("Paused. Your answer is saved"))
    ).to_be_visible()
    page.get_by_role("button", name="Resume").click()
    page.get_by_role("button", name="Skip").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 3 of"))).to_be_visible()

    page.get_by_role("button", name="End").click()
    expect(page.get_by_role("heading", name="Interview report")).to_be_visible()
    expect(page.locator("#main").get_by_text("Not assessed", exact=True)).to_be_visible()
    expect(
        page.locator("#main").get_by_text(re.compile(r"You answered 1 of 3 questions"))
    ).to_be_visible()
    page.locator("#main").get_by_text(re.compile(r"^2\. .* Skipped")).click()
    expect(
        page.locator(".iv-turn")
        .nth(1)
        .get_by_text("No answer recorded. This isn't counted as wrong.")
    ).to_be_visible()

    # Dispute → reassessment keeps the original.
    page.locator("#main").get_by_text(re.compile(r"^1\. .* Answered")).click()
    page.locator("#main").get_by_text("Disagree with this assessment?").first.click()
    page.get_by_label("Why you disagree with question 1").fill("I covered the main points.")
    page.get_by_role("button", name="Send dispute").first.click()
    expect(page.get_by_role("heading", name="Disputes and reassessments")).to_be_visible()
    page.get_by_role("button", name="Request reassessment").click()
    expect(
        page.locator("#main").get_by_text(re.compile("^Reassessed .*same deterministic evaluator"))
    ).to_be_visible()

    # History and dashboard reflect it.
    page.goto(f"{base_url}/app/#/interview")
    expect(page.locator(".iv-history__item")).to_have_count(1)
    page.goto(f"{base_url}/app/#/dashboard")
    expect(page.get_by_role("heading", name="Last interview")).to_be_visible()


def test_unfinished_interview_banner(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    _plan(page, base_url, kind="behavioral")
    page.get_by_role("button", name="Start interview").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of"))).to_be_visible()
    page.goto(f"{base_url}/app/#/interview")
    expect(page.locator("#main").get_by_text("Unfinished interview")).to_be_visible()
    page.get_by_role("link", name="Resume").click()
    # Navigating back is a fresh load of an active session: resume is explicit.
    expect(page.get_by_role("button", name="Resume")).to_be_visible()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_interview_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, theme: str
) -> None:
    c = browser.new_context(
        viewport={"width": 1366, "height": 860}, color_scheme=theme, reduced_motion="reduce"
    )  # type: ignore[arg-type]
    page = _signed_in(c, base_url, mailpit)
    page.on("dialog", lambda d: d.accept())
    axe = Axe()
    opts = {
        "runOnly": {
            "type": "tag",
            "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
        }
    }
    failures = []

    def check(name: str) -> None:
        page.wait_for_load_state("networkidle")
        expect(page.locator(".loading")).to_have_count(0, timeout=10_000)
        r = axe.run(page, options=opts)
        if r.violations_count:
            failures.append(f"{name}: {r.generate_report()}")

    page.goto(f"{base_url}/app/#/interview")
    expect(page.get_by_role("heading", name="New interview")).to_be_visible()
    check("studio")
    _plan(page, base_url)
    check("plan")
    page.get_by_role("button", name="Start interview").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of"))).to_be_visible()
    check("live")
    page.get_by_label("Your answer").fill(ANSWER)
    page.get_by_role("button", name="Submit answer").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 2 of"))).to_be_visible()
    page.get_by_role("button", name="End").click()
    expect(page.get_by_role("heading", name="Interview report")).to_be_visible()
    page.locator("#main").get_by_text(re.compile(r"^1\. ")).click()
    check("report")
    c.close()
    assert not failures, "\n\n".join(failures)


def test_interview_screenshots(
    browser: Browser, base_url: str, mailpit: Mailpit, artifacts
) -> None:  # type: ignore[no-untyped-def]
    for name, vp in [
        ("android-360", {"width": 360, "height": 780}),
        ("laptop-1366", {"width": 1366, "height": 860}),
    ]:
        c = browser.new_context(viewport=vp, reduced_motion="reduce")
        page = _signed_in(c, base_url, mailpit)
        page.on("dialog", lambda d: d.accept())

        def shot(label: str, page: Page = page, name: str = name) -> None:
            page.wait_for_load_state("networkidle")
            expect(page.locator(".loading")).to_have_count(0, timeout=10_000)
            assert (
                page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                <= 0
            ), label
            page.screenshot(
                path=str(artifacts / f"app-interview-{label}-{name}.png"), full_page=True
            )

        page.goto(f"{base_url}/app/#/interview")
        expect(page.get_by_role("heading", name="New interview")).to_be_visible()
        shot("studio")
        _plan(page, base_url, kind="behavioral")
        page.get_by_role("button", name="Start interview").click()
        expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of"))).to_be_visible()
        shot("live")
        page.get_by_label("Your answer").fill(ANSWER)
        page.get_by_role("button", name="Submit answer").click()
        page.get_by_role("button", name="End").click()
        expect(page.get_by_role("heading", name="Interview report")).to_be_visible()
        shot("report")
        c.close()
