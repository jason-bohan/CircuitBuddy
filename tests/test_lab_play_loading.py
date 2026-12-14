"""Cold-start transport checks with the actual Rings sample request held open."""
import os
import tempfile
import unittest

from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class PlayWhileLoading(unittest.TestCase):
    def test_press_once_before_ready_and_retry_on_sample_failure(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, backbeat())
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                for fail_first in (False, True):
                    with self.subTest(fail_first=fail_first), browser.new_context() as context:
                        page = context.new_page()
                        pending = []
                        project = []
                        if not fail_first:
                            page.route("**/api/simulator/buddy-backbeat", lambda route: project.append(route))
                        page.route("**/rings-audio/60.wav", lambda route: pending.append(route))
                        page.goto(url+"/?pattern=buddy-backbeat&view=rings&card=sim")
                        play = page.locator("#ringsRollPlay")
                        if fail_first:
                            expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                            with page.expect_request("**/rings-audio/60.wav"):
                                play.click()
                        else:
                            play.click(timeout=3000)
                            expect(play).to_have_text("Loading")
                            with page.expect_request("**/rings-audio/60.wav"):
                                project.pop().continue_()
                        expect(play).to_have_text("Loading")
                        expect(page.locator("#play")).to_have_accessible_name("Loading")
                        expect(play).to_have_attribute("aria-busy", "true")
                        expect(play).to_be_disabled()
                        expect(page.locator("#grid .head")).to_have_count(0)
                        if fail_first:
                            pending.pop().abort()
                            expect(play).to_have_text("Play")
                            expect(play).to_be_enabled()
                            with page.expect_request("**/rings-audio/60.wav"):
                                play.click()
                            expect(play).to_have_text("Loading")
                        pending.pop().continue_()
                        expect(play).to_have_text("Stop")
                        expect(page.locator("#grid .head").first).to_be_visible()
                        self.assertEqual(call(url)["revision"], 1)
                        play.click()
                        expect(play).to_have_text("Play")

    def test_reload_cancels_pending_start(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, backbeat())
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                pending = []
                page.route("**/rings-audio/60.wav", lambda route: pending.append(route))
                page.goto(url+"/?pattern=buddy-backbeat&view=rings&card=sim")
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                with page.expect_request("**/rings-audio/60.wav"):
                    page.locator("#ringsRollPlay").click()
                expect(page.locator("#ringsRollPlay")).to_have_text("Loading")
                with page.expect_response("**/api/simulator/buddy-backbeat"):
                    page.locator("#load").click()
                expect(page.locator("#play")).to_have_accessible_name("Play")
                with page.expect_event("requestfinished", predicate=lambda req: req.url.endswith("60.wav")):
                    pending.pop().continue_()
                page.wait_for_timeout(350)
                expect(page.locator("#play")).to_have_accessible_name("Play")
                expect(page.locator("#grid .head")).to_have_count(0)
