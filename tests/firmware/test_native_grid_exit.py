import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import song_simulator as sim
from native_grid import IMAGE_SHA256, NativeGrid


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "Install Unicorn 2")
class NativeGridExitTests(unittest.TestCase):
    def test_guest_projects_edge_exits_without_save(self):
        grid = NativeGrid(sim.new_backbeat(), 1)
        grid.apply(dict(kind="start"))
        state = grid.apply(dict(kind="panel", group=2, index=26, value=1))
        self.assertTrue(state["exited"])
        self.assertNotIn(0x014baf, state["midi"])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Enable Chromium panel checks")
    def test_sample_rec_edits_but_shift_leaves_while_playing(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            song = sim.new_backbeat()
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                                 args=["--mute-audio"])
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    native = page.locator("#nativeGrid")
                    expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                    sample_rec = native.get_by_role("button", name="Drum Pads Sample Rec")
                    expect(sample_rec).to_be_enabled()
                    play = native.get_by_role("button", name="Play", exact=True)
                    play.click()
                    expect(native).to_have_attribute("data-running", "true")
                    native.get_by_role("button", name="Sample Sample Mode").click()
                    native.get_by_role("button", name="Number 8", exact=True).click()
                    expect(native.locator("output").last).to_contain_text("Slot 8")
                    sample_rec.click()
                    expect(page.locator("#padEditControls")).to_be_visible()
                    expect(native).to_be_visible()
                    sample_rec.click(modifiers=["Shift"])
                    expect(native).to_be_hidden()
                    expect(page.locator("#sampleKey")).to_be_focused()
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                    page.locator("#play").click()
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Play")
                    saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    self.assertEqual(revision, 1)
                    self.assertEqual(saved, song)
                    browser.close()
                finally:
                    server.shutdown()
                    thread.join()
