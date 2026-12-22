"""View Lock through the whole route (#616, docs/SEQUENCER_GESTURES.md). Track 3
Bass has a two-bar phrase and the Rhythm is playing. Holding a bar-1 note in the
shipped Buddy Grid module's Note grid and tapping Patterns sends View Lock
(AD 6B 01). The real bridge pins the compiled FM-1's roll (AD 6B 1) and keeps
showing bar 1 while playback crosses into bar 2. A second Patterns tap unpins
it, and the roll follows playback into bar 2 again. Nothing is written to the
Rhythm patterns.

ViewLockHubChain runs the same check on the test hub with no bridge: the FM-1 keeps Track 3's
part (firmware/hub-parts.h), grown to two bars by a recorded pass, and pins its own roll."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
SLOTS = "CircuitBuddy.Slots.7.5"
SAMPLE, PATTERNS = 8, 13                  # Rhythm buttons
C4_PAD = 24                               # step 1, C4
BAR_MS = 2016                             # one bar at the rig's 120 bpm (96 clocks of 21 ms)


def two_bar_storage():
    seed = lane_storage({0: {"pitch": 60, "velocity": 96, "gate": 5},
                         16: {"pitch": 62, "velocity": 96, "gate": 5}})
    slots = json.loads(seed[SLOTS])
    slots[2]["phrase"]["bars"] = 2
    seed[SLOTS] = json.dumps(slots)
    return seed


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class ViewLockChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = c = Chain(self.host, two_bar_storage())
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_press(SAMPLE)
        c.pump(30)
        c.rhythm_tap(2)                    # number 3: Track 3's Note grid
        c.rhythm_press(SAMPLE, False)
        c.pump(300)

    def shown(self, since=0):
        """The bars the bridge showed on the FM-1 roll (SysEx 57) since a point."""
        return {m[7] for m in self.c.to_fm1[since:] if m[:5] == CB + [57]}

    def pinned(self):
        flags = [m[2] for m in self.c.to_fm1 if m[:2] == [0xAD, 107]]
        return flags[-1] if flags else None

    @hub_covered("ViewLockHubChain")
    def test_patterns_while_holding_a_note_pins_the_bar_until_tapped_again(self):
        c = self.c
        sent, forward = [], c.to_bridge

        def watch(port, data):
            if port == "rhythm" and list(data[:2]) == [0xAD, 107]:
                sent.append(list(data))
            forward(port, data)
        c.to_bridge = watch

        c.rhythm_start()
        c.pump(300)
        c.rhythm_pad(C4_PAD)
        c.pump(100)
        c.rhythm_tap(PATTERNS)
        c.pump(100)
        c.rhythm_pad(C4_PAD, 0)
        self.assertEqual(sent, [[0xAD, 107, 1]], "the module's View Lock")
        self.assertEqual(self.pinned(), 1, "the bridge pins the FM-1 roll")

        since = len(c.to_fm1)
        c.pump(BAR_MS + 500)               # playback crosses into bar 2
        self.assertEqual(self.shown(since) - {0}, set(), "the FM-1 keeps showing bar 1")
        self.assertEqual(self.pinned(), 1)

        c.rhythm_tap(PATTERNS)             # View Lock off: follow playback again
        since = len(c.to_fm1)
        c.pump(2 * BAR_MS)
        self.assertEqual(sent[-1], [0xAD, 107, 0])
        self.assertEqual(self.pinned(), 0)
        self.assertIn(1, self.shown(since), "the roll follows playback into bar 2")
        c.rhythm_stop()
        c.pump(100)
        self.assertEqual(c.rhythm.pattern_writes, [])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class ViewLockHubChain(unittest.TestCase):
    """The same on the test hub: the FM-1 pins its own roll (hub_part_view_bar)."""
    REC, NOTE = 16, 9

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)
        c.pump(200)
        c.fm1_turn("SELECT", 2)            # Bass on the FM-1's engine picker
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(200)
        c.rhythm_tap(self.NOTE)            # Track 3's Note grid: C4 on step 1
        c.pump(200)
        c.rhythm_pad(C4_PAD)
        c.pump(60)
        c.rhythm_pad(C4_PAD, 0)
        c.pump(200)
        # A recorded pass with a key in it grows the part to two bars at the loop's end.
        c.rhythm_start()
        c.pump(200)
        self.rhythm_rec()
        c.fm1_key(5, 100)
        c.pump(120)
        c.fm1_key(5, 0)
        c.pump(BAR_MS)
        self.rhythm_rec()
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_bars"), 2, c.hub_log_text())

    def rhythm_rec(self):
        c = self.c
        c.rhythm_press(self.REC)
        c.rhythm_press(self.REC, False)
        c.pump(100)

    def bars_shown(self, ms):
        """The bars the FM-1's roll showed while ms of playback passed."""
        seen = set()
        for _ in range(ms // 200):
            self.c.pump(200)
            seen.add(self.c.fm1_value("hub_part_view_bar"))
        return seen

    def test_patterns_while_holding_a_note_pins_the_bar_until_tapped_again(self):
        c = self.c
        c.rhythm_start()
        c.pump(300)
        c.rhythm_pad(C4_PAD)
        c.pump(100)
        c.rhythm_tap(PATTERNS)
        c.pump(100)
        c.rhythm_pad(C4_PAD, 0)
        self.assertEqual(self.bars_shown(BAR_MS + 600), {0}, "the FM-1 keeps showing bar 1")
        c.rhythm_tap(PATTERNS)             # View Lock off: follow playback again
        self.assertIn(1, self.bars_shown(2 * BAR_MS), "the roll follows playback into bar 2")
        c.rhythm_stop()
        c.pump(100)
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
