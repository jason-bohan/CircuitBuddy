"""#520 on the test hub, with Buddy Grid open: the module repeats the project the Rhythm
has applied (AF 67: slot, bit 6 flips on every load), so after a USB replug the FM-1 knows
the project again without a reselect. The stand-in lays out the stock 7474 RAM the
module reads (tools/rhythm_standin.py apply_project). The card holds one saved project
(5); an unsaved 9 must still never show 5's samples, a queued request is not an applied
project, and an unchanged beacon never retires what the FM-1 shows
(docs/LINKED_ROUTE_TESTS.md)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

BEACON = 67


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubAppliedProjectBeacon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def beacons(self, since=0):
        return [m[2] for _, way, m in self.c.hub_log[since:]
                if way == "R->F" and len(m) == 3 and m[0] == 0xAF and m[1] == BEACON]

    def tap_snare_row(self):
        c = self.c
        c.rhythm_tap(8)                   # Sample
        c.rhythm_tap(0)                   # number 1: the drum kit
        c.rhythm.pad(8)                   # row 2: Track 2's Snare
        c.pump(60)
        c.rhythm.pad(8, 0)
        c.pump(1500)

    def replug(self, while_unplugged=None):
        c = self.c
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(100)
        self.assertEqual(c.fm1_value("direct_connected"), 0)
        if while_unplugged:
            while_unplugged()
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(400)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        self.assertEqual(c.fm1_value("direct_project"), 0, "a replug forgets the project")

    def a_known_by_beacon(self):
        c = self.c
        self.replug()                     # forget the project the chain started with
        c.rhythm.apply_project(5)
        c.pump(1200)                      # two equal samples, then the beacon
        self.assertIn(5 | 64, self.beacons(), "load 1 has parity 1")
        self.assertEqual(c.fm1_value("direct_project"), 6)
        self.tap_snare_row()
        self.assertIn((3, 7, 5), c.card.reads)
        self.assertEqual(c.fm1_value("direct_view"), 1)

    def test_no_stock_state_sends_no_beacon(self):
        self.replug()
        self.c.pump(1500)
        self.assertEqual(self.beacons(), [])
        self.assertEqual(self.c.fm1_value("direct_project"), 0)

    def test_unchanged_a_comes_back_after_a_replug(self):
        self.a_known_by_beacon()
        before = len(self.c.card.reads)
        self.replug()
        self.c.pump(1200)
        self.assertEqual(self.c.fm1_value("direct_project"), 6, "the beacon names A again")
        self.tap_snare_row()
        self.assertEqual(self.c.card.reads[before:], [(3, 7, 5), (5, 7, 1)])
        self.assertEqual(self.c.fm1_value("direct_view"), 1)

    def test_unsaved_b_loaded_while_unplugged_never_shows_a(self):
        self.a_known_by_beacon()
        before = len(self.c.card.reads)
        self.replug(lambda: self.c.rhythm.apply_project(9))
        self.c.pump(1200)
        self.assertEqual(self.c.fm1_value("direct_project"), 10)
        self.tap_snare_row()
        self.assertNotIn((3, 7, 5), self.c.card.reads[before:], "project 5's file is not project 9")
        self.assertNotEqual(self.c.fm1_value("direct_view"), 1)

    def test_an_unchanged_beacon_keeps_the_waveform(self):
        self.a_known_by_beacon()
        before = len(self.c.card.reads)
        mark = len(self.c.hub_log)
        self.c.pump(2000)
        self.assertGreaterEqual(len(self.beacons(mark)), 3, "the beacon repeats")
        self.assertEqual(self.c.fm1_value("direct_view"), 1)
        self.assertEqual(self.c.card.reads[before:], [])

    def test_a_queued_request_is_not_applied_until_the_load(self):
        self.a_known_by_beacon()
        self.c._hub_in([0xCF, 64 + 9])    # the Rhythm queues project 9
        self.c.pump(50)
        self.assertEqual(self.c.fm1_value("direct_project"), 0)
        self.c.pump(1200)
        self.assertEqual(self.c.fm1_value("direct_project"), 0, "A's unchanged beacon doesn't confirm A")
        self.c.rhythm.apply_project(5)    # a same-slot reload: parity flips
        self.c.pump(1200)
        self.assertIn(5, self.beacons())
        self.assertEqual(self.c.fm1_value("direct_project"), 6)

    def test_a_program_change_and_its_beacon_retire_once(self):
        c = self.c
        self.replug()
        c._hub_in([0xCF, 5])
        c.rhythm.apply_project(5)
        c.pump(50)
        self.tap_snare_row()
        self.assertEqual(c.fm1_value("direct_view"), 1)
        before = len(c.card.reads)
        c.pump(1500)                      # the beacon for 5 only confirms the Program Change
        self.assertIn(5 | 64, self.beacons())
        self.assertEqual(c.fm1_value("direct_view"), 1)
        self.assertEqual(c.card.reads[before:], [])


if __name__ == "__main__":
    unittest.main()
