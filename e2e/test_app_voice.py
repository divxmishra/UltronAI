"""Voice in Interview Studio (CLAUDE.md §9, §19, §21).

Headless Chromium has no speech engine, so these tests use Chromium's fake microphone and a
scripted stand-in for *on-device* SpeechRecognition. They verify our behaviour: consent before
the microphone, dictation into an editable answer, voice answers recorded with confidence, no
automatic microphone after reload, and a clean text fallback when on-device recognition isn't
available. Real recognition quality must be checked manually on a real browser.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, expect

from e2e.conftest import Mailpit
from e2e.test_app_auth import _email, register, verify

pytestmark = pytest.mark.e2e

# Stand-in for Chrome's on-device recogniser. Records every start() so tests can prove the
# microphone is never started without a click.
FAKE_ON_DEVICE = """
(() => {
  window.__recStarts = 0;
  window.__recProcessLocally = [];
  class FakeRecognition {
    static async available(opts) {
      return opts && opts.processLocally ? "available" : "unavailable";
    }
    static async install() { return true; }
    constructor() {
      this.processLocally = false;
      this.continuous = false;
      this.interimResults = false;
    }
    start() {
      window.__recStarts++;
      window.__recProcessLocally.push(this.processLocally);
      this._t = setTimeout(() => {
        const alt = {
          transcript: "I built the API and wrote tests which reduced bugs",
          confidence: 0.42,
        };
        const res = Object.assign([alt], { isFinal: true });
        this.onresult && this.onresult({ resultIndex: 0, results: [res] });
      }, 300);
    }
    stop() { clearTimeout(this._t); setTimeout(() => this.onend && this.onend(), 0); }
  }
  FakeRecognition.prototype.processLocally = false;
  window.SpeechRecognition = FakeRecognition;
})();
"""

# A microphone that grants access but delivers silence (muted, wrong device, or very quiet).
SILENT_MIC = """
(() => {
  navigator.mediaDevices.getUserMedia = async () => {
    const ctx = new AudioContext();
    return ctx.createMediaStreamDestination().stream;
  };
})();
"""

NO_ON_DEVICE = """
(() => {
  class CloudOnly {
    static async available(o) { return "unavailable"; }
    start() { window.__cloud = true; }
  }
  CloudOnly.prototype.processLocally = false;
  window.SpeechRecognition = CloudOnly;
  window.webkitSpeechRecognition = CloudOnly;
})();
"""


@pytest.fixture(scope="module")
def mic_browser(pw: Playwright) -> Iterator[Browser]:
    channel = os.environ.get("ULTRON_E2E_CHANNEL", "msedge")
    b = pw.chromium.launch(
        channel=channel,
        headless=True,
        args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    )
    yield b
    b.close()


def _ctx(browser: Browser, script: str, base_url: str) -> BrowserContext:
    c = browser.new_context(viewport={"width": 1366, "height": 860})
    c.grant_permissions(["microphone"], origin=base_url)
    c.add_init_script(script)
    return c


def _start_voice_interview(page: Page, base_url: str, mailpit: Mailpit) -> None:
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.goto(f"{base_url}/app/#/interview")
    expect(page.get_by_role("heading", name="New interview")).to_be_visible()
    page.get_by_label("Target role").select_option("__other")
    page.get_by_label("Role title").fill("Backend Developer")
    page.get_by_label("Interview type").select_option("behavioral")
    page.get_by_label("Duration").select_option("10")
    page.get_by_label("Follow-up questions").select_option("0")
    page.locator("label.chips__chip", has_text="Voice").click()
    page.get_by_role("button", name="Plan interview").click()
    page.get_by_role("button", name="Start interview").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 1 of"))).to_be_visible()


def test_voice_dictation_on_device(mic_browser: Browser, base_url: str, mailpit: Mailpit) -> None:
    c = _ctx(mic_browser, FAKE_ON_DEVICE, base_url)
    page = c.new_page()
    _start_voice_interview(page, base_url, mailpit)
    voice = page.locator(".iv-voice")
    # Consent copy before any microphone use; nothing started yet.
    expect(voice.get_by_text(re.compile("Audio is never sent or saved"))).to_be_visible()
    assert page.evaluate("window.__recStarts") == 0
    voice.get_by_role("button", name="Check microphone").click()
    expect(voice.get_by_role("button", name="Speak")).to_be_visible(timeout=15_000)
    assert "null" not in voice.inner_text()  # empty slots never render as text

    voice.get_by_role("button", name="Speak").click()
    expect(page.get_by_label("Your answer")).to_have_value(re.compile("I built the API"))
    assert page.evaluate("window.__recProcessLocally") == [True]  # on-device only
    voice.get_by_role("button", name="Stop").click()
    expect(voice.get_by_role("button", name="Speak")).to_be_visible()

    # The transcript is editable before submitting.
    page.get_by_label("Your answer").press("End")
    page.get_by_label("Your answer").type(" by about thirty percent.")
    page.get_by_role("button", name="Submit answer").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 2 of"))).to_be_visible()

    # Reload: interview pauses, microphone is NOT restarted.
    page.reload()
    expect(page.get_by_text(re.compile("paused because the page reloaded"))).to_be_visible()
    page.get_by_role("button", name="Resume").click()
    page.wait_for_timeout(800)
    assert page.evaluate("window.__recStarts") == 0
    expect(page.locator(".iv-voice").get_by_role("button", name="Check microphone")).to_be_visible()

    page.on("dialog", lambda d: d.accept())
    page.get_by_role("button", name="End").click()
    expect(page.get_by_role("heading", name="Interview report")).to_be_visible()
    sid = page.url.split("id=")[1]
    rep = page.evaluate(f"fetch('/api/v1/interviews/{sid}/report').then(r => r.json())")
    t0 = rep["report"]["turns"][0]
    assert t0["input_mode"] == "voice"
    assert t0["stt_confidence"] == 0.42
    assert "thirty percent" in t0["answer"]
    assert any("never lowers a score" in n for n in t0["notes"])
    c.close()


def test_no_on_device_recognition_falls_back_to_text(
    mic_browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    c = _ctx(mic_browser, NO_ON_DEVICE, base_url)
    page = c.new_page()
    _start_voice_interview(page, base_url, mailpit)
    expect(
        page.locator(".iv-voice").get_by_text(re.compile("Voice isn't available here"))
    ).to_be_visible()
    assert page.evaluate("window.__cloud === true") is False  # cloud recogniser never used
    page.get_by_label("Your answer").fill(
        "When I worked on a college project I built the backend API and the result was good."
    )
    page.get_by_role("button", name="Submit answer").click()
    expect(page.locator("#main").get_by_text(re.compile(r"Question 2 of"))).to_be_visible()
    c.close()


def test_silent_microphone_never_locks_out_voice(
    mic_browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    c = _ctx(mic_browser, FAKE_ON_DEVICE, base_url)
    c.add_init_script(SILENT_MIC)
    page = c.new_page()
    _start_voice_interview(page, base_url, mailpit)
    voice = page.locator(".iv-voice")
    voice.get_by_role("button", name="Check microphone").click()
    expect(page.get_by_text(re.compile("could barely hear anything"))).to_be_visible(timeout=15_000)
    # The user can retry, or continue: a quiet microphone may still work for speech.
    expect(voice.get_by_role("button", name="Check again")).to_be_visible()
    voice.get_by_role("button", name="Continue anyway").click()
    voice.get_by_role("button", name="Speak").click()
    expect(page.get_by_label("Your answer")).to_have_value(re.compile("I built the API"))
    c.close()


def test_practice_dictation_on_device(
    mic_browser: Browser, base_url: str, mailpit: Mailpit
) -> None:
    c = _ctx(mic_browser, FAKE_ON_DEVICE, base_url)
    page = c.new_page()
    email = _email()
    register(page, base_url, email)
    verify(page, mailpit, email)
    page.goto(f"{base_url}/app/#/interview/practice")
    page.get_by_label("Practice mode").select_option("hr")
    page.get_by_role("button", name="Use voice").click()
    assert page.evaluate("window.__recStarts") == 0  # nothing until Speak
    page.get_by_role("button", name="Check microphone").click()
    page.get_by_role("button", name="Speak").click(timeout=15_000)
    expect(page.get_by_label("Your answer")).to_have_value(re.compile("I built the API"))
    page.get_by_role("button", name="Stop").click()
    assert page.evaluate("window.__recProcessLocally") == [True]
    page.get_by_role("button", name="Get feedback").click()
    expect(page.get_by_role("heading", name="Feedback")).to_be_visible()
    expect(page.get_by_text(re.compile("never counts against you"))).to_be_visible()
    expect(page.locator(".iv-history__title").first).to_contain_text("Voice")
    c.close()
