"""FM-1 cue band and kit Start/cutoff readout (SysEx 108, docs/SECTION_CUE_DISPLAY.md) on the native simulator.
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_chord_engine import sysex
from test_fm1_mvp import HOST
from test_visualizer import sample, values

CB_KIT, CB_FM = 11, 15
NAMES = ["Kick", "Snare", "Hat", "Clap", "Tom", "Cowbell", "Jacquard", "Ride"]
KIT = [59, 0]
for name in NAMES:
    KIT.extend([len(name), *name.encode()])
BAND = (0, 206, 240, 236)   # the key-hint row the band covers
INFO = (8, 152, 232, 201)   # the Kit page's selected-sound row the readout covers
WARN, MINT, LILAC = (240, 200, 120), (134, 227, 193), (212, 183, 250)


def band(kind, text, *data):
    return sysex(108, kind, *data, *text.encode())


def near(px, colour, tolerance=12):
    return all(abs(a - b) <= tolerance for a, b in zip(px, colour))


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class CueBand(unittest.TestCase):
    def run_shots(self, script):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.txt"
            path.write_text("\n".join(script) + "\n")
            out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertNotIn("FAIL", out.stdout)
            shots = {p.stem: Image.open(p).convert("RGB") for p in Path(tmp).glob("*.png")}
            return out.stdout, shots

    def has(self, image, box, colour):
        return any(near(image.getpixel((x, y)), colour) for x in range(box[0], box[2]) for y in range(box[1], box[3]))

    def test_cue_band_on_the_kit_page_holds_then_clears_without_a_full_clear(self):
        script = ["wait 100", sysex(*KIT), "wait 80", f"expect cb_page {CB_KIT}", "shot before.png",
                  sample("panel_full_clears"),
                  band(0, "Live: Verse / Next: Fill"), "wait 30", "expect cb_band 1", "shot pending.png",
                  "wait 2000", "expect cb_band 1",                          # a pending cue stays up
                  sysex(61, 2, 0, 0), "wait 30", "shot repaint.png",       # the page repaints its keys row; the band survives
                  band(1, "Live: Fill"), "wait 30", "expect cb_band 2", "shot landed.png",
                  "wait 1600", "expect cb_band 0", "wait 30", "shot after.png",
                  sample("panel_full_clears")]
        out, shots = self.run_shots(script)
        clears = values(out, "panel_full_clears")
        self.assertEqual(clears[0], clears[1], "the band never clears the whole screen")
        before, pending, repaint, landed, after = (shots[n] for n in ("before", "pending", "repaint", "landed", "after"))
        self.assertTrue(self.has(pending, BAND, WARN), "pending cue text in amber")
        self.assertTrue(self.has(repaint, BAND, WARN), "band repainted after the page redraws the row")
        self.assertTrue(self.has(landed, BAND, MINT), "landed cue text in mint")
        self.assertFalse(self.has(landed, BAND, WARN))
        self.assertEqual(pending.crop((0, 0, 240, 206)).tobytes(), before.crop((0, 0, 240, 206)).tobytes(),
                         "only the band row changes")
        self.assertEqual(after.crop(BAND).tobytes(), before.crop(BAND).tobytes(), "the key hints come back")

    def test_cue_band_on_an_engine_page_and_cleared_by_empty_text(self):
        script = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 6", "tap SEL", "wait 30", f"expect cb_page {CB_FM}",
                  "shot before.png", sample("panel_full_clears"),
                  band(0, "Live: Verse / Next: Fill (waiting: Engine 4)"), "wait 30", "expect cb_band 1",
                  "spin K1 1", "wait 30", "shot turned.png",               # a knob redraw keeps the band
                  band(0, ""), "wait 30", "expect cb_band 0", "wait 30", "spin K1 -1", "wait 30", "shot after.png",
                  sample("panel_full_clears")]
        out, shots = self.run_shots(script)
        clears = values(out, "panel_full_clears")
        self.assertEqual(clears[0], clears[1])
        self.assertTrue(self.has(shots["turned"], BAND, WARN))
        self.assertEqual(shots["after"].tobytes(), shots["before"].tobytes())

    def test_kit_readout_names_the_target_and_expires(self):
        script = ["wait 100", sysex(*KIT), "wait 80", f"expect cb_page {CB_KIT}", "shot before.png",
                  sample("panel_full_clears"),
                  band(2, "Kick", 0, 40), "wait 30", "expect cb_readout 40", "shot sound.png",
                  band(2, "Kick", 2, 60), "wait 30", "expect cb_readout 60",
                  band(2, "LOCK step 5", 1, 100), "wait 30", "expect cb_readout 100", "shot lock.png",
                  "wait 1600", "expect cb_readout -1", "wait 30", "shot after.png",
                  sample("panel_full_clears")]
        out, shots = self.run_shots(script)
        clears = values(out, "panel_full_clears")
        self.assertEqual(clears[0], clears[1], "the readout never clears the whole screen")
        self.assertTrue(self.has(shots["sound"], INFO, MINT), "base sound ring in mint")
        self.assertTrue(self.has(shots["lock"], INFO, LILAC), "lock ring in lilac")
        self.assertNotEqual(shots["sound"].crop(INFO).tobytes(), shots["before"].crop(INFO).tobytes())
        self.assertEqual(shots["sound"].crop((0, 0, 240, 152)).tobytes(), shots["before"].crop((0, 0, 240, 152)).tobytes(),
                         "pads and header untouched")
        self.assertEqual(shots["after"].tobytes(), shots["before"].tobytes(), "the sound row comes back")

    def test_malformed_band_messages_are_ignored(self):
        script = ["wait 100", sysex(*KIT), "wait 80",
                  sysex(108, 3, *b"x"), sysex(108, 2, 3, 5, *b"x"), sysex(108, 2), "wait 30",
                  "expect cb_band 0", "expect cb_readout -1", f"expect cb_page {CB_KIT}"]
        self.run_shots(script)


if __name__ == "__main__":
    unittest.main()
