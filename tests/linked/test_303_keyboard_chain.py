"""Buddy Grid's Track 8 303 keyboard beside the real bridge and FM-1 (#599,
docs/RHYTHM_303.md). The pack publishes the 303 on physical Rhythm Track 8. In
the shipped module, Sample then Velocity selects the 303 keyboard. A pad plays
the 303 through the host's note port on Track 8 and releases it, and a knob turn
sets that engine's macro through the host's parameter call. Neither reaches the
FM-1 or the bridge's synth lanes, and no Rhythm pattern is written. Number 2
returns the pads to the FM-1 piano (Track 2 WTS), and the 303 stays silent."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
SAMPLE, VELOCITY = 8, 10                # Rhythm buttons
LOW_C, C1 = 24, 36                      # the 303 keyboard's lower C pad and its note
SLOTS = "CircuitBuddy.Slots.7.5"


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class Track8KeyboardChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, lane_storage(), track8_module="303")
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.slots = self.c.bridge_storage()[SLOTS]

    def played(self, pad, velocity=100):
        """Press and release a pad; return the host notes and what the bridge sent the FM-1."""
        c = self.c
        notes, fm1 = len(c.rhythm.notes), len(c.to_fm1)
        c.rhythm_pad(pad, velocity)
        c.pump(60)
        c.rhythm_pad(pad, 0)
        c.pump(200)
        return c.rhythm.notes[notes:], c.to_fm1[fm1:]

    @staticmethod
    def synth_traffic(frames):
        """Bridge → FM-1 frames other than its transport and position readouts (cmd 107)."""
        return [m for m in frames if not (m[:4] == CB and m[4] == 107)]

    @hub_covered("Buddy Grid plays Track 8's 303 itself, nothing for the FM-1 (tests/linked/hub_walkthrough.py)")
    def test_the_303_keyboard_plays_track_8_and_leaves_the_fm1_alone(self):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.pump(100)
        c.rhythm_tap(VELOCITY)
        c.pump(200)
        notes, fm1 = self.played(LOW_C)
        self.assertEqual(notes, [(7, C1, 100), (7, C1, 0)], "the 303 on Track 8, attack and release")
        self.assertEqual(self.synth_traffic(fm1), [], "nothing for the FM-1")

        # Knob 1: the 303's first macro (host parameter 6) from 64, not an FM-1 control.
        params, fm1 = len(c.rhythm.params), len(c.to_fm1)
        for msg in c.rhythm.knob(0, 5):
            c.to_bridge("rhythm", msg)
        c.pump(200)
        self.assertEqual(c.rhythm.params[params:], [(7, 6, 69)])
        self.assertEqual(self.synth_traffic(c.to_fm1[fm1:]), [])
        self.assertEqual(c.bridge_storage()[SLOTS], self.slots, "no synth lane changed")

        # Number 2: the pads play the FM-1's Track 2 WTS again, and the 303 stays silent.
        c.rhythm_tap(1)
        c.pump(200)
        self.assertIn("WTS", c.reports[-1])
        notes, fm1 = self.played(LOW_C)
        self.assertEqual(notes, [])
        self.assertTrue(self.synth_traffic(fm1), "the pad reached the FM-1")
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)


if __name__ == "__main__":
    unittest.main()
