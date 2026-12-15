"""Landing page: renders cleanly, every link works, accessible, responsive, themeable."""

from __future__ import annotations

import contextlib
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, ConsoleMessage, Page, expect

VIEWPORTS = {
    "android-360": {"width": 360, "height": 780},
    "android-412": {"width": 412, "height": 915},
    "tablet-768": {"width": 768, "height": 1024},
    "laptop-1366": {"width": 1366, "height": 768},
}

PAGES = ["/", "/privacy.html", "/browsers.html", "/app/"]


def _collect_errors(page: Page) -> list[str]:
    errors: list[str] = []

    def on_console(msg: ConsoleMessage) -> None:
        if msg.type == "error":
            errors.append(f"console: {msg.text}")

    page.on("console", on_console)
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.on("requestfailed", lambda req: errors.append(f"requestfailed: {req.url} {req.failure}"))
    page.on(
        "response",
        lambda r: errors.append(f"http {r.status}: {r.url}") if r.status >= 400 else None,
    )
    return errors


@pytest.mark.e2e
@pytest.mark.parametrize("path", PAGES)
def test_page_loads_without_errors(page: Page, base_url: str, path: str) -> None:
    errors = _collect_errors(page)
    page.goto(base_url + path, wait_until="networkidle")
    assert errors == []


@pytest.mark.e2e
def test_hero_and_primary_actions_visible_above_fold(browser: Browser, base_url: str) -> None:
    for name, vp in VIEWPORTS.items():
        ctx = browser.new_context(viewport=vp)
        page = ctx.new_page()
        page.goto(base_url + "/")
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        # Top bar actions must always be visible (no hidden menu).
        nav = page.get_by_role("navigation", name="Primary")
        for label in ["How It Works", "Log In", "Get Started Free"]:
            link = nav.get_by_role("link", name=label)
            expect(link).to_be_visible()
            box = link.bounding_box()
            assert box is not None and box["y"] + box["height"] <= vp["height"], (name, label)
        for label in ["Upload Resume & Start", "Explore Without Resume"]:
            expect(page.get_by_role("link", name=label)).to_be_visible()
        ctx.close()


@pytest.mark.e2e
@pytest.mark.parametrize("vp_name", list(VIEWPORTS))
def test_no_horizontal_scroll(browser: Browser, base_url: str, vp_name: str) -> None:
    ctx = browser.new_context(viewport=VIEWPORTS[vp_name])
    page = ctx.new_page()
    for path in PAGES:
        page.goto(base_url + path)
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert overflow <= 0, (vp_name, path, overflow)
    ctx.close()


@pytest.mark.e2e
def test_every_link_resolves(page: Page, base_url: str) -> None:
    checked: set[str] = set()
    for path in PAGES:
        page.goto(base_url + path)
        hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
        for href in hrefs:
            if href.startswith("#/"):
                continue  # in-app route, exercised by test_app_auth.py
            if href.startswith("#"):
                assert page.locator(href).count() == 1, f"{path}: missing anchor {href}"
                continue
            url = urljoin(base_url + path, href)
            parsed = urlparse(url)
            assert parsed.netloc == urlparse(base_url).netloc, f"external link: {href}"
            target = url.split("#", 1)[0]
            if target in checked:
                continue
            with urllib.request.urlopen(target) as r:  # noqa: S310 — local test server
                assert r.status == 200, href
            checked.add(target)


@pytest.mark.e2e
def test_how_it_works_link_scrolls_to_section(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.get_by_role("link", name="How It Works").click()
    expect(page.get_by_role("heading", name="How it works")).to_be_in_viewport()


@pytest.mark.e2e
def test_skip_link_is_first_focus_and_works(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.keyboard.press("Tab")
    focused = page.evaluate("document.activeElement.textContent.trim()")
    assert focused == "Skip to content"
    expect(page.locator(".skip-link")).to_be_visible()
    page.keyboard.press("Enter")
    assert page.evaluate("location.hash") == "#main"


@pytest.mark.e2e
@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("path", PAGES)
def test_axe_accessibility(browser: Browser, base_url: str, theme: str, path: str) -> None:
    ctx = browser.new_context(
        viewport={"width": 1366, "height": 800},
        color_scheme=theme,  # type: ignore[arg-type]
        reduced_motion="reduce",
    )
    page = ctx.new_page()
    page.goto(base_url + path, wait_until="networkidle")
    results = Axe().run(
        page,
        options={
            "runOnly": {
                "type": "tag",
                "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"],
            }
        },
    )
    ctx.close()
    assert results.violations_count == 0, results.generate_report()


@pytest.mark.e2e
def test_theme_picker_persists_choice(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.get_by_role("radio", name="Light").check()
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    bg_light = page.evaluate("getComputedStyle(document.body).backgroundColor")
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    page.get_by_role("radio", name="Dark").check()
    bg_dark = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert bg_light != bg_dark
    page.get_by_role("radio", name="System").check()
    assert page.evaluate("document.documentElement.dataset.theme") is None


@pytest.mark.e2e
def test_page_weight_budget(page: Page, base_url: str) -> None:
    total = {"bytes": 0}

    def on_response(r):  # type: ignore[no-untyped-def]
        with contextlib.suppress(Exception):  # redirects have no body
            total["bytes"] += len(r.body())

    page.on("response", on_response)
    page.goto(base_url + "/", wait_until="networkidle")
    # Budget: landing page under 100 KB uncompressed (slow mobile data).
    assert total["bytes"] < 100_000, total


@pytest.mark.e2e
def test_screenshots_for_review(browser: Browser, base_url: str, artifacts: Path) -> None:
    for theme in ["dark", "light"]:
        for name in ["android-360", "laptop-1366"]:
            ctx = browser.new_context(
                viewport=VIEWPORTS[name],
                color_scheme=theme,
                reduced_motion="reduce",  # type: ignore[arg-type]
            )
            page = ctx.new_page()
            page.goto(base_url + "/", wait_until="networkidle")
            page.screenshot(path=str(artifacts / f"landing-{theme}-{name}.png"), full_page=True)
            ctx.close()
