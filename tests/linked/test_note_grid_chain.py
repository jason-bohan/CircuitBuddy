"""A synth Note grid through the whole route (#581, contract row BDY-03): with
Track 3 Bass assigned, Sample + number 3 opens its Note grid in the shipped
Buddy Grid module. Two pads in one column draw two pitches on the same step
(AB). Holding one and turning Length (knob 4) selects it (AA) and sends a gate
change (A8). The real bridge stores both pitches on that step, changes only the
held one's gate, and the compiled FM-1 shows the roll and the held note's gate.
Going back to the drum kit leaves the Bass patch as it was. Nothing is written
to the Rhythm patterns."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
CB_ROLL, CB_KIT_OR_DRUM = 10, (8, 11)     # FM-1 pages: piano roll; drum or Finger Drums
SAMPLE, LENGTH = 8, 3                     # Rhythm button; zero-based macro knob
C4_PAD, D4_PAD = 24, 8                    # step 1 of the Bass Note grid at base 60: C4 and D4
C4, D4 = 60, 62
SLOTS = "CircuitBuddy.Slots.7.5"


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class NoteGridChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, lane_storage())     # Track 3 Bass, an empty phrase
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.patch = self.track3()["patch"]
        # Sample + number 3: Track 3's Note grid.
        self.c.rhythm_press(SAMPLE)
        self.c.pump(30)
        self.c.rhythm_tap(2)
        self.c.rhythm_press(SAMPLE, False)
        self.c.pump(300)

    def track3(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]

    def step1(self):
        """Track 3's step 1 as {pitch: gate}."""
        phrase = self.track3()["phrase"]
        notes = [phrase["notes"].get("0")] + phrase.get("chords", {}).get("0", [])
        return {n["pitch"]: n["gate"] for n in notes if n}

    def tap(self, pad):
        self.c.rhythm_pad(pad)
        self.c.pump(60)
        self.c.rhythm_pad(pad, 0)
        self.c.pump(100)

    def roll(self, since=0):
        """The bridge's latest FM-1 roll frame (cmd 64) since a point."""
        frames = [m for m in self.c.to_fm1[since:] if m[:5] == CB + [64]]
        self.assertTrue(frames, "the bridge sent the FM-1 its roll")
        return frames[-1]

    def test_two_pitches_in_one_column_and_length_on_the_held_one(self):
        c = self.c
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL, "the FM-1 opens Track 3's roll")
        since = len(c.to_fm1)
        self.tap(C4_PAD)
        self.tap(D4_PAD)
        self.assertEqual(self.step1(), {C4: 5, D4: 5}, "both pitches on step 1, default gate")
        frame = self.roll(since)
        self.assertEqual(frame.count(C4), 1)
        self.assertEqual(frame.count(D4), 1)

        # Hold D4 only and turn Length up 16: the FM-1 reads the held note's gate.
        c.rhythm_pad(D4_PAD)
        c.pump(60)
        for msg in c.rhythm.knob(LENGTH, 16):
            c.to_bridge("rhythm", msg)
        c.pump(100)
        self.assertEqual(c.fm1_value("cb_detail_gate"), 21)
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)
        c.rhythm_pad(D4_PAD, 0)
        c.pump(200)
        self.assertEqual(self.step1(), {C4: 5, D4: 21}, "only the held pitch's gate changed")
        self.assertEqual(c.rhythm.pattern_writes, [])

        # A Length turn with nothing held changes nothing.
        for msg in c.rhythm.knob(LENGTH, -16):
            c.to_bridge("rhythm", msg)
        c.pump(200)
        self.assertEqual(self.step1(), {C4: 5, D4: 21})

    def test_back_to_the_drum_kit_keeps_the_bass_patch(self):
        c = self.c
        self.tap(C4_PAD)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                 # number 1: the drum kit
        c.pump(300)
        self.assertIn(c.fm1_value("cb_page"), CB_KIT_OR_DRUM)
        track = self.track3()
        self.assertEqual(track["patch"], self.patch, "the Bass patch is unchanged")
        self.assertEqual(self.step1(), {C4: 5})
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
