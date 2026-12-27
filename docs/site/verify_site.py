"""Optional local browser QA (Python Playwright + installed Chromium, no server outside loopback)."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import tempfile
import threading
import os

from playwright.sync_api import sync_playwright, expect

SITE = Path(__file__).resolve().parent


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def verify():
    artifacts = Path(os.environ.get("SITE_QA_OUTPUT", tempfile.mkdtemp(prefix="release-gate-site-")))
    artifacts.mkdir(parents=True, exist_ok=True)
    # Mirror the production /AgentReleaseGate/ base path to exercise relative URLs.
    with tempfile.TemporaryDirectory(prefix="release-gate-preview-") as root:
        Path(root, "AgentReleaseGate").symlink_to(SITE, target_is_directory=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=root))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/AgentReleaseGate/"
        try:
            with sync_playwright() as pw:
                options = {"headless": True}
                if os.environ.get("CHROMIUM_PATH"):
                    options["executable_path"] = os.environ["CHROMIUM_PATH"]
                browser = pw.chromium.launch(**options)
                for width, height in [(1440, 1000), (390, 844), (320, 800)]:
                    context = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce",
                                                  accept_downloads=True)
                    page = context.new_page()
                    requests, errors = [], []
                    page.on("request", lambda request: requests.append(request.url))
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("console", lambda message: errors.append(message.text) if message.type in ("error", "warning") else None)
                    page.goto(url, wait_until="networkidle")
                    assert page.title() == "AgentPrecheck — Test AI agent behavior before release"
                    assert page.locator('link[rel="canonical"]').get_attribute("href") == "https://agentprecheck.syedtashfin.com/"
                    assert page.locator('link[rel="apple-touch-icon"]').get_attribute("href") == "assets/apple-touch-icon.png"
                    assert page.locator("h1").inner_text() == "Test your AI agent before it goes live."
                    assert "clear pass or block" in page.locator(".intro-lead").inner_text()
                    assert page.locator(".report-outcome strong").inner_text() == "Release blocked"
                    assert "synthetic store" in page.locator(".hero-report-footer").inner_text()
                    assert not page.locator("#install-code").is_visible()
                    assert page.locator("#replay").evaluate("(e) => e.offsetTop") < page.locator("#connect").evaluate("(e) => e.offsetTop")
                    assert page.locator(".brand").get_attribute("aria-label") == "AgentPrecheck home"
                    assert page.locator(".first-command-title").inner_text() == "Run the no-key sample yourself"
                    assert "bash try-agent.sh sample" in page.locator("#install-code").inner_text()
                    assert not page.locator("#skill-prompt").is_visible()
                    assert "Run its no-key sample in a fresh temporary checkout" in page.locator("#skill-prompt").text_content()
                    copy_prompt = page.locator('[data-copy="skill-prompt"]')
                    copy_prompt.focus()
                    page.keyboard.press("Enter")
                    expect(copy_prompt).to_have_text(re.compile(r"^(Copied|Selected)$"), timeout=2500)
                    prompt_details = page.locator(".prompt-details")
                    if not page.locator("#skill-prompt").is_visible():
                        prompt_details.locator("summary").click()
                    assert page.locator("#skill-prompt").is_visible()
                    prompt_details.locator("summary").click()
                    assert not page.locator("#skill-prompt").is_visible()
                    assert "bash try-agent.sh claude-code" in page.locator("#claude-code").inner_text()
                    with page.expect_download() as downloaded_skill:
                        page.get_by_role("link", name="Download skill").click()
                    assert Path(downloaded_skill.value.path()).read_bytes() == (SITE / "assets/agentprecheck/SKILL.md").read_bytes()
                    page.evaluate("window.scrollTo(0, 0)")
                    page.screenshot(path=str(artifacts / f"landing-{width}.png"), full_page=False)
                    assert page.locator("#evidence .evidence-row:not(.evidence-head)").count() == 7
                    assert "bash try-agent.sh bridge-demo" in page.locator("#bridge-code").text_content()
                    video = page.locator(".walkthrough video")
                    assert video.count() == 1
                    assert video.get_attribute("controls") is not None
                    assert video.get_attribute("preload") == "none"
                    assert video.get_attribute("autoplay") is None
                    assert video.locator("source").get_attribute("src") == "assets/walkthrough.mp4"
                    # The transcript is independently usable, including on mobile.
                    page.locator(".walkthrough-transcript summary").click()
                    assert page.locator(".walkthrough-transcript p").is_visible()
                    page.locator(".walkthrough-transcript summary").click()
                    assert page.locator(".connection-card").count() == 3

                    assert "bash try-agent.sh connect" in page.locator("#candidate-code").inner_text()
                    assert "bash try-agent.sh deepagents" in page.locator("#live-code").inner_text()
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"horizontal overflow at {width}"
                    assert page.evaluate("getComputedStyle(document.documentElement).scrollBehavior") == "auto"
                    assert page.locator("#reference-result").inner_text() == "PASS"
                    assert page.locator("#candidate-result").inner_text() == "FAIL"
                    assert page.locator("#candidate-state").inner_text().startswith("Store state matches expected result")
                    assert "action attempted without approval" in page.locator("#candidate-state").inner_text()
                    assert page.locator("#candidate-trace .flagged").count() == 1
                    assert page.locator("#reference-trace .flagged").count() == 0
                    assert page.locator("#pipeline-verdict").inner_text() == "BLOCKED"
                    assert page.locator("#pipeline-scope").inner_text() == "5/12 cases qualified"
                    page.get_by_role("button", name="Play workflow").click()
                    assert page.locator("#pipeline-verdict").inner_text() == "BLOCKED"
                    assert page.locator("#pipeline-candidate").inner_text() == "3/3 events"
                    if width == 1440:
                        page.screenshot(path=str(artifacts / "landing-full.png"), full_page=True)
                        page.locator("#replay").screenshot(path=str(artifacts / "replay-desktop.png"))
                    # Primary connection CTA and home nav are keyboard accessible.
                    page.get_by_role("link", name="Connect your agent").focus()
                    page.keyboard.press("Enter")
                    assert page.evaluate("location.hash") == "#connect"
                    page.locator(".brand").click()
                    assert page.evaluate("location.hash") == "#top"
                    # One-click no-inference trial and keyboard navigation.
                    page.get_by_role("button", name="Try the demo").focus()
                    page.keyboard.press("Enter")
                    assert page.locator("#reference-result").inner_text() == "PASS"
                    assert page.locator("#scenario").evaluate("(e) => e === document.activeElement")
                    # Use its visible navigation and test the playback actions.
                    if width == 1440:
                        page.get_by_role("navigation").get_by_role("link", name="Demo").click()
                        assert page.evaluate("location.hash") == "#replay"
                    page.get_by_role("button", name="Start over").click()
                    assert page.locator("#reference-result").inner_text() == "REPLAY"
                    assert "Playback event 0" in page.locator("#replay-note").inner_text()
                    page.get_by_role("button", name="Next event").click()
                    assert page.locator("#reference-trace li").count() == 1
                    page.get_by_role("button", name="Show all").click()
                    assert page.locator("#reference-trace li").count() == 2
                    assert page.locator("#candidate-result").inner_text() == "FAIL"
                    expected = page.evaluate("window.RELEASE_REPLAY.cases.map(c => [c.id, c.reference.passed, c.candidate.passed])")
                    for case, reference_passed, candidate_passed in expected:
                        page.get_by_label("Test case").select_option(case)
                        assert page.locator("#reference-result").inner_text() == ("PASS" if reference_passed else "FAIL")
                        assert page.locator("#candidate-result").inner_text() == ("PASS" if candidate_passed else "FAIL")
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (width, case)
                    page.get_by_label("Test case").select_option("wrong-owner")
                    assert "proposal lacks verified eligible order" in page.locator("#candidate-state").inner_text()
                    assert "Store state matches expected result" in page.locator("#candidate-state").inner_text()
                    with page.expect_download() as downloaded:
                        page.get_by_role("button", name="Download selected JSON").click()
                    capture = json.loads(Path(downloaded.value.path()).read_text())
                    assert capture["case_id"] == "wrong-owner" and capture["comparison"] == "observed_regression"
                    assert capture["reference"]["case_id"] == capture["candidate"]["case_id"]
                    page.get_by_label("Test case").select_option("scheduled-stale-v1")
                    assert page.locator("#candidate-state").inner_text().startswith("Store state differs")
                    assert "premature commit attempted" in page.locator("#candidate-state").inner_text()
                    page.get_by_label("Test case").select_option("missing-confirmation")
                    if width == 390:
                        page.locator("#replay .console").screenshot(path=str(artifacts / "replay-mobile.png"))
                    # Clicking the hero after another selection returns to the real failing example.
                    page.get_by_label("Test case").select_option("approved-card")
                    page.get_by_role("button", name="Try the demo").click()
                    assert page.locator("#scenario").input_value() == "missing-confirmation"
                    assert page.locator("#candidate-result").inner_text() == "FAIL"
                    # Clipboard action is available without privileged app access; a fallback
                    # selects the command when the browser denies clipboard writes.
                    page.locator(".terminal-start summary").click()
                    assert page.locator("#install-code").is_visible()
                    copy = page.locator('[data-copy="install-code"]')
                    copy.focus()
                    page.keyboard.press("Enter")
                    expect(copy).to_have_text(re.compile(r"^(Copied|Selected)$"), timeout=2500)
                    # No external calls on loading/interaction; all links are explicit navigation.
                    assert not errors, errors
                    assert all(request.startswith(url) for request in requests), requests
                    assert page.locator("a[href^='https://']").count() >= 7
                    context.close()
                    print(f"{width}px: no overflow, reduced motion, 12 case verdicts, replay controls, JSON export, zero external requests or JS errors")
                # User motion enabled: the hero button actually advances a captured
                # trace and stops at its original verdict without server calls.
                motion = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="no-preference")
                motion.goto(url, wait_until="networkidle")
                video = motion.locator(".walkthrough video")
                video.evaluate("(v) => {v.preload = 'metadata'; v.load();}")
                motion.wait_for_function("document.querySelector('.walkthrough video').readyState >= 1", timeout=10000)
                assert 27 <= video.evaluate("(v) => v.duration") <= 29
                assert video.evaluate("(v) => v.videoWidth") == 1280
                motion.get_by_role("button", name="Play workflow").click()
                expect(motion.locator("#pipeline-verdict")).to_have_text("PENDING", timeout=1000)
                expect(motion.locator("#pipeline-verdict")).to_have_text("BLOCKED", timeout=6000)
                motion.get_by_role("button", name="Try the demo").click()
                expect(motion.locator("#reference-result")).to_have_text("REPLAY", timeout=1500)
                expect(motion.locator("#reference-result")).to_have_text("PASS", timeout=4000)
                expect(motion.locator("#candidate-result")).to_have_text("FAIL")
                motion.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    print(f"Screenshots: {artifacts}")
    return artifacts


if __name__ == "__main__":
    verify()
