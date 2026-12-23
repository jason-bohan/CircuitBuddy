"""Test-only #520 project-owned Kit layout boundaries on the compiled USB test hub."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from rhythm_card import project  # noqa: E402
from test_kit_layout_chain import PATTERN_SETTINGS, THREE_THREE_TWO  # noqa: E402
from test_kit_modes_chain import SAMPLE  # noqa: E402
from test_mixer_chain import CARD  # noqa: E402


class HubKitProjectIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def new_chain(self, samples=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(samples or {})
        c.card.projects[6] = ("Kit B", project("Kit B", CARD.get("slots", ()),
                                               CARD.get("volumes", ())))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        return c

    @staticmethod
    def kit(c):
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)
        c.pump(300)

    @staticmethod
    def guest_has_a_shape(c):
        # Pad 12 only belongs to Track 1 in the saved 3-3-2 fixture.
        before = len(c.hub_log)
        c.rhythm_pad(THREE_THREE_TWO[0])
        c.pump(100)
        c.rhythm_pad(THREE_THREE_TWO[0], 0)
        c.pump(150)
        return [0xaf, 116, 1] in [m for _, direction, m in c.hub_log[before:]
                                  if direction == "R->F"]

    @staticmethod
    def layout(data):
        at = data.index(b"cbpt")
        size = struct.unpack_from("<I", data, at+4)[0]
        body = data[at+8:at+8+size]
        if not body[5] & 2:
            return None
        end = len(body) - (88 if body[5] & 8 else 0)
        return tuple(body[end-9:end])

    def save_a(self):
        c = self.new_chain()
        self.kit(c)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.rhythm_tap(1)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.pump(300)
        self.kit(c)
        self.assertTrue(self.guest_has_a_shape(c))
        c.pump(2500)
        c.fm1_tap("SAVE")
        c.pump(4000)
        written = [(slot, name) for slot, name, verified in c.card.written
                   if verified and "CB Parts 06-" in name]
        self.assertEqual(len(written), 1, "fixture must save A before switching")
        slot, _ = written[0]
        a = c.card.samples[slot]
        self.assertEqual(self.layout(a[1]), tuple(THREE_THREE_TWO + [1]))
        return c, slot, a

    def test_cold_first_kit_loads_its_layout_without_track_three_detour(self):
        c, slot, a = self.save_a()
        fresh = self.new_chain({slot: a})
        self.kit(fresh)
        fresh.pump(5000)
        self.assertIn((5, 7, slot), fresh.card.reads,
                      "known A Kit must read its CB Parts without visiting another track")
        self.assertTrue(self.guest_has_a_shape(fresh), "A's saved shape was not restored")
        self.assertEqual(fresh.card.writes, [])

    def test_same_loaded_module_blank_b_restores_default_not_a(self):
        c, slot, a = self.save_a()
        c.to_bridge("rhythm", [0xcf, 6])
        c.pump(100)
        self.kit(c)
        c.pump(5000)
        self.assertFalse(self.guest_has_a_shape(c), "same live module must not keep A's custom shape")
        self.assertEqual(c.card.samples[slot], a)

    def test_unconfirmed_replug_does_not_restore_a_layout(self):
        c, slot, a = self.save_a()
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(300)
        c.rhythm.cpu.mem_write(0x400, bytes(c.rhythm.image))
        c.rhythm.start()
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1500)
        start = len(c.hub_log)
        self.kit(c)
        c.pump(5000)
        self.assertFalse(self.guest_has_a_shape(c), "unconfirmed project must not get A's layout")
        sdk = [240, 0, 32, 41, 0, 96]
        self.assertEqual([m for _, direction, m in c.hub_log[start:]
                          if direction == "F->R" and m[:6] == sdk and len(m) > 6 and m[6] in (4, 5, 6)], [])
        self.assertEqual(c.card.samples[slot], a)

    def test_blank_b_does_not_restore_or_save_a_layout(self):
        c, slot, a = self.save_a()
        c.to_bridge("rhythm", [0xcf, 6])
        c.pump(100)
        # Same USB link, pinned module restored as on a project/module change.
        c.rhythm.cpu.mem_write(0x400, bytes(c.rhythm.image))
        c.rhythm.start()
        self.kit(c)
        c.pump(5000)
        inherited = self.guest_has_a_shape(c)
        writes = len(c.card.written)
        c.fm1_tap("SAVE")
        c.pump(4000)
        b = [(s, n) for s, n, ok in c.card.written[writes:]
             if ok and "CB Parts 07-" in n]
        with self.subTest("live guest layout"):
            self.assertFalse(inherited, "blank B inherited A's 3-3-2 shape")
        with self.subTest("saved layout"):
            for s, _ in b:
                self.assertNotEqual(self.layout(c.card.samples[s][1]), self.layout(a[1]),
                                    "B SAVE persisted A's untouched layout")
        self.assertEqual(c.card.samples[slot], a, "B may not change A's file")


if __name__ == "__main__":
    unittest.main()
