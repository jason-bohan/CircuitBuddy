"""Actual Buddy Grid Drum Kit note routing through the compiled standalone host."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from test_mixer_chain import CARD

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubDrumNoteRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xcf, 5])
        c.pump(100)
        return c

    def choose(self, c, track):
        c.rhythm_tap(8)
        c.rhythm_tap(track-1)
        c.pump(300)
        c.fm1_turn("SELECT", -1)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(600)
        self.assertEqual(c.fm1_value(f"track_kind{track}"), 1, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("cb_page"), 11)

    @staticmethod
    def route(c, channels):
        c.rhythm.channels = channels
        reply, = c.rhythm.receive([0xf0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xf7])
        c._hub_in(reply)
        c.pump(100)

    @staticmethod
    def notes(c, start):
        return [m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xe0==0x80]

    @staticmethod
    def room(c, packets):
        c.fm1_cmd(f"usbh room {packets}", lambda t: t.startswith(("ok", "fail")))

    def test_pad_release_remembers_original_channel_through_busy_usb(self):
        c = self.rig()
        self.choose(c, 7)
        start = len(c.to_rhythm)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x90, 60, 96]])
        self.route(c, (9, 1, 2, 3, 4, 5, 6, 7))
        self.room(c, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x90, 60, 96]])
        self.room(c, -1)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x90, 60, 96], [0x80, 60, 0]])
        c.rhythm_pad(24)
        c.pump(100)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start)[-2:], [[0x99, 60, 96], [0x89, 60, 0]])

    def test_unsafe_or_dropped_attack_never_emits_a_release(self):
        c = self.rig()
        self.choose(c, 7)
        start = len(c.to_rhythm)
        for ch in (1, 15, 127):
            self.route(c, (ch, 1, 2, 3, 4, 5, 6, 7))
            c.rhythm_pad(24)
            c.pump(100)
            c.rhythm_pad(24, 0)
            c.pump(100)
        self.assertEqual(self.notes(c, start), [])
        self.route(c, tuple(range(8)))
        self.room(c, 0)
        c.rhythm_pad(24)
        c.pump(100)
        self.room(c, -1)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [])
        c.rhythm_pad(24)
        c.pump(100)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x90, 60, 96], [0x80, 60, 0]])

    def test_project_reload_and_link_loss_retire_accepted_pad_routes(self):
        c = self.rig()
        self.choose(c, 7)
        c.rhythm_pad(24)
        c.pump(100)
        start = len(c.to_rhythm)
        c._hub_in([0xcf, 5])
        c.pump(600)
        self.assertEqual(self.notes(c, start), [[0x80, 60, 0]])
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x80, 60, 0]], "old key-up must not release twice")
        self.choose(c, 7)
        c.rhythm_pad(24)
        c.pump(100)
        self.room(c, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        start = len(c.to_rhythm)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        self.room(c, -1)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        c._hub_in([0xcf, 5])
        c.pump(400)
        self.choose(c, 7)
        self.assertEqual(self.notes(c, start), [], "old release must not cross to a fresh USB link")
        c.rhythm_pad(24)
        c.pump(100)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x90, 60, 96], [0x80, 60, 0]])

    def test_part_release_survives_engine_reassignment_before_gate_ends(self):
        c = self.rig()
        self.choose(c, 3)
        c.rhythm_tap(9)
        c.pump(200)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        start = len(c.to_rhythm)
        c._hub_in([0xfa])
        c._hub_in([0xf8])
        c.pump(40)
        self.assertEqual(self.notes(c, start), [[0x97, 60, 96]])
        c.rhythm_tap(8)
        c.rhythm_press(2)
        c.pump(450)
        c.rhythm_tap(20)
        c.rhythm_press(2, False)
        c.pump(150)
        self.assertEqual(c.fm1_value("track_kind3"), 2)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x97, 60, 96], [0x87, 60, 0]])
        self.assertEqual(c.fm1_value("hf_note_lease"), 0)

    def test_two_kit_parts_keep_independent_release_routes(self):
        c = self.rig()
        for track, pad in ((3, 24), (4, 16)):
            self.choose(c, track)
            c.rhythm_tap(9)
            c.pump(200)
            c.rhythm_pad(pad)
            c.pump(60)
            c.rhythm_pad(pad, 0)
            c.pump(100)
        start = len(c.to_rhythm)
        c._hub_in([0xfa])
        c._hub_in([0xf8])
        c.pump(40)
        self.assertEqual(sorted(self.notes(c, start)), [[0x90, 60, 96], [0x97, 60, 96]])
        self.route(c, (9, 1, 2, 3, 4, 5, 6, 10))
        start = len(c.to_rhythm)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertEqual(sorted(self.notes(c, start)), [[0x80, 60, 0], [0x87, 60, 0]])
        self.assertEqual(c.card.writes, [])
