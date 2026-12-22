"""Double-tap Stop MIDI panic through the whole route (#602, bench row 1.20c,
docs/FM1_PANEL_CONTROLS.md). Two Rhythm Play/Stop taps close together make the
shipped Buddy Grid module send CC 123. The real bridge reports the panic and
sends All Notes Off to the FM-1, and the compiled FM-1 silences a held chord.
Two taps far apart are ordinary transport taps and silence nothing. With Buddy
Grid's 303 keyboard sounding on Track 8, the panic also releases the 303 note."""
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

SLOTS = "CircuitBuddy.Slots.7.5"
SAMPLE, VELOCITY, PLAY = 8, 10, 17       # Rhythm buttons
CHORD = 5                                 # engine kind
KEY = 5                                   # an FM-1 key
LOW_C, C1 = 24, 36                        # the 303 keyboard's lower C
PANIC = "MIDI Panic: All notes off."


def chord_storage():
    seed = lane_storage()
    slots = json.loads(seed[SLOTS])
    slots[2] = {"type": CHORD, "phrase": slots[2]["phrase"]}      # Track 3 Chord
    seed[SLOTS] = json.dumps(slots)
    return seed


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class PanicChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, chord_storage(), track8_module="303")
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def taps(self, gap_ms):
        c = self.c
        c.rhythm_tap(PLAY)
        c.pump(gap_ms)
        c.rhythm_tap(PLAY)
        c.pump(300)

    def all_notes_off(self, since):
        return {m[0] & 15 for m in self.c.to_fm1[since:] if len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 123}

    @hub_covered('test_hub_controls_chain.HubPanicChain')
    def test_double_tap_stop_silences_a_held_fm1_chord(self):
        c = self.c
        c.rhythm_press(SAMPLE)
        c.pump(30)
        c.rhythm_tap(2)                   # number 3: Track 3 Chord
        c.rhythm_press(SAMPLE, False)
        c.pump(300)
        self.assertEqual(c.reports[-1], "Track 3 · Chord")
        c.fm1_key(KEY, 100)
        c.pump(200)
        self.assertEqual(c.fm1_value("chord_voices"), 3, "a held three-note chord")

        # Two taps far apart: transport taps, nothing silenced.
        reports, since = len(c.reports), len(c.to_fm1)
        self.taps(800)
        self.assertNotIn(PANIC, c.reports[reports:])
        self.assertEqual(self.all_notes_off(since), set())
        self.assertEqual(c.fm1_value("chord_voices"), 3)

        # Two taps close together: panic.
        since = len(c.to_fm1)
        self.taps(100)
        self.assertIn(PANIC, c.reports[reports:])
        self.assertEqual(self.all_notes_off(since), set(range(16)), "All Notes Off on every channel")
        self.assertEqual(c.fm1_value("chord_voices"), 0, "the FM-1 silenced the chord")
        c.fm1_key(KEY, 0)
        c.pump(100)
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('test_hub_controls_chain.HubPanicChain')
    def test_the_panic_also_releases_the_303(self):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.pump(100)
        c.rhythm_tap(VELOCITY)            # the 303 keyboard
        c.pump(200)
        notes = len(c.rhythm.notes)
        c.rhythm_pad(LOW_C, 100)
        c.pump(100)
        self.assertEqual(c.rhythm.notes[notes:], [(7, C1, 100)])
        self.taps(100)
        self.assertIn(PANIC, c.reports)
        self.assertEqual(c.rhythm.notes[-1], (7, C1, 0), "the 303 note released")
        released = len(c.rhythm.notes)
        c.rhythm_pad(LOW_C, 0)
        c.pump(100)
        self.assertEqual(c.rhythm.notes[released:], [], "no second release when the pad lifts")


if __name__ == "__main__":
    unittest.main()
