"""Cueing a section through the whole route (#575, contract row BDY-05): while
the Rhythm plays, hold Patterns in the shipped Buddy Grid module and tap pad 2
(Fill). The module's cue (AF 120) reaches the real bridge's launcher, which the
bridge built at Start over the assigned synth tracks, and the compiled FM-1
shows the amber CUE band until the bar line. Tapping the cued pad again cancels
before the bar line; Stop drops a waiting cue; a plain Patterns tap cues nothing.

The rack here holds Bass on Track 3 with no Fill pattern, so at the bar line the
launcher skips Fill and Verse stays live, as docs/SEQUENCER_GESTURES.md
(Limits) describes; the module's pads still show Fill as live."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
PATTERNS = 13                               # Rhythm button
VERSE, FILL = 0, 1                          # pads 1 and 2
BAR = 96                                    # the chain's clock positions per bar
CUE = "Live: Verse / Next: Fill (waiting: Engine 3)"


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class SectionCueChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, lane_storage({0: {"pitch": 40, "velocity": 100, "gate": 4}}), card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_start()
        self.c.pump(200)
        self.cues = []                       # the module's AF 120 values, as the bridge got them
        send = self.c.to_bridge

        def watch(port, data):
            if port == "rhythm" and list(data[:2]) == [0xAF, 120]:
                self.cues.append(data[2])
            send(port, data)
        self.c.to_bridge = watch

    def bands(self, since=0):
        """The bridge's FM-1 bands (cmd 108, kind 0 CUE / 1 LIVE) as (kind, text)."""
        return [(m[5], bytes(m[6:-1]).decode()) for m in self.c.to_fm1[since:]
                if m[:5] == CB + [108] and m[5] in (0, 1)]

    def tap_pad_with_patterns_held(self, pad, release=True):
        c = self.c
        c.rhythm_press(PATTERNS)
        c.pump(40)
        c.rhythm_pad(pad)
        c.pump(40)
        c.rhythm_pad(pad, 0)
        if release:
            c.rhythm_press(PATTERNS, False)
        c.pump(40)

    def to_next_bar(self):
        c = self.c
        start = c.pos
        while c.pos >= start:
            c.pump(20)
        c.pump(100)

    def test_a_fill_cue_waits_for_the_bar_line(self):
        c = self.c
        self.assertLess(c.pos, BAR // 2, "cue early in the bar")
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL, release=False)
        self.assertEqual(self.cues, [2])
        self.assertEqual(self.bands(since), [(0, CUE)])
        self.assertEqual(c.fm1_value("cb_band"), 1, "the amber CUE band is up")
        # While Patterns is held, Verse is solid white and Fill shows the pending cue in green.
        r, g, b = c.rhythm.led(VERSE)
        self.assertTrue(r > 150 and g > 150 and b > 150, (r, g, b))
        r, g, b = c.rhythm.led(FILL)
        self.assertTrue(g > r and g > b, (r, g, b))
        c.rhythm_press(PATTERNS, False)
        c.pump(100)
        self.assertEqual(self.bands(since), [(0, CUE)], "nothing lands before the bar line")

        # The bar line: Track 3 has no Fill, so the launcher skips it and Verse stays live.
        self.to_next_bar()
        self.assertEqual(self.bands(since)[1:], [(1, "Skipped Fill - Live: Verse")])
        self.assertEqual(c.fm1_value("cb_band"), 2, "the mint LIVE band shows the result")
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertTrue(c.rhythm.status()["running"], "the transport keeps running")

    def test_tapping_the_cued_pad_again_cancels_before_the_bar_line(self):
        c = self.c
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 0])
        self.assertEqual(self.bands(since), [(0, CUE), (1, "Cancelled - Live: Verse")])
        self.to_next_bar()
        self.assertEqual(len(self.bands(since)), 2, "nothing lands at the bar line")

    def test_stop_drops_a_waiting_cue_and_a_plain_patterns_tap_cues_nothing(self):
        c = self.c
        c.rhythm_tap(PATTERNS)
        c.pump(100)
        self.assertEqual(self.cues, [], "a plain tap toggles View Lock, not a cue")
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(self.cues, [2])
        self.assertEqual(self.bands(since)[0], (0, CUE))
        self.assertEqual(self.bands(since)[-1], (1, "Cancelled - Live: Verse"))
        # Start again: the pads show Verse live, and a new cue works.
        c.rhythm_start()
        c.pump(200)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 2])


if __name__ == "__main__":
    unittest.main()
