"""Finger Drums through the whole route (#568): a held kit pad in the shipped
Buddy Grid module reaches the real bridge as its kit-map notice (AF 74) and
held-pad mask (AF 72 / AF 71). The bridge names the followed card's sounds and
the held pads for the compiled FM-1 host, which opens its Finger Drums page.
The card is a fixture on a synthetic card (tools/rhythm_card.py) that
the bridge reads over the Rhythm's file SysEx."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
CB_KIT = 11                         # the FM-1's Finger Drums page
KIT_PADS = [20, 21, 22, 23, 28, 29, 30, 31]   # Buddy Grid's default 4 x 2 kit block, Tracks 1-8
# CARD's tracks use Kick, Snare, then Kick again.
NAMES = ["Kick.wav", "Snare.wav"] + ["Kick.wav"] * 6


def names(msg):
    """The eight sound names in a cmd 59 kit map."""
    out, at = [], 6
    for _ in range(8):
        n = msg[at]
        out.append(bytes(msg[at + 1:at + 1 + n]).decode())
        at += 1 + n
    return out


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class FingerDrumsChain(unittest.TestCase):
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

    def sent(self, cmd, since=0):
        return [m for m in self.c.to_fm1[since:] if m[:4] == CB and m[4] == cmd]

    @hub_covered('tests/bench/test_direct_rhythm.py (dock_kit_held)')
    def test_a_held_kit_pad_opens_finger_drums_on_the_fm1(self):
        c = self.c
        since = len(c.to_fm1)
        c.rhythm_pad(KIT_PADS[0])
        c.pump(100)
        # The bridge sent the module's layout, the followed card's names and the held pad.
        layout = self.sent(63, since)
        self.assertTrue(layout, "the bridge sent the kit layout")
        self.assertEqual(layout[-1][7:15], KIT_PADS)
        kit_map = self.sent(59, since)
        self.assertTrue(kit_map, "the bridge sent the kit map")
        self.assertEqual(kit_map[-1][5], 0, "Track 1 is the hit sound")
        self.assertEqual(names(kit_map[-1]), NAMES)
        self.assertIn(CB + [94] + list(b"Linked Kit") + [0xF7], c.to_fm1[since:])
        self.assertEqual(self.sent(61, since)[-1], CB + [61, 0, 1, 0, 0xF7])
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)

        # A second pad held with the first: Track 2 is the hit, both are down.
        c.rhythm_pad(KIT_PADS[1])
        c.pump(100)
        self.assertEqual(self.sent(61, since)[-1], CB + [61, 1, 3, 0, 0xF7])
        # Releasing both clears the mask and leaves the page open.
        c.rhythm_pad(KIT_PADS[0], 0)
        c.rhythm_pad(KIT_PADS[1], 0)
        c.pump(200)
        self.assertEqual(self.sent(61, since)[-1], CB + [61, 1, 0, 0, 0xF7])
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)

        # The Rhythm sounds its own hits: the FM-1 plays nothing, the bridge sends
        # the Rhythm no notes, and nothing is written to its patterns.
        self.assertEqual(c.fm1_value("kit_active"), 0)
        self.assertFalse([m for m in c.to_rhythm if m[0] != 0xF0 and m[0] & 0xF0 in (0x80, 0x90)])
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('tests/bench/test_direct_rhythm.py (dock_kit_held)')
    def test_the_highest_tracks_set_the_masks_second_byte(self):
        # Track 8's bit travels in the module's second mask message (AF 71) and
        # the bridge's second mask byte.
        c = self.c
        since = len(c.to_fm1)
        c.rhythm_pad(KIT_PADS[7])
        c.pump(100)
        self.assertTrue(self.sent(61, since), "the bridge sent the held pads")
        self.assertEqual(self.sent(61, since)[-1], CB + [61, 7, 0, 1, 0xF7])
        c.rhythm_pad(KIT_PADS[7], 0)
        c.pump(200)
        self.assertEqual(self.sent(61, since)[-1], CB + [61, 7, 0, 0, 0xF7])
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)


if __name__ == "__main__":
    unittest.main()
