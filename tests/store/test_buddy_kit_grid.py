import os
import tempfile
import unittest

from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable the browser rehearsal checks")
class BuddyKitGrid(unittest.TestCase):
    def test_engine_buttons_and_playback_pages_are_separate(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                   executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            call(url, dict(revision=0, pattern=backbeat()))
            page = browser.new_page()
            page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=drums")
            expect(page.locator("#status")).to_contain_text("revision 1")
            screen = page.frame_locator("#fm").get_by_role("img", name="FM-1 instrument display")
            track1 = page.get_by_role("button", name="Track 1", exact=True)
            info = page.locator("#viewInfo")
            grid = page.locator("#grid")
            def wait_head(step):
                page.wait_for_function(
                    "step=>[...document.querySelectorAll('#grid .head')].some(p=>p.title==='Kick step '+step)",
                    arg=step, polling="raf", timeout=10000)

            snare = grid.get_by_role("button", name="Snare step 5", exact=True)
            snare.click()
            expect(snare).to_have_attribute("aria-pressed", "true")
            expect(track1).to_have_attribute("aria-pressed", "true")
            expect(screen).to_contain_text("Snare")
            expect(screen).to_contain_text("TRACK 1")
            page.locator("#seqView").click()
            page.get_by_role("button", name="Page 2", exact=True).click()
            expect(info).to_contain_text("Steps 9")
            expect(page.locator("#track")).to_contain_text("TRACK 1 / SNARE")
            extra = grid.get_by_role("button", name="Kick step 15", exact=True)
            extra.click()
            expect(extra).to_have_attribute("aria-pressed", "true")
            page.locator("#play").click()
            wait_head(1)
            wait_head(9)
            page.get_by_role("button", name="Page 2", exact=True).click()
            expect(info).to_contain_text("Pinned")
            wait_head(9)
            expect(info).to_contain_text("Steps 9")
            page.locator("#patternsKey").click()
            expect(info).to_contain_text("Follow")
            page.locator("#sampleKey").click()
            page.get_by_role("button", name="Track 8", exact=True).click()
            expect(screen.locator("[data-program]")).to_have_text("Pressure Bloom")
            expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
            expect(info).to_contain_text("Track 1 Drum Kit")
            page.locator("#play").click()
            page.locator("#save").click()
            expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
            self.assertTrue(call(url)["pattern"]["steps"][14]["on"])
