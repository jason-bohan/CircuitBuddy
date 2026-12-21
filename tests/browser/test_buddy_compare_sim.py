# SPDX-License-Identifier: MPL-2.0
"""The simulator half of tools/buddy_compare.py (#640): the real Buddy Play voice
(web/pressure-bloom.js, web/buddy-play-voice.js) renders a held chord offline in Chromium.
A synthetic take stands in for Play's renders, which never leave the owner's computer."""
import array
import math
import os
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
