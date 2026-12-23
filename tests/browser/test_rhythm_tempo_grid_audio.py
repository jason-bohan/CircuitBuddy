"""The stock Tempo view is a read-only 8×4 BPM grid."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST") == "1", "opt-in Chromium Rhythm")
class TempoGrid(unittest.TestCase):
    def test_bpm_digits_and_playback_are_independent_of_step_grid(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            original["pattern"]["bpm"]=120
            call(url,{"revision":original["revision"],"pattern":original["pattern"]})
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#sampleKey").click()
                expect(page.locator("#grid")).to_have_attribute("aria-label","Rhythm Sample pads")
                page.locator("#tempoKey").click()
                grid=page.locator("#grid")
                expect(grid).to_have_attribute("aria-label","Tempo 120 BPM")
                expect(grid).to_be_visible()
                cells=grid.locator("button")
                expect(cells).to_have_count(32)
                self.assertEqual(grid.locator("button:disabled").count(),32)
                self.assertEqual(grid.locator("[data-tempo-digit='white']").count(),9)
                self.assertGreater(grid.locator("[data-tempo-digit='blue']").count(),9)
                self.assertEqual(grid.locator("[data-tempo-digit='blue']").first.evaluate("(p)=>getComputedStyle(p).backgroundColor"),"rgb(119, 183, 255)")
                self.assertEqual(grid.locator("[data-tempo-digit='white']").first.evaluate("(p)=>getComputedStyle(p).backgroundColor"),"rgb(238, 238, 243)")
                tempo=page.get_by_label("Tempo",exact=True)
                tempo.fill("40")
                expect(grid).to_have_attribute("aria-label","Tempo 40 BPM")
                codes=cells.evaluate_all("(cells)=>cells.map(b=>b.dataset.tempoDigit)")
                self.assertTrue(all(codes[row*8+col]=="off" for row in range(4) for col in (0,1)))
                self.assertEqual(grid.locator("[data-tempo-digit='white']").count(),7)
                tempo.fill("240")
                expect(grid).to_have_attribute("aria-label","Tempo 240 BPM")
                self.assertTrue(any(cells.nth(row*8+col).get_attribute("data-tempo-digit")=="blue" for row in range(4) for col in (0,1)))
                page.get_by_label("Swing",exact=True).fill("65")
                expect(grid).to_have_attribute("aria-label","Tempo 240 BPM")
                # No action on a lit or unlit display pad should edit the pattern.
                for idx in (0,2,31):
                    box=cells.nth(idx).bounding_box()
                    page.mouse.click(box["x"]+box["width"]/2,box["y"]+box["height"]/2)
                self.assertEqual(call(url)["pattern"],initial)
                page.locator("#play").click()
                expect(page.locator("#play")).to_have_accessible_name("Stop")
                expect(grid).to_have_attribute("aria-label","Tempo 240 BPM")
                self.assertEqual(grid.locator(".head").count(),0)
                page.locator("#play").click()
                page.locator("#seqView").click()
                expect(grid).not_to_have_attribute("data-tempo-display","true")
                self.assertEqual(grid.locator("[data-tempo-digit]").count(),0)
                self.assertEqual(grid.locator("button:disabled").count(),0)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                result=call(url)["pattern"]
                self.assertEqual(result["steps"],initial["steps"])
                self.assertEqual(result["tracks"],initial["tracks"])
                self.assertEqual(result["bpm"],240)
                self.assertEqual(result["swing"],65)
