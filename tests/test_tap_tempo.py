import os
import tempfile
import unittest

from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Enable the Rhythm browser tests")
class TapTempoTest(unittest.TestCase):
    def test_shift_taps_change_the_running_tempo_and_reopen(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, backbeat())
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/?pattern=buddy-backbeat&card=sim")
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#play").click()
                button, tempo = page.locator("#tempoKey"), page.locator("#tempo")
                button.click()
                expect(tempo).to_be_focused()
                page.keyboard.down("Shift")
                for timestamp, expected in [(1000, "100"), (1500, "100"), (2000, "120")]:
                    # Use exact event times so a slow CI worker cannot change the tapped BPM.
                    button.evaluate("""(button, timestamp) => {
                        for (const type of ["keydown", "keyup"]) {
                            const event = new KeyboardEvent(type, {key:"Enter", bubbles:true});
                            Object.defineProperty(event, "timeStamp", {value:timestamp});
                            button.dispatchEvent(event);
                        }
                    }""", timestamp)
                    expect(tempo).to_have_value(expected)
                page.keyboard.up("Shift")
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                self.assertEqual(call(url)["pattern"]["bpm"], 120)
                page.reload()
                expect(tempo).to_have_value("120")
