"""#520 on the test hub, with Buddy Grid open: the module repeats the project the Rhythm
has applied (AF 67: slot, bit 6 flips on every load), so after a USB replug the FM-1 knows
the project again without a reselect. The stand-in lays out the stock 7474 RAM the
module reads (tools/rhythm_standin.py apply_project). The card holds one saved project
(5); an unsaved 9 must still never show 5's samples, a queued request is not an applied
project, and an unchanged beacon never retires what the FM-1 shows
(docs/LINKED_ROUTE_TESTS.md)."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_chain import CARD, title_hash  # noqa: E402
from tools.rhythm_card import project  # noqa: E402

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

    def observed_project(self, state):
        """Replay all observed words, not a guessed active slot mirror.

        The measurement supplies both buffers and the selector flags. The
        addresses below are private stand-in SRAM, not guessed guest pointers.
        """
        r = self.c.rhythm
        r.apply_project(state["selector_slot"])
        obj, a, b = 0x20010200, 0x20010400, 0x20010500

        def w(at, *words):
            r.cpu.mem_write(at, struct.pack(f"<{len(words)}I", *words))

        w(obj + 4, state["observer_flags"])
        w(obj + 12, a, b)
        w(a + 44, state["observer_slot_buffers"][0])
        w(b + 44, state["observer_slot_buffers"][1])
        w(obj + 0x44, state["slot"])  # old fixed word, not the active buffer

    def test_measured_stock_selector_controls_beacon_and_kit(self):
        c = self.c
        path = Path(__file__).resolve().parents[2] / "docs/rhythm-retention-guest-observer-selector-7474.json"
        receipt = json.loads(path.read_text())
        c.card.projects = {
            0: ("A", project("A", [0] * 8)),
            1: ("B", project("B", [1] * 8)),
        }
        for selection in receipt["selection"]:
            with self.subTest(slot=selection["requested"], n=c.rhythm.applies):
                state = selection["states"][-1][1]
                slot = selection["requested"]
                self.assertEqual(state["selector_slot"], slot)
                self.replug(lambda: self.observed_project(state))
                mark = len(c.hub_log)
                before = len(c.card.reads)
                c.pump(1200)
                self.assertEqual({n & 63 for n in self.beacons(mark)}, {slot})
                self.assertEqual(c.fm1_value("direct_project"), slot + 1)
                self.tap_snare_row()
                self.assertIn((3, 7, slot), c.card.reads[before:])
                self.assertNotIn((3, 7, 1 - slot), c.card.reads[before:])
                self.assertEqual(c.fm1_value("direct_title"),
                                 title_hash("Snare.wav" if slot else "Kick.wav"))
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_invalid_selected_buffer_does_not_announce_slot_zero(self):
        c = self.c
        self.replug()
        for pointer in (0, 0x1FFFFFFC, 0x2004FFE0, 0x20050000, 0x20010402):
            with self.subTest(pointer=pointer):
                c.rhythm.apply_project(0)
                obj = 0x20010200
                # Bit 11 chooses buffer 1. A good fixed word cannot rescue it.
                c.rhythm.cpu.mem_write(obj + 4, struct.pack("<I", 2053))
                c.rhythm.cpu.mem_write(obj + 16, struct.pack("<I", pointer))
                mark = len(c.hub_log)
                c.pump(1200)
                self.assertEqual(self.beacons(mark), [])
                self.assertEqual(c.fm1_value("direct_project"), 0)

    def test_selector_changing_during_read_never_emits_beacon(self):
        from unicorn import UC_HOOK_MEM_READ
        c = self.c
        self.replug()
        r = c.rhythm
        r.apply_project(0)
        r.apply_project(1)
        obj, a, b = 0x20010200, 0x20010400, 0x20010500

        def flip_selector(cpu, *_):
            flags, = struct.unpack("<I", cpu.mem_read(obj + 4, 4))
            cpu.mem_write(obj + 4, struct.pack("<I", flags ^ 2048))

        hook = r.cpu.hook_add(UC_HOOK_MEM_READ, flip_selector,
                              begin=a + 44, end=b + 44)
        mark = len(c.hub_log)
        try:
            c.pump(1500)
            self.assertEqual(self.beacons(mark), [])
            self.assertEqual(c.fm1_value("direct_project"), 0)
        finally:
            r.cpu.hook_del(hook)
        r.apply_project(1)
        c.pump(1500)
        self.assertEqual(c.fm1_value("direct_project"), 2)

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
