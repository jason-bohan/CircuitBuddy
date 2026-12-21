# SPDX-License-Identifier: MPL-2.0
"""The hardware-versus-simulator report (tools/buddy_compare.py, #640): analysis only, no browser."""
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import buddy_compare as bc  # noqa: E402

RATE = 48000


def chord(seconds=2.0, tail=0.5, level=0.25, phase=0.0, hz=(261.6, 329.6, 392.0), lead=0.1, release=0.0):
    """A held chord after `lead` s of silence, then silence; the right side shifted by `phase` radians.
    `release` fades it out over that many seconds after the hold instead of stopping dead."""
    left, right = [], []
    for i in range(round((lead + seconds + tail) * RATE)):
        t = i / RATE - lead
        if t < 0:
            gain = 0.0
        elif t < seconds:
            gain = level
        elif release and t < seconds + release:
            gain = level * (1 - (t - seconds) / release)
        else:
            gain = 0.0
        left.append(gain * sum(math.sin(2 * math.pi * f * t) for f in hz) / len(hz))
        right.append(gain * sum(math.sin(2 * math.pi * f * t + phase) for f in hz) / len(hz))
    return left, right


class Analysis(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def wav(self, name, sides):
        path = self.dir / name
        bc.write_wav(path, *sides)
        return path

    def test_level_width_length_and_spectrum_of_a_held_chord(self):
        result = bc.analyse(self.wav("a.wav", chord()), hold=2.0)
        self.assertAlmostEqual(result["onset"], 0.1, delta=0.002)
        # Three equal sines of amplitude 0.25/3 each: RMS 0.25/3 * sqrt(3/2).
        self.assertAlmostEqual(result["rms_db"], bc.db(0.25 / 3 * math.sqrt(1.5)), delta=0.2)
        self.assertAlmostEqual(result["correlation"], 1.0, places=4)
        self.assertLess(result["side_db"], -60)
        self.assertAlmostEqual(result["length"], 2.0, delta=0.06)
        self.assertAlmostEqual(result["centroid"], (261.6 + 329.6 + 392.0) / 3, delta=25)
        self.assertEqual(max(result["bands"], key=result["bands"].get), 250)

    def test_a_wide_take_shows_low_correlation_and_side(self):
        result = bc.analyse(self.wav("w.wav", chord(phase=math.pi / 2)), hold=2.0)
        self.assertAlmostEqual(result["correlation"], 0.0, delta=0.02)
        self.assertAlmostEqual(result["side_db"], 0.0, delta=0.3)

    def test_24_bit_round_trip_and_mono_files(self):
        left, right = chord(seconds=0.3, tail=0.0, lead=0.0)
        path = self.wav("r.wav", (left, right))
        rate, l2, r2 = bc.read_wav(path)
        self.assertEqual(rate, RATE)
        self.assertLess(max(abs(a - b) for a, b in zip(left, l2)), 2 / 8388607)
        import wave
        import array
        with wave.open(str(self.dir / "m.wav"), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes(array.array("h", [1000, -1000]).tobytes())
        _, ml, mr = bc.read_wav(self.dir / "m.wav")
        self.assertEqual(ml, mr)

    def test_silence_and_a_too_short_hold_are_refused(self):
        with self.assertRaisesRegex(ValueError, "silent"):
            bc.analyse(self.wav("s.wav", ([0.0] * RATE, [0.0] * RATE)))
        with self.assertRaisesRegex(ValueError, "held for less"):
            bc.analyse(self.wav("t.wav", chord(seconds=0.3)), hold=0.3)


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)

        def analysed(name, **shape):
            bc.write_wav(folder / name, *chord(**shape))
            return bc.analyse(folder / name, hold=2.0)

        cls.sim = analysed("sim.wav", phase=math.pi / 2, release=1.5, tail=2.0)
        cls.same = analysed("same.wav", phase=math.pi / 2, release=1.5, tail=2.0)
        cls.quiet_mono_short = analysed("hw.wav", level=0.125, release=0.0)
        cls.dull = analysed("dull.wav", phase=math.pi / 2, release=1.5, tail=2.0, hz=(65.4, 82.4, 98.0))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def verdicts(self, hw, offset=0.0):
        return {what: ok for what, _, _, _, ok in bc.compare(self.sim, hw, offset)}

    def test_the_same_sound_matches(self):
        text, ok = bc.report(self.sim, self.same)
        self.assertTrue(ok, text)
        self.assertIn("Matches the simulator", text)

    def test_quiet_narrow_and_short_hardware_differs_on_each(self):
        verdicts = self.verdicts(self.quiet_mono_short)
        self.assertFalse(verdicts["Level (RMS dB)"])          # 6 dB down
        self.assertFalse(verdicts["L/R correlation"])         # 1.0 against 0.0
        self.assertFalse(verdicts["Sounds for (s)"])          # no 1.5 s release
        self.assertTrue(verdicts["Centroid (Hz)"])
        text, ok = bc.report(self.sim, self.quiet_mono_short)
        self.assertFalse(ok)
        self.assertIn("Differs: Level (RMS dB), L/R correlation, Sounds for (s)", text)

    def test_level_offset_calibrates_the_interface(self):
        verdicts = self.verdicts(self.quiet_mono_short, offset=-6.0)
        self.assertTrue(verdicts["Level (RMS dB)"])

    def test_two_octaves_down_moves_the_centroid_and_bands(self):
        rows = {what: (diff, ok) for what, _, _, diff, ok in bc.compare(self.sim, self.dull)}
        self.assertAlmostEqual(rows["Centroid (Hz)"][0], -2.0, delta=0.15)
        self.assertFalse(rows["Centroid (Hz)"][1])
        self.assertFalse(rows["250 Hz band (dB of total)"][1])

    def test_command_line_exit_status_follows_the_verdict(self):
        folder = Path(self.temp.name)
        self.assertEqual(bc.main(["compare", str(folder / "sim.wav"), str(folder / "same.wav")]), 0)
        self.assertEqual(bc.main(["compare", str(folder / "sim.wav"), str(folder / "hw.wav")]), 1)


if __name__ == "__main__":
    unittest.main()
