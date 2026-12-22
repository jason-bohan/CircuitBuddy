"""Recording Finger Drums into native tracks through the whole route (#571):
with the drum kit focused and the Rhythm playing, Rec arms the shipped Buddy
Grid module and each kit-pad hit is written to its own native drum track at the
playing step, through the pattern mailbox. Overdub keeps earlier hits. Replace,
chosen with knob 1 on the compiled FM-1's kit page, reaches the module through
the real bridge, and a pass then clears only the tracks it played."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_gap  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

KIT_PADS = [20, 21, 22, 23, 28, 29, 30, 31]   # Buddy Grid's default kit block, Tracks 1-8
HIT_PITCH, VELOCITY = 72, 96                    # a drum hit's native step (grid.c write_step); pad velocity
CB_KIT = 11
REPLACE = 4                                     # the module's STATUS capture bit for Replace


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class DrumRecordChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})},
                       card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_tap(8)        # Sample
        self.c.rhythm_tap(0)        # number 1: the drum kit
        self.c.pump(300)

    def rec(self):
        self.c.rhythm_press(16)
        self.c.rhythm_press(16, False)
        self.c.pump(200)

    def hit(self, track, step):
        """Tap a track's kit pad in the first half of a sixteenth, so the module takes that step."""
        c = self.c
        while c.pos // 6 != step or c.pos % 6 > 2:
            c.pump(10)
        c.rhythm_pad(KIT_PADS[track])
        c.pump(40)
        c.rhythm_pad(KIT_PADS[track], 0)

    def rows(self):
        """The stand-in's native drum rows: {track: [steps that are on]}, bar 1."""
        out = {}
        for track, row in self.c.rhythm.rows.items():
            on = [s for s in range(16) if row[5 * s + 1]]
            for s in on:
                self.assertEqual((row[5 * s], row[5 * s + 2]), (HIT_PITCH, VELOCITY), f"track {track} step {s}")
            if on:
                out[track] = on
        return out

    def test_overdub_writes_each_hit_to_its_track_and_step(self):
        c = self.c
        c.rhythm_start()
        c.pump(300)
        self.rec()
        self.assertTrue(c.rhythm.status()["capture"] & 1, "Rec armed the kit")
        for track, step in ((0, 4), (1, 9), (4, 12), (0, 14)):
            self.hit(track, step)
        c.pump(600)
        self.rec()
        # Overdub: Track 1 keeps its first hit; only the tracks played were written.
        self.assertEqual(self.rows(), {0: [4, 14], 1: [9], 4: [12]})
        self.assertEqual({t for t, _ in c.rhythm.pattern_writes}, {0, 1, 4})
        self.assertFalse(c.rhythm.status()["capture"] & 1, "Rec again disarmed")
        self.assertEqual(c.rhythm.restarts, 0, "recording needs no restart")

    @hub_gap(5)
    def test_replace_from_the_fm1_clears_only_the_tracks_played(self):
        c = self.c
        c.rhythm_start()
        c.pump(300)
        self.rec()
        self.hit(0, 4)
        self.hit(1, 9)
        c.pump(400)
        self.rec()
        self.assertEqual(self.rows(), {0: [4], 1: [9]})
        c.rhythm_stop()
        c.pump(300)

        # Knob 1 right on the FM-1's kit page chooses Replace; the bridge reconfigures Buddy Grid.
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT, "the hits opened the FM-1 kit page")
        restarts = c.rhythm.restarts
        c.fm1_turn("K1", 1)
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, restarts + 1)
        self.assertTrue(c.rhythm.status()["capture"] & REPLACE, "the module records in Replace")

        c.rhythm_start()
        c.pump(300)
        self.rec()
        self.hit(0, 8)
        c.pump(2200)                # a full bar past the hit: the playhead sweeps step 4 again
        self.rec()
        # Track 1's earlier hit is gone and its new one is in; Track 2, not played, keeps its hit.
        self.assertEqual(self.rows(), {0: [8], 1: [9]})


if __name__ == "__main__":
    unittest.main()
