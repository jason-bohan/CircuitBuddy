"""Two kit facts the shipped Buddy Grid module tells the bridge, through the whole
route.

Kit bar count (#657, AF 110): with the drum kit open (Sample + 1) and the native
patterns read, the module sends 1, or 2 when any native track runs past step 16. The real bridge puts
that bar count on the drum lane of the rack it sends the compiled FM-1
(SysEx 87).

Drum replace mode (#657, AF 115): in drum Sample view, holding Rec and tapping
8 sets Replace in the module (2), and Rec + 7 sets Overdub (1). The module's
kit state (AF 112) follows, and the bridge passes the Replace bit to the FM-1
(SysEx 62). Unlike Replace from the FM-1's knob 1, this needs no module
restart. Nothing is written to the Rhythm patterns."""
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
SAMPLE, REC = 8, 16                     # Rhythm buttons
OVERDUB_KEY, REPLACE_KEY = 6, 7         # numbers 7 and 8
REPLACE = 4                             # the Replace bit in the module's capture and the FM-1 kit flags
FOLLOW = {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})}


class KitChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def chain(self, ends=None):
        """A chain whose native patterns end at the given steps ({track: 31} is two bars)."""
        c = Chain(self.host, FOLLOW, card=CARD)
        self.addCleanup(c.close)
        c.rhythm.ends = ends or {}
        self.words = []
        send = c.to_bridge

        def to_bridge(port, msg):
            if port == "rhythm" and msg[:1] == [0xAF]:
                self.words.append(msg)
            send(port, msg)
        c.to_bridge = to_bridge
        return c

    def kit_words(self, cc):
        return [m[2] for m in self.words if m[1] == cc]

    def frames(self, c, cmd, since=0):
        return [m for m in c.to_fm1[since:] if m[:5] == CB + [cmd]]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class KitBarCountChain(KitChain):
    def bars_after_start(self, ends):
        c = self.chain(ends)
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                     # number 1: the drum kit
        for _ in range(60):                 # the module sends it once every track's pattern is read
            c.pump(100)
            if self.kit_words(110):
                break
        c.pump(200)
        rack = self.frames(c, 87)
        self.assertTrue(rack, "the bridge sent the FM-1 its rack")
        self.assertEqual(c.rhythm.pattern_writes, [])
        return self.kit_words(110), rack[-1][5:8]

    @hub_covered('test_hub_controls_chain.HubKitChain')
    def test_one_bar_patterns(self):
        sent, drum_lane = self.bars_after_start({})
        self.assertEqual(sent[-1:], [1])
        self.assertEqual(drum_lane, [1, 1, 2], "drum lane: one bar, focused")

    @hub_covered('test_hub_controls_chain.HubKitChain')
    def test_a_native_track_past_step_16_makes_two_bars(self):
        sent, drum_lane = self.bars_after_start({2: 31})     # Track 3 runs steps 1-32
        self.assertEqual(sent[-1:], [2])
        self.assertEqual(drum_lane, [1, 2, 2], "the FM-1's rack shows a two-bar kit")


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class DrumReplaceModeChain(KitChain):
    def setUp(self):
        c = self.c = self.chain()
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                     # number 1: the drum kit
        c.pump(300)

    def rec_and(self, key):
        c = self.c
        self.words.clear()
        since = len(c.to_fm1)
        c.rhythm_press(REC)
        c.pump(30)
        c.rhythm_tap(key)
        c.rhythm_press(REC, False)
        c.pump(300)
        return [f[5] for f in self.frames(c, 62, since)]

    @hub_covered('test_hub_controls_chain.HubKitChain')
    def test_rec_and_8_chooses_replace_and_rec_and_7_overdub(self):
        c = self.c
        restarts = c.rhythm.restarts
        flags = self.rec_and(REPLACE_KEY)
        self.assertEqual(self.kit_words(115), [2], "the module sends Replace")
        self.assertTrue(c.rhythm.status()["capture"] & REPLACE, "the module records in Replace")
        self.assertEqual(self.kit_words(112)[-1:], [16 + REPLACE], "kit state with the Replace bit")
        self.assertEqual(flags[-1:], [REPLACE], "the FM-1 kit page reads Replace")
        self.assertFalse(c.rhythm.status()["capture"] & 1, "choosing a mode does not arm Rec")

        flags = self.rec_and(OVERDUB_KEY)
        self.assertEqual(self.kit_words(115), [1], "the module sends Overdub")
        self.assertFalse(c.rhythm.status()["capture"] & REPLACE)
        self.assertEqual(flags[-1:], [0], "the FM-1 kit page reads Overdub")
        self.assertEqual(c.rhythm.restarts, restarts, "no module restart, unlike Replace from the FM-1")
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
