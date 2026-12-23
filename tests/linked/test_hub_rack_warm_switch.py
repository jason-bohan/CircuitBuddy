"""Test-only #756/#520 warm rack isolation checks; disposable test-hub card, no laptop bridge."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CARD  # noqa: E402
from rhythm_card import project  # noqa: E402
import test_hub_rack_save as rack_fixture  # noqa: E402
from test_hub_parts_format_compat import part_file  # noqa: E402


class HubRackWarmSwitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, slot=5):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        # Both native projects are on the same pack; neither file listing
        # nor a USB reset is being used as active-project evidence.
        c.card.projects[6] = ("Rack B", project("Rack B", CARD.get("slots", ()),
                                                CARD.get("volumes", ())))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, slot])
        c.pump(100)
        return c

    @staticmethod
    def rack(c):
        return bytes(c.fm1_value(f"hub_rack_{i}") for i in range(rack_fixture.RACK))

    @staticmethod
    def warm_change(c, slot, number=3):
        c.to_bridge("rhythm", [0xcf, slot])
        c.pump(150)
        c.rhythm_tap(8)
        c.rhythm_tap(number-1)
        c.pump(3500)

    @staticmethod
    def save(c):
        c.fm1_tap("SAVE")
        c.pump(4000)

    def save_a(self):
        c = self.start()
        rack_fixture.HubRackSave.pick(c, 3, 2)
        c.fm1_turn("K1", 9)
        c.pump(200)
        rack_fixture.HubRackSave.pick(c, 4, 4)
        c.fm1_turn("K1", 3)
        c.pump(200)
        a = self.rack(c)
        self.assertEqual((a[22], a[23], a[33], a[34]), (4, 71, 6, 4))
        self.save(c)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        return c, a

    def saved_rack(self, c, after, project_number):
        matches = [(slot, name) for slot, name, verified in c.card.written[after:]
                   if verified and f"CB Parts {project_number:02d}-" in name]
        if not matches:
            return None
        slot, name = matches[-1]
        saved_name, data = c.card.samples[slot]
        self.assertEqual(saved_name, name)
        offset = data.index(b"cbpt")
        size = struct.unpack_from("<I", data, offset+4)[0]
        body = data[offset+8:offset+8+size]
        self.assertEqual(body[:4], b"CBP1")
        self.assertTrue(body[5] & 8)
        return body[-rack_fixture.RACK:]

    def assert_no_prior_slots(self, saved, previous):
        for offset in (22, 33):
            self.assertNotEqual(saved[offset:offset+11], previous[offset:offset+11],
                                f"A's untouched slot {offset//11+1} leaked into B")

    def check_blank_or_legacy(self, legacy, corrupt=False):
        c, a = self.save_a()
        a_file = c.card.samples[2]
        if legacy:
            c.card.samples[3] = ("03_CB Parts 07-0001.wav", part_file(2, 1))
            b_file = c.card.samples[3]
            if corrupt:
                c.card.bad_crc.add((5, 7, 3))
        reads = len(c.card.reads)
        self.warm_change(c, 6)
        if legacy:
            self.assertIn((5, 7, 3), c.card.reads[reads:])
        # No explicit Carry/Copy command or B rack choice happened. SAVE
        # either safely refuses in this state or persists a B-owned rack,
        # never the untouched prior project's Bass/FM.
        writes = len(c.card.written)
        self.save(c)
        b = self.saved_rack(c, writes, 7)
        if b is not None:
            self.assertNotEqual(b, a, "B SAVE persisted all 88 rack bytes from A")
            self.assert_no_prior_slots(b, a)
        self.assertEqual(c.card.samples[2], a_file, "B SAVE must preserve A's file")
        if corrupt:
            self.assertEqual(c.card.samples[3], b_file, "unreadable B's original copy is preserved")

    def test_blank_b_does_not_save_a_rack(self):
        self.check_blank_or_legacy(False)

    def test_legacy_b_does_not_save_a_rack(self):
        self.check_blank_or_legacy(True)

    def test_unreadable_b_does_not_save_a_rack_or_replace_its_copy(self):
        self.check_blank_or_legacy(True, corrupt=True)

    def test_intentional_b_selection_does_not_carry_other_a_assignments(self):
        c, a = self.save_a()
        self.warm_change(c, 6)
        rack_fixture.HubRackSave.pick(c, 5, 3)
        writes = len(c.card.written)
        self.save(c)
        b = self.saved_rack(c, writes, 7)
        self.assertIsNotNone(b, "an explicit B engine selection must be savable")
        self.assertEqual(b[44], 5, "B deliberately selected Chord on Track 5")
        self.assert_no_prior_slots(b, a)

    def test_b_same_engine_starts_with_b_default_patch(self):
        c, a = self.save_a()
        self.warm_change(c, 6)
        self.assertEqual(self.rack(c)[22], 0, "B has no saved assignment")
        rack_fixture.HubRackSave.pick(c, 3, 2)
        b = self.rack(c)
        self.assertEqual((b[22], b[23]), (4, 62), "B Bass must not inherit A's edited cutoff")
        self.assertNotEqual(b[23], a[23])

    def test_valid_different_racks_restore_b_then_a(self):
        c, a = self.save_a()
        other = self.start(6)
        rack_fixture.HubRackSave.pick(other, 5, 3)
        b = self.rack(other)
        self.save(other)
        self.assertNotEqual(a, b)
        self.assertEqual(other.card.written, [(2, "02_CB Parts 07-0001.wav", True)])
        c.card.samples[3] = ("03_CB Parts 07-0001.wav", other.card.samples[2][1])
        self.warm_change(c, 6)
        self.assertEqual(self.rack(c), b)
        self.warm_change(c, 5, number=5)
        self.assertEqual(self.rack(c), a)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])


if __name__ == "__main__":
    unittest.main()
