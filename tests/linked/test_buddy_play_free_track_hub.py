"""The compiled Blunt Note shortcut and hosted FM-1 share the actual test hub.

The ABI 4 stand-in answers pattern reads. These are synthetic current patterns,
not evidence that a physical SD project or another pattern in its chain is free.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_standin import RhythmStandin

try:
    import unicorn
except ImportError:
    unicorn = None

HIT = bytes([72, 1, 100, 7, 0])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class FreeTracksHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def choose(self, busy):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for t in busy:
            c.rhythm.rows[t] = HIT + bytes(5) * 31
        rows = dict(c.rhythm.rows)
        c.to_bridge("rhythm", [0xCF, 5])
        start = len(c.hub_log)
        # Press immediately, before the first ABI 4 bank read has completed.
        c.rhythm_tap(9)
        c.pump(3000)
        self.assertEqual(c.rhythm.rows, rows)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])
        outbound = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        return c, outbound

    def test_all_busy_does_not_retarget_any_samples(self):
        c, outbound = self.choose(range(8))
        changes = [m for m in outbound if len(m) == 3 and m[0] & 0xF0 == 0xB0]
        self.assertEqual(changes, [], c.hub_log_text(100))
        self.assertEqual(c.fm1_value("bp_ready"), 0)

    def test_early_pick_selects_only_verified_free_tracks(self):
        c, outbound = self.choose((0, 1, 3, 4, 5, 7))
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(100))
        changes = [m for m in outbound if len(m) == 3 and m[0] & 0xF0 == 0xB0]
        self.assertEqual({m[0] & 15 for m in changes}, {2, 6})
        self.assertEqual({m[0] & 15 for m in changes if m[1:] == [8, 80]}, {2, 6})


    def test_warm_picker_does_not_retarget_newly_occupied_lane(self):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for t in range(8):
            if t != 5:
                c.rhythm.rows[t] = HIT + bytes(5) * 31
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(100)  # both initial read banks finish, before the periodic refresh
        c.rhythm.rows[5] = HIT + bytes(5) * 31
        rows = dict(c.rhythm.rows)
        start = len(c.hub_log)
        c.rhythm_tap(9)
        c.pump(3000)
        outbound = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        changes = [m for m in outbound if len(m) == 3 and m[0] & 0xF0 == 0xB0]
        self.assertEqual(changes, [], c.hub_log_text(100))
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        self.assertEqual(c.rhythm.rows, rows)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
