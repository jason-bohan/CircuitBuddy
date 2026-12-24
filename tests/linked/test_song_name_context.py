"""Actual compiled FM-1 naming editor on the no-bridge USB test hub."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from test_kit_chain import CARD


class SongNameContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1800)

    def open_name(self):
        c = self.c
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 1)

    def name_a(self):
        self.open_name()
        self.c.fm1_tap("SEL")
        self.c.fm1_tap("SAVE")
        self.assertEqual(self.c.fm1_value("song_draft_hash"), 65)

    def assert_retired(self):
        self.assertEqual(self.c.fm1_value("song_open"), 0)
        self.assertEqual(self.c.fm1_value("song_draft_hash"), 0)
        self.assertFalse(self.c.card.written, "naming and retirement must never save to the Rhythm")

    def test_queued_project_and_same_slot_reload(self):
        c = self.c
        self.name_a()
        self.open_name()
        c.fm1_tap("SEL")
        c._hub_in([0xcf, 5+64])  # an observed project request, not applied
        c.pump(120)
        self.assert_retired()
        c._hub_in([0xcf, 5])
        c.pump(1200)
        self.name_a()
        self.open_name()
        c._hub_in([0xcf, 5])  # explicit same-slot reload
        c.pump(150)
        self.assert_retired()
        self.open_name()
        self.assertEqual(c.fm1_value("song_cursor"), 0)

    def test_repeated_beacon_keeps_draft_but_new_applied_edge_retires(self):
        c = self.c
        c.rhythm.apply_project(5)
        c.pump(1200)
        self.name_a()
        self.open_name()
        c.pump(1200)  # repeated same applied-project sample
        self.assertEqual(c.fm1_value("song_open"), 1)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        c.rhythm.apply_project(5)  # stand-in actual load, changes parity
        c.pump(1200)
        self.assert_retired()

    def test_observed_pack_change_and_unplug(self):
        c = self.c
        request = [240, 0, 32, 41, 1, 99, 73, 247]
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(150)
        self.name_a()
        self.open_name()
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(100)
        self.assertEqual(c.fm1_value("song_open"), 1)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        c.rhythm.pack = c.card.pack = 8
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(250)
        self.assert_retired()
        self.name_a()
        self.open_name()
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        self.assert_retired()
        self.assertEqual(c.fm1_value("direct_connected"), 0)
        self.open_name()
        self.assertEqual(c.fm1_value("song_cursor"), 0)


if __name__ == "__main__":
    unittest.main()
