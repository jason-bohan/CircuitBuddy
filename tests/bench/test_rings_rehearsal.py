"""The tail check must reject a stolen voice even when the output is loud."""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import rehearse_rings as rings


class TailCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rate = 48046.875
        cls.low, cls.high = [
            [round(100000 * math.sin(2 * math.pi * hz * i / cls.rate))
             for i in range(rings.END * rings.BLOCK)]
            for hz in rings.PITCHES
        ]

    def test_both_notes_in_release_window(self):
        pair = [x + y for x, y in zip(self.low, self.high)]
        result = rings.assess({"low": self.low, "high": self.high, "pair": pair}, self.rate)
        self.assertTrue(result["both_tails_pass"])

    def test_first_tail_cut_by_second_note(self):
        split = rings.SECOND * rings.BLOCK
        pair = self.low[:split] + self.high[split:]
        result = rings.assess({"low": self.low, "high": self.high, "pair": pair}, self.rate)
        self.assertFalse(result["both_tails_pass"])

    def test_a_single_sound_with_both_frequencies_is_insufficient(self):
        pair = [x + y for x, y in zip(self.low, self.high)]
        result = rings.assess(dict.fromkeys(rings.SCENES, pair), self.rate)
        self.assertFalse(result["both_tails_pass"])
