"""Onboarding, profile, resume review and Career Intelligence in a real browser."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, BrowserContext, Page, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import _email, register, verify

pytestmark = pytest.mark.e2e

RESUME = """Asha Kumar

EDUCATION
B.Com, 2020 - 2023
XYZ College, Pune
Percentage: 78%

SKILLS
SQL, Excel, Power BI

EXPERIENCE
MIS Intern at Acme Pvt Ltd, Jan 2024 - Jun 2024
- Built weekly reports in Excel
"""


def _signed_in(ctx: BrowserContext, base_url: str, mailpit: Mailpit) -> Page:
    page = ctx.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    return page


def test_manual_onboarding_to_scored_goal(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    page.get_by_role("link", name="Start").click()
    expect(page.get_by_role("heading", name="How do you want to start?")).to_be_visible()
    page.get_by_role("button", name=re.compile("Enter details myself")).click()

    # Education
    expect(page.get_by_role("heading", name="Education", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Add education").click()
    page.get_by_label("Qualification").fill("B.Com")
    page.get_by_label("Level").select_option("undergraduate")
    page.get_by_label("Grading system").select_option("percentage")
    page.get_by_label("Score").fill("78")
    page.get_by_role("button", name="Add education", exact=True).last.click()
    expect(page.locator(".facts__title", has_text="B.Com")).to_be_visible()
    page.get_by_role("button", name="Continue").click()

    # Skills (one with an inline duplicate error)
    for skill in ["SQL", "Excel"]:
        page.get_by_role("button", name="Add skill").first.click()
        page.get_by_label("Skill", exact=True).fill(skill)
        page.locator("form").get_by_role("button", name="Add skill").click()
        expect(page.locator(".facts__title", has_text=skill)).to_be_visible()
    page.get_by_role("button", name="Add skill").first.click()
    page.get_by_label("Skill", exact=True).fill("sql")
    page.locator("form").get_by_role("button", name="Add skill").click()
    expect(
        page.locator(".field__error", has_text="This skill is already in your profile.")
    ).to_be_visible()
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Continue").click()

    # Experience step can be skipped
    page.get_by_role("button", name="Skip for now").click()

    # Goal
    page.get_by_label("Target role").fill("Junior Data Analyst")
    page.get_by_role("button", name="Add goal").click()
    expect(page.locator(".facts__title", has_text="Junior Data Analyst")).to_contain_text("Primary")
    page.get_by_role("button", name="Continue").click()

    # Preferences
    page.get_by_label("Preferred cities").fill("Pune, Mumbai")
    page.get_by_text("Hybrid", exact=True).click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Preferences saved.")).to_be_visible()
    page.get_by_role("button", name="Continue").click()

    # Confirm
    expect(page.get_by_role("heading", name="Confirm your profile")).to_be_visible()
    page.get_by_role("button", name="Confirm profile").click()
    # With a confirmed profile and a catalogue role, the next step is planning (roadmap).
    expect(page.get_by_text("Plan your path to Junior Data Analyst")).to_be_visible()
    expect(page.get_by_role("meter", name="Fit for Junior Data Analyst")).to_be_visible()

    # Career: deterministic score with an explanation
    page.locator(".app-side").get_by_role("link", name="Career").click()
    expect(page.get_by_text("Draft", exact=True)).to_be_visible()
    expect(page.get_by_text("Scored as: Data Analyst")).to_be_visible()
    page.get_by_text("Why this score").first.click()
    expect(page.get_by_role("table", name="How the score is calculated")).to_be_visible()
    expect(page.get_by_text("Only confirmed profile details are used.")).to_be_visible()
    expect(page.get_by_text("Job listings aren't available yet")).to_be_visible()


def test_resume_upload_review_and_delete(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit, tmp_path: Path
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    resume = tmp_path / "asha.txt"
    resume.write_text(RESUME, encoding="utf-8")
    page.goto(f"{base_url}/app/#/profile/resume")
    expect(page.get_by_role("heading", name="Resumes")).to_be_visible()
    page.get_by_label("Resume file").set_input_files(str(resume))
    page.get_by_role("button", name="Upload", exact=True).click()
    expect(page.get_by_text("Ready to review")).to_be_visible(timeout=30_000)
    page.get_by_role("link", name="Review").click()

    review = page.locator(".panel--review")
    expect(review.get_by_role("heading", name="Review suggestions")).to_be_visible()
    expect(review.get_by_text("From your document").first).to_be_visible()
    review.get_by_role("button", name="Accept SQL").click()
    expect(
        page.locator("#h-skills").locator("..").locator("..").get_by_text("SQL", exact=True)
    ).to_be_visible()
    review.get_by_role("button", name="Reject Excel").click()
    expect(review.get_by_role("button", name="Accept Excel")).to_have_count(0)

    # Delete the resume: the document-only fact goes with it
    page.goto(f"{base_url}/app/#/profile/resume")
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name=re.compile("^Delete")).click()
    expect(page.get_by_text("No resumes yet.")).to_be_visible()
    page.goto(f"{base_url}/app/#/profile")
    expect(page.get_by_text("No skills yet.", exact=False)).to_be_visible()


def test_spoofed_upload_is_rejected(
    ctx: BrowserContext, base_url: str, mailpit: Mailpit, tmp_path: Path
) -> None:
    page = _signed_in(ctx, base_url, mailpit)
    fake = tmp_path / "resume.pdf"
    fake.write_bytes(b"MZ\x90\x00not really a pdf")
    page.goto(f"{base_url}/app/#/profile/resume")
    page.get_by_label("Resume file").set_input_files(str(fake))
    page.get_by_role("button", name="Upload", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text="isn't supported")).to_be_visible()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_profile_pages_accessibility(
    browser: Browser, base_url: str, mailpit: Mailpit, theme: str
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
    # Some content so lists and meters render
    page.goto(f"{base_url}/app/#/profile")
    page.get_by_label("Target role").fill("Data Analyst")
    page.get_by_role("button", name="Add goal").click()
    expect(page.locator(".facts__title", has_text="Data Analyst")).to_be_visible()
    failures = []
    for route in [
        "profile",
        "onboarding?step=start",
        "onboarding?step=education",
        "onboarding?step=preferences",
        "profile/resume",
        "career",
        "dashboard",
    ]:
        page.goto(f"{base_url}/app/#/{route}")
        page.wait_for_selector("h1")
        page.wait_for_load_state("networkidle")
        expect(page.locator(".loading")).to_have_count(0, timeout=10_000)
        r = axe.run(page, options=opts)
        if r.violations_count:
            failures.append(f"{route}: {r.generate_report()}")
    c.close()
    assert not failures, "\n\n".join(failures)


def test_profile_screenshots(browser: Browser, base_url: str, mailpit: Mailpit, artifacts) -> None:  # type: ignore[no-untyped-def]
    for name, vp in [
        ("android-360", {"width": 360, "height": 780}),
        ("laptop-1366", {"width": 1366, "height": 860}),
    ]:
        c = browser.new_context(viewport=vp, reduced_motion="reduce")
        page = _signed_in(c, base_url, mailpit)
        page.goto(f"{base_url}/app/#/profile")
        page.get_by_label("Target role").fill("Data Analyst")
        page.get_by_role("button", name="Add goal").click()
        expect(page.locator(".facts__title", has_text="Data Analyst")).to_be_visible()
        for route in ["profile", "career", "onboarding?step=start", "profile/resume"]:
            page.goto(f"{base_url}/app/#/{route}")
            page.wait_for_selector("h1")
            page.wait_for_load_state("networkidle")
            expect(page.locator(".loading")).to_have_count(0, timeout=10_000)
            assert (
                page.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                <= 0
            ), route
            page.screenshot(
                path=str(artifacts / f"app-{route.split('?')[0].replace('/', '-')}-{name}.png"),
                full_page=True,
            )
        c.close()
