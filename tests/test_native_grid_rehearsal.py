import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import song_simulator as sim
from native_grid import IMAGE_SHA256, NativeGrid


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "Install Unicorn 2 to run shipped Thumb module")
class NativeGridRehearsal(unittest.TestCase):
    def test_guest_clock_selection_and_leds(self):
        song = sim.new_backbeat()
        grid = NativeGrid(song, 7)
        self.assertEqual(grid.snapshot()["image"], IMAGE_SHA256)
        self.assertEqual(grid.rows[1][5*4+2], song["steps"][68]["velocity"])
        grid.apply({"kind": "start"})
        for pos in range(16):
            frame = grid.apply(dict(kind="step", step=pos))
            self.assertEqual(frame["pulse"], 6*pos+5)
        def button(index, value):
            return grid.apply(dict(kind="panel", group=2, index=index, value=value))
        # A page number in Note view must not select another engine.
        self.assertNotIn(0x0f77af, button(7, 1)["midi"])
        button(7, 0)
        button(8, 1)
        button(8, 0)
        self.assertIn(0x0177af, button(0, 1)["midi"])
        button(0, 0)
        selected = button(7, 1)
        self.assertIn(0x0f77af, selected["midi"])
        self.assertGreater(selected["numbers"][7], selected["numbers"][0])
        self.assertTrue(selected["running"])
        self.assertFalse(grid.apply({"kind": "stop"})["running"])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Enable Chromium panel checks")
    def test_pack_to_guest_slot_to_fm_screen_while_drums_play(self):
        from playwright.sync_api import sync_playwright, expect
        song = sim.new_backbeat()
        song["padPreset"] = "golden-reese"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(tmp, 0, native_grid=True) as server, sync_playwright() as pw:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                                 args=["--mute-audio"])
                    page = browser.new_page()
                    # Portable preset fixture. The native module, project, clock,
                    # panel, sample player and two audio output paths run normally.
                    program = dict(id="golden-reese", name="Gilt", source="Golden Reese", category="Bass",
                                   macros=["Attack","Decay","Sustain","Release","Cutoff","Resonance","LFO","Notch"],
                                   takes=[dict(zone=0, rr=0, root=60, noteStart=0, noteEnd=127, samplerate=48000,
                                               frames=288000, loop=1, loopStart=96000, loopEnd=240000,
                                               file="/buddy-pads/Pressure-Bloom-C4.wav")])
                    page.route("**/api/play/catalog", lambda route: route.fulfill(json=[program]))
                    page.add_init_script("""window.sources = []; window.drums = new Set();
                        const start = AudioBufferSourceNode.prototype.start;
                        AudioBufferSourceNode.prototype.start = function(...args) {
                          if (this.buffer) {
                            window.sources.push(this.buffer.duration);
                            if (this.buffer.duration===0.5) window.drums.add(this.buffer);
                          }
                          return start.apply(this,args);
                        };""")
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    native = page.locator("#nativeGrid")
                    expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                    native.get_by_role("button", name="Packs Projects").click(modifiers=["Shift"])
                    page.get_by_role("button", name="00_Buddy", exact=True).click()
                    page.locator("#play").click()
                    expect(native).to_be_visible()
                    expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                    native.get_by_role("button", name="Play", exact=True).click()
                    expect(native).to_have_attribute("data-running", "true")
                    native.get_by_role("button", name="Sample Sample Mode").click()
                    native.get_by_role("button", name="Number 1", exact=True).click()
                    expect(native.locator("output").last).to_contain_text("Slot 1 · Drum Kit")
                    native.get_by_role("button", name="Number 8", exact=True).click()
                    expect(native.locator("output").last).to_contain_text("Slot 8 · Gilt")
                    lcd = page.frame_locator("#fm").locator("[data-program]")
                    expect(lcd).to_have_text("Gilt")
                    page.wait_for_function("window.drums.size >= 2")  # kick and snare
                    before = page.evaluate("window.sources.length")
                    key = page.frame_locator("#fm").get_by_role("button", name="White key 5", exact=True)
                    key.focus()
                    page.keyboard.down("Space")
                    page.wait_for_function("window.sources.some(duration => duration > 5)")
                    page.keyboard.up("Space")
                    page.wait_for_function("(n) => window.sources.length >= n+4", arg=before)
                    expect(native).to_have_attribute("data-running", "true")
                    native.get_by_role("button", name="Stop", exact=True).click()
                    expect(native).to_have_attribute("data-running", "false")
                    browser.close()
                    self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0], song)
                finally:
                    server.shutdown()
                    thread.join()
