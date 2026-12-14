"""Cold-start transport checks with the actual Rings sample request held open."""
import os
import tempfile
import unittest
from collections import Counter

from test_rings_edit_ui import OBSERVE_ATTACKS
from test_rings_project import rings
from test_song_simulator import backbeat, call, running

URL = "/?pattern=buddy-backbeat&view=rings&card=sim"


@unittest.skipUnless(os.getenv("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class PlayWhileLoading(unittest.TestCase):
    def test_open_prepares_seven_samples_without_starting_playback(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            revision = call(url, backbeat())["revision"]
            lane = dict(length=16, level=75, base=60, notes=[dict(step=0, pitch=67, gate=3, velocity=94)])
            rings(url, dict(revision=revision, rings=lane, hits=[]))
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.add_init_script(OBSERVE_ATTACKS + """;(() => {
                    window.prepared = window.liveContexts = 0;
                    window.AudioContext = class extends AudioContext {
                        constructor(...args){super(...args);liveContexts++;}
                    };
                    const decode = OfflineAudioContext.prototype.decodeAudioData;
                    OfflineAudioContext.prototype.decodeAudioData = async function(...args){
                        const buffer = await decode.apply(this,args); prepared++; return buffer;
                    };
                })()""")
                requests = Counter()
                def count_sample(req):
                    if "/rings-audio/" in req.url:
                        requests[req.url.split("/")[-1]] += 1
                page.on("request", count_sample)
                page.goto(url + URL)
                page.wait_for_function("prepared === 7")
                expect(page.locator("#ringsRollPlay")).to_have_text("Play")
                self.assertEqual(page.evaluate("[liveContexts, attacks.length]"), [0, 0])
                # If Play tries to fetch another WAV this pass cannot sound.
                page.route("**/rings-audio/*.wav", lambda route: route.abort())
                page.locator("#ringsRollPlay").click()
                expect(page.locator("#ringsRollPlay")).to_have_text("Stop")
                page.wait_for_function("attacks.some(([pitch]) => pitch === 67)")
                self.assertEqual(requests, {f"{root}.wav": 1 for root in range(48, 85, 6)})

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
                        with page.expect_request("**/rings-audio/60.wav"):
                            page.goto(url + URL)
                        play = page.locator("#ringsRollPlay")
                        if fail_first:
                            expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                            play.click()
                        else:
                            play.click(timeout=3000)
                            expect(play).to_have_text("Loading")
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
                with page.expect_request("**/rings-audio/60.wav"):
                    page.goto(url + URL)
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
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
