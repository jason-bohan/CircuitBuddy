"""FM-1 and Rhythm agree on the selected simulator instrument and its effects."""
import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import song_simulator as sim


@unittest.skipUnless(importlib.util.find_spec("unicorn") and os.getenv("CB_BROWSER_WTS_FOCUS_TEST"),
                     "Install Unicorn and set CB_BROWSER_WTS_FOCUS_TEST")
class SharedWtsFocus(unittest.TestCase):
    def test_fm1_selection_updates_guest_and_effects_follow_kick_or_wts(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            original = sim.new_backbeat()
            sim.project_store.save(folder, original, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    args = dict(args=["--mute-audio"])
                    if os.getenv("CB_BROWSER_EXECUTABLE"):
                        args["executable_path"] = os.environ["CB_BROWSER_EXECUTABLE"]
                    with pw.chromium.launch(**args) as browser:
                        page = browser.new_page()
                        def track_drum_audio(route):
                            response = route.fetch()
                            route.fulfill(response=response, body=response.text() + """
const originalDrum=AudioRig.prototype.drum;
window.observedDrums=[];
AudioRig.prototype.drum=function(sound,v,t,m,lane){
  window.observedDrums.push([sound,lane]);
  return originalDrum.call(this,sound,v,t,m,lane);
};
""")
                        page.route("**/audio.js", track_drum_audio)
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        rhythm = page.locator("#nativeGrid")
                        fm = page.frame_locator("#fm")
                        guest_status = rhythm.locator("output").last
                        expect(guest_status).to_contain_text("Drum Kit")
                        rhythm.get_by_role("button", name="Play", exact=True).click()
                        expect(rhythm).to_have_attribute("data-running", "true")
                        page.wait_for_function("observedDrums.some(([s,l])=>s===0&&l===0)")
                        fx = rhythm.get_by_role("button", name="FX Side Chain")
                        fm_fx = fm.get_by_role("button", name="FX", exact=True)
                        menu = page.locator("#menuTitle")
                        fm.get_by_role("button", name="SEL", exact=True).click()
                        page.locator("#menuRows").get_by_role("button", name="WTS", exact=True).click()
                        expect(guest_status).to_contain_text("Slot 2 · WTS")
                        expect(page.locator("#keySound")).to_have_value("project")
                        fm_fx.click()
                        expect(menu).to_contain_text("FM-1 inserts")
                        page.locator("#engines").click()
                        fx.click()
                        expect(menu).to_contain_text("FM-1 inserts")
                        rhythm.get_by_role("button", name="Number 1", exact=True).click()
                        expect(guest_status).to_contain_text("Slot 1 · Drum Kit")
                        fx.click()
                        expect(menu).to_have_text("Track FX · Kick")
                        expect(page.locator("#keySound")).to_have_value("drums")
                        fm_fx.click()
                        expect(menu).to_have_text("Track FX · Kick")
                        algo = fm.get_by_label("ALGO · Engine", exact=True)
                        algo.press("ArrowUp")
                        expect(guest_status).to_contain_text("Slot 8 ·")
                        algo.press("ArrowUp")
                        expect(guest_status).to_contain_text("Slot 2 · WTS")
                        note = rhythm.get_by_role("button", name="Note Expand")
                        note.click()
                        rhythm.get_by_role("button", name="Number 1", exact=True).click()
                        expect(guest_status).to_contain_text("Slot 2 · WTS")
                        # The FM-1 can deliberately return from Note mode to Slot 8.
                        algo.press("ArrowDown")
                        expect(guest_status).to_contain_text("Slot 8 ·")
                        rec = rhythm.get_by_role("button", name="Record", exact=True)
                        rec.click()
                        expect(rec).to_have_attribute("aria-pressed", "true")
                        page.locator("#engines").click()
                        page.locator("#menuRows").get_by_role("button", name="WTS", exact=True).click()
                        expect(page.locator("#status")).to_have_text("Finish recording before changing Buddy slots.")
                        expect(guest_status).to_contain_text("Slot 8 ·")
                        rec.click()
                        expect(rec).to_have_attribute("aria-pressed", "false")
                        expect(rhythm).to_have_attribute("data-running", "true")
                        before = page.evaluate("observedDrums.length")
                        page.wait_for_function("n=>observedDrums.slice(n).some(([s,l])=>s===0&&l===0)", arg=before)
                        saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                        self.assertEqual((saved, revision), (original, 1))
                finally:
                    server.shutdown()
                    thread.join()
