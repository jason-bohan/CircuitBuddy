"""Real Buddy Grid Thumb image and compiled FM-1 over the no-bridge hub."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from test_kit_chain import CARD

TEXT = (18, 84, 60)
FUNCTION = (75, 40, 102)
HELD = (220, 225, 245)
G = 12


def title_hash(text):
    total = 0
    for ch in text:
        total = (31 * total + ord(ch)) & 0x7fffffff
    return total


class SongGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.host = build_serve_host(folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1800)

    def editor(self):
        c = self.c
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(140)
        self.assertEqual(c.fm1_value("song_open"), 1)

    def keyboard(self):
        c = self.c
        c.rhythm_press(14)
        c.rhythm_tap(25)
        c.rhythm_press(14, False)
        c.pump(140)
        self.assertEqual(c.fm1_value("song_grid"), 1)

    def test_all_keys_leds_and_mixed_title(self):
        c = self.c
        self.editor()
        self.keyboard()
        start = len(c.hub_log)
        for pad in range(32):
            idle = TEXT if pad < 26 else FUNCTION
            self.assertEqual(c.rhythm.led(pad), idle)
            c.rhythm_pad(pad)
            c.pump(40)
            self.assertEqual(c.fm1_value("song_pad"), pad + 1)
            self.assertEqual(c.rhythm.led(pad), HELD)
            c.rhythm_pad(pad, 0)
            c.pump(40)
            self.assertEqual(c.fm1_value("song_pad"), 0)
            self.assertEqual(c.rhythm.led(pad), idle)
        # Shift, 123, left, right, space and delete leave 26 characters.
        self.assertEqual(c.fm1_value("song_cursor"), 26)
        c.rhythm_pad(0)
        c.pump(40)
        c.rhythm_pad(0, 0)
        c.fm1_turn("K2", -1)
        c.fm1_tap("SEL")
        c.rhythm_tap(16)
        c.rhythm_tap(17)
        c.rhythm_tap(26)
        c.pump(120)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("song_draft_hash"), title_hash("QWERTYUIASDFGHJKZXCVBNMLOP1a"))
        self.assertFalse(c.rhythm.notes)
        self.assertFalse(c.rhythm.status()["capture"])
        self.assertFalse(c.card.written)
        for _, direction, msg in c.hub_log[start:]:
            if direction == "R->F":
                self.assertNotIn(msg[0], (0xa5, 0xaa, 0xab, 0xac, 0xfa))
        c.rhythm_press(16)
        c.rhythm_tap(25)
        c.rhythm_press(16, False)
        c.pump(100)
        self.assertFalse(c.rhythm.status()["capture"])
        self.assertNotEqual(c.rhythm.led(0), TEXT)

    def test_live_gate_retires_without_stealing_sequence(self):
        c = self.c
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(120)
        c.rhythm_pad(24)
        c._hub_in([0x9e, 29, 96])
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_gate_29"), 3)
        self.editor()
        self.keyboard()
        self.assertEqual(c.fm1_value("hub_gate_29"), 2)
        self.assertEqual(c.fm1_value("song_cursor"), 0)
        self.assertEqual(c.rhythm.led(24), TEXT)
        c.rhythm_pad(24, 0)
        c.rhythm_pad(G)
        c.pump(150)
        self.assertEqual(c.fm1_value("song_cursor"), 1)
        c.fm1_tap("HOME")
        c.rhythm_tap(25)  # held G prevents premature return to performance
        c.pump(60)
        self.assertEqual(c.rhythm.led(G), HELD)
        c.rhythm_pad(G, 0)
        c.rhythm_tap(25)
        c.pump(80)
        self.assertEqual(c.fm1_value("song_draft_hash"), 0)
        self.assertEqual(c.fm1_value("hub_gate_29"), 2)
        c.rhythm_pad(24)
        c.pump(60)
        self.assertEqual(c.fm1_value("hub_gate_29"), 3)

    def reconnect(self, lift):
        c = self.c
        self.editor()
        self.keyboard()
        c.rhythm_pad(G)
        c.pump(100)
        self.assertEqual(c.fm1_value("song_pad"), G + 1)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(130)
        self.assertEqual(c.fm1_value("song_open"), 0)
        if lift:
            c.rhythm.pad(G, 0)  # no USB delivery during unplug
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1500)
        self.editor()
        self.assertEqual(c.fm1_value("song_grid"), 1)
        self.assertEqual(c.fm1_value("song_pad"), 0)
        if not lift:
            c.rhythm_pad(G, 0)
            c.pump(80)
        self.assertEqual(c.fm1_value("song_cursor"), 0)
        c.rhythm_pad(G)
        c.pump(80)
        self.assertEqual(c.fm1_value("song_cursor"), 1)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("song_draft_hash"), ord("G"))

    def test_release_during_unplug(self):
        self.reconnect(True)

    def test_held_through_unplug(self):
        self.reconnect(False)

    def test_missing_edges_and_project_change(self):
        c = self.c
        self.editor()
        self.keyboard()
        c.rhythm.pad(G)  # lost press must not be replayed by a snapshot
        c.pump(170)
        self.assertEqual(c.fm1_value("song_cursor"), 0)
        c.rhythm_pad(G, 0)
        c.rhythm_pad(G)
        c.pump(60)
        c.rhythm.pad(G, 0)  # lost release must clear the highlight
        c.pump(170)
        self.assertEqual(c.fm1_value("song_pad"), 0)
        self.assertEqual(c.fm1_value("song_cursor"), 1)
        c.rhythm_pad(G)
        c.pump(40)
        c._hub_in([0xcf, 5])
        c.pump(500)
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.editor()
        self.assertEqual(c.fm1_value("song_pad"), 0)
        self.assertEqual(c.fm1_value("song_cursor"), 0)
        self.assertFalse(c.card.written)
