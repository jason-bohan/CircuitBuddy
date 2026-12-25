"""#1015 on the test hub: how far Buddy Grid's applied-project beacon (AF 67, #1048) can be
trusted. It names the slot the Rhythm has loaded and flips bit 6 on every load, but it
carries no pack and no card identity. These cases check the FM-1 against a pack switch,
a switch the load counter doesn't see, a quick replaced load, a Program Change that
disagrees with the beacon and a different card behind the same pack number
(docs/RHYTHM_APPLIED_PROJECT.md, docs/LINKED_ROUTE_TESTS.md). The stand-in only lays out
stock RAM; none of this is physical proof of what a 7474 does."""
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
class HubAppliedProjectProof(unittest.TestCase):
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

    def project(self):
        return self.c.fm1_value("direct_project")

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
        if while_unplugged:
            while_unplugged()
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(400)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        self.assertEqual(self.project(), 0, "a replug forgets the project")

    def a_known_by_beacon(self):
        """Project 5 of pack 7, learned from the beacon alone, and its file read once."""
        c = self.c
        self.replug()
        c.rhythm.apply_project(5)
        c.pump(1200)
        self.assertEqual(self.project(), 6)
        self.tap_snare_row()
        self.assertIn((3, 7, 5), c.card.reads)

    def switch_pack(self, pack=8):
        # The new pack holds a project at the same slot, so a read of (3, pack, 5) is the
        # right file and a read of (3, 7, 5) after the switch is the old pack's.
        self.c.rhythm.pack = self.c.card.pack = pack

    def test_pack_switch_with_a_load_reads_only_the_new_pack(self):
        """The beacon edge for the load can land before any settings reply shows the new
        pack. The FM-1 may then hold slot 5 against the old pack number, but every file
        read checks the pack first, so it never reads pack 7's project after the switch,
        and the next beacon names slot 5 in pack 8."""
        c = self.c
        self.a_known_by_beacon()
        before = len(c.card.reads)
        self.switch_pack()
        c.rhythm.apply_project(5)         # the pack load is a load: parity flips
        c.pump(1200)
        self.tap_snare_row()              # settings reply: pack 8, so this tap is refused
        self.assertNotIn((3, 7, 5), c.card.reads[before:], "pack 7's project after the switch")
        c.pump(1200)                      # the next unchanged beacon, now against pack 8
        self.assertEqual(self.project(), 6)
        self.tap_snare_row()
        self.assertIn((3, 8, 5), c.card.reads[before:])
        self.assertNotIn((3, 7, 5), c.card.reads[before:])
        self.assertEqual(c.fm1_value("direct_view"), 1)

    @unittest.expectedFailure
    def test_pack_switch_the_load_count_misses_is_not_an_applied_project(self):
        """FINDING (#1015): if a pack switch leaves the stock slot and Arrhythmia's load
        count as they were (untested on hardware: bench row 1.56), the beacon value is the
        one the FM-1 saw before the switch. That is no evidence of a load in the new pack,
        but the pack change clears the FM-1's last beacon, so the same value is taken as a
        fresh applied notice for pack 8. Truthful behaviour: stay unknown until a value
        changes (or a Program Change) after the pack change."""
        c = self.c
        self.a_known_by_beacon()
        mark = len(c.hub_log)
        self.switch_pack()
        self.tap_snare_row()              # the FM-1 learns pack 8 and forgets the project
        c.pump(1500)
        self.assertEqual(set(self.beacons(mark)), {5 | 64}, "nothing new was loaded")
        self.assertEqual(self.project(), 0, "an unchanged beacon named slot 5 in pack 8")

    def test_a_later_load_in_the_new_pack_is_applied(self):
        c = self.c
        self.a_known_by_beacon()
        before = len(c.card.reads)
        self.switch_pack()
        self.tap_snare_row()
        c.rhythm.apply_project(5)         # a same-slot reload in pack 8
        c.pump(1200)
        self.assertEqual(self.project(), 6)
        self.tap_snare_row()
        self.assertIn((3, 8, 5), c.card.reads[before:])
        self.assertNotIn((3, 7, 5), c.card.reads[before:])

    def test_a_load_replaced_within_a_sample_pair_is_never_named(self):
        """Two equal samples a third of a second apart: a project that is replaced before
        the second sample is never reported."""
        c = self.c
        self.a_known_by_beacon()
        mark = len(c.hub_log)
        c.rhythm.apply_project(9)
        c.pump(100)
        c.rhythm.apply_project(11)
        c.pump(1500)
        self.assertNotIn(9, [b & 63 for b in self.beacons(mark)])
        self.assertEqual(self.project(), 12)

    def test_queued_then_replaced_names_only_the_applied_project(self):
        c = self.c
        self.a_known_by_beacon()
        mark = len(c.hub_log)
        c._hub_in([0xCF, 64 + 9])         # queue 9
        c.pump(50)
        c._hub_in([0xCF, 64 + 11])        # replace it with 11
        c.pump(1200)
        self.assertEqual(self.project(), 0, "nothing is applied yet")
        c.rhythm.apply_project(11)
        c.pump(1200)
        self.assertEqual(self.project(), 12)
        self.assertNotIn(9, [b & 63 for b in self.beacons(mark)])

    def test_the_beacon_overrides_a_program_change_it_disagrees_with(self):
        """A low Program Change for 9 with stock RAM still on 5 (nothing loaded): the
        beacon reads the loaded slot, so once two samples agree the FM-1 follows it back
        to 5. Documents which notice wins; it is not a claim about real 7474 timing."""
        c = self.c
        self.a_known_by_beacon()
        c._hub_in([0xCF, 9])
        c.pump(50)
        self.assertEqual(self.project(), 10)
        c.pump(1200)
        self.assertEqual(self.project(), 6)

    def test_a_different_card_behind_the_same_pack_number_is_read_again(self):
        """The beacon has no card identity. After a replug with another card in (cold
        boot: the load count starts again), the FM-1 takes slot 5 as applied and must read
        the new card's file rather than keep anything from the old one. Only the file
        read and its CRC tell the two cards apart."""
        c = self.c
        self.a_known_by_beacon()
        other = dict(CARD, name="Other card")

        def swap():
            from rhythm_card import SyntheticCard
            c.card = SyntheticCard(other, pack=7, project_slot=5)
            c.rhythm.applies = 0
            c.rhythm.apply_project(5)
        self.replug(swap)
        c.pump(1200)
        self.assertEqual(self.project(), 6)
        self.tap_snare_row()
        self.assertEqual(c.card.reads[:1], [(3, 7, 5)], "the new card's project is read")


if __name__ == "__main__":
    unittest.main()
