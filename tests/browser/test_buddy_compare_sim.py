# SPDX-License-Identifier: MPL-2.0
"""The simulator half of tools/buddy_compare.py (#640): the real Buddy Play voice
(web/pressure-bloom.js, web/buddy-play-voice.js) renders a held chord offline in Chromium.
A synthetic take stands in for Play's renders, which never leave the owner's computer."""
import array
import functools
import http.server
import math
import os
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import buddy_compare as bc  # noqa: E402

RATE = 48000


def take(path, phase):
    """Three seconds of a middle C, its right side shifted by `phase` radians."""
    pcm = array.array("h")
    for i in range(3 * RATE):
        t = 2 * math.pi * 261.6 * i / RATE
        pcm.extend((round(6000 * math.sin(t)), round(6000 * math.sin(t + phase))))
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm.tobytes())
    return dict(zone=0, rr=0, root=60, noteStart=0, noteEnd=127, velocity=127, file="/takes/0.wav",
                samplerate=RATE, frames=3 * RATE, loop=1, loopStart=RATE, loopEnd=round(2.5 * RATE))


@unittest.skipUnless(os.getenv("CB_BROWSER_BUDDY_COMPARE_TEST"), "Set CB_BROWSER_BUDDY_COMPARE_TEST for Playwright")
class SimulatorRender(unittest.TestCase):
    def render(self, phase, name):
        folder = Path(self.temp.name)
        entry = take(folder / f"{name}-take.wav", phase)
        out = folder / f"{name}.wav"
        bc.render_sim([entry], out, lambda path: folder / f"{name}-take.wav" if path == "/takes/0.wav" else None,
                      hold=3.0, tail=1.5, executable=os.getenv("CB_BROWSER_EXECUTABLE") or None)
        return out

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_chord_holds_loops_and_releases_with_the_takes_width(self):
        wide = bc.analyse(self.render(1.2, "wide"), hold=3.0)
        with wave.open(wide["file"]) as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (2, RATE, round(4.5 * RATE)))
        self.assertLess(wide["onset"], 0.01)
        # The take loops past its 3 s length, then the default Release fades it soon after.
        self.assertGreater(wide["length"], 3.0)
        self.assertLess(wide["length"], 4.0)
        # C-E-G-B from one C: the voice keeps the take's own width (cos 1.2) at the default controls.
        self.assertAlmostEqual(wide["correlation"], math.cos(1.2), delta=0.1)
        self.assertGreater(wide["bands"][250], -6)
        self.assertGreater(wide["bands"][500], -6)
        narrow = bc.analyse(self.render(0.0, "narrow"), hold=3.0)
        self.assertGreater(narrow["correlation"], 0.99)
        rows = {what: ok for what, _, _, _, ok in bc.compare(wide, narrow)}
        self.assertFalse(rows["L/R correlation"])
        self.assertTrue(rows["Level (RMS dB)"])


    def test_extended_display_replays_all_buddy_play_controls_in_chromium(self):
        from playwright.sync_api import sync_playwright

        def frame(command, *payload):
            return bytes([240, 125, 70, 83, command, *payload, 247])

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT / "web")
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None)
                    page = browser.new_page(viewport={"width": 844, "height": 440})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script("""
                        window.labels = [];
                        const original = CanvasRenderingContext2D.prototype.fillText;
                        CanvasRenderingContext2D.prototype.fillText = function(text, ...args) {
                            window.labels.push(text);
                            return original.call(this, text, ...args);
                        };
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/second-screen.html")
                    hello = frame(16, 1, 0)
                    buddy_page = frame(17, 18, 0, 9, 1, 0)
                    title = frame(18, 0, *b"Blunt")
                    knobs = [81, 12, 1, 4, 0, 38, 127, 38, 15, 20, 1, 100, 95, 89, 127, 0, 127, 0, 127, 63]
                    payload = [1, 0, 27, 3, 12, 3, 4, 12, 61, 5, 56, 0, *knobs,
                               0, 0, 0, 2, 3, 1, 0, 0, 0, 0, 0, 60, 64, 0, 0, 0]

                    def replay(data, marker):
                        page.evaluate("window.labels = []")
                        page.locator("#file").set_input_files({
                            "name": "buddy.syx", "mimeType": "application/octet-stream", "buffer": data
                        })
                        page.wait_for_function("marker => window.labels.includes(marker)", arg=marker)
                        return page.evaluate("window.labels")

                    labels = replay(hello + buddy_page + title + frame(0x35, *payload), "Stereo Pairs")
                    for name in ("Cutoff", "Resonance", "Filter Env", "Bloom", "Attack", "Decay", "Sustain",
                                 "Release", "Reverb", "Delay", "Compressor", "Output", "Pitch", "Mod",
                                 "Stereo Pairs", "Voices", "Chorus", "Cassette", "Spinner", "Freeze", "C4"):
                        self.assertTrue(any(name in label for label in labels), name)
                    labels = replay(hello + buddy_page, "Waiting for Buddy Play state")
                    self.assertNotIn("Stereo Pairs", labels)
                    self.assertEqual(errors, [])
                    browser.close()
            finally:
                server.shutdown()
                worker.join(timeout=5)


    def test_live_read_timing_status_is_visible_in_chromium(self):
        from playwright.sync_api import sync_playwright

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT / "web")
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None)
                    page = browser.new_page(viewport={"width": 844, "height": 440})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script("""
                        const input={name:"FM-1",state:"connected"},output={name:"FM-1",state:"connected",send(){}};
                        Object.defineProperty(navigator,"requestMIDIAccess",{value:async()=>({inputs:new Map([[1,input]]),outputs:new Map([[1,output]])})});
                        window.feed = payload => input.onmidimessage({data:Uint8Array.of(240,125,70,83,...payload,247)});
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/second-screen.html")
                    page.locator("#connect").click()
                    page.wait_for_function("document.getElementById('loadStats').textContent.includes('Waiting')")
                    page.evaluate("window.feed([16,1,0]);window.feed([17,8,1,1,1,0]);")
                    for phase, tail, expected in ((1, [0]*6, "Rhythm WAV read in progress"),
                                                  (2, [39,7,0,0,3,0], "Rhythm WAV 935 ms · FM-1 render misses +3"),
                                                  (3, [0]*6, "Rhythm WAV read incomplete")):
                        page.evaluate("p=>window.feed(p)", [21,46,5,0,0,0,phase,*tail])
                        stats = page.locator("#loadStats")
                        self.assertTrue(stats.is_visible())
                        self.assertIn(expected, stats.inner_text())
                    page.evaluate("window.feed([21,46,5,0,0,0])")
                    self.assertNotIn("Rhythm WAV", page.locator("#loadStats").inner_text())
                    self.assertEqual(errors, [])
                    browser.close()
            finally:
                server.shutdown()
                worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
