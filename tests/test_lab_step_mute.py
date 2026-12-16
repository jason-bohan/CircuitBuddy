"""Mute a single Fill hit, hear both neighboring hits, and restore its ratchets."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_lab_fill_cue import observe_drums
from test_song_simulator import backbeat, call, running


class StepMuteTest(unittest.TestCase):
    def test_invalid_mute_is_rejected_before_publication(self):
        song = backbeat()
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, song)
            song["steps"][0]["muted"] = 1
            with self.assertRaises(HTTPError) as error:
                call(url, song)
            self.assertEqual(error.exception.code, 400)
            self.assertEqual(call(url)["revision"], 1)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Enable the browser gesture suite")
    def test_fill_mute_survives_reopen_and_unmutes_with_its_original_repeats(self):
        from playwright.sync_api import expect, sync_playwright

        song = backbeat()
        for col, velocity, repeats in [(3, 76, 1), (4, 91, 2), (5, 82, 1)]:
            song["steps"][64 + col] = dict(on=True, velocity=velocity, repeats=repeats)

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, song)
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.route("**/audio.js", observe_drums)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                editor, pads = page.locator("#editSection"), page.locator("#grid .pad")
                hit = pads.nth(8 + 4)
                status = page.locator("#status")
                expect(status).to_contain_text("revision 1")
                editor.select_option("Fill")
                hit.click(delay=450)
                page.get_by_role("button", name="Mute hit", exact=True).click()
                expect(hit).to_have_attribute("aria-pressed", "true")
                expect(hit).to_have_accessible_name("Fill · Snare step 5 · Muted", ignore_case=True)
                expect(hit).to_have_css("background-color", "rgb(80, 57, 96)")
                page.locator("#panelSave").click()
                expect(status).to_contain_text("revision 2")
                project = call(url)["pattern"]
                self.assertEqual(project["steps"], song["steps"])
                self.assertEqual(project["fillEdits"][20], dict(song["steps"][68], muted=True))

                page.reload()
                expect(status).to_contain_text("revision 2")
                editor.select_option("Fill")
                expect(hit).to_have_css("background-color", "rgb(80, 57, 96)")
                self.assertIn("−", hit.evaluate("p=>getComputedStyle(p,'::after').content"))

                def play_fill(expect_muted):
                    page.locator("#play").click()
                    page.wait_for_function("hits.length && audioTime() > hits[0].at")
                    page.locator("#cuePadsShortcut").click()
                    pads.nth(1).click()
                    page.wait_for_function("audioTime() > hits[0].at + 39 * .15", timeout=10000)
                    page.locator("#play").click()
                    notes = page.evaluate("""hits.filter(h=>h.lane===1&&[76,91,82].includes(h.velocity))
                        .map(h=>[Math.round((h.at-hits[0].at)/.075),h.velocity])""")
                    expected = []
                    for bar in range(3):
                        expected.append([bar*32 + 6, 76])
                        if bar != 1 or not expect_muted:
                            expected.extend([[bar*32 + 8, 91], [bar*32 + 9, 91]])
                        expected.append([bar*32 + 10, 82])
                    self.assertEqual(notes, expected)
                    self.assertGreater(page.evaluate("snarePeak"), 0)

                play_fill(True)
                hit.click(delay=450)
                page.get_by_role("button", name="Unmute hit").click()
                expect(page.locator("#velocity")).to_have_value("91")
                expect(page.locator("#repeats")).to_have_value("2")
                page.evaluate("hits.length = 0")
                play_fill(False)
