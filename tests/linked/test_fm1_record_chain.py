"""FM-1 keys recorded into a Rhythm-selected lane, then shown on the Rhythm, in
one run (#544): the FM-1 host's notes reach the real bridge through
midi_out.txt (see fm1_midi_line_buffer.c), the bridge records them into Track 3,
and Go CR moves Buddy Grid to the recorded note.

Fm1RecordHubChain does the same on the test hub with no bridge: the Rhythm's REC arms Track 3's
part in the FM-1 (firmware/hub-parts.h), and SEL on the FM-1 roll restarts Buddy Grid at the note
itself (firmware/hub-layout.h hub_go_cr)."""
import re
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

LIT = (55, 150, 215)
KEY, PITCH = 5, 58   # FM-1 key 5 at the default octave plays MIDI 58 on channel 15


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class Fm1RecordChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    @hub_covered("Fm1RecordHubChain")
    def test_fm1_key_records_into_track3_and_go_cr_shows_it(self):
        c = Chain(self.host, lane_storage())   # Track 3 Bass, an empty phrase
        self.addCleanup(c.close)
        c.pump(400)
        c.rhythm_tap(8); c.rhythm_tap(2); c.rhythm_tap(9)   # Rhythm: Sample, Track 3, Note
        c.rhythm_start()
        c.pump(200)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec: arm, recording at once while playing
        c.pump(300)
        self.assertIn("Track 3 (Bass) · RECORD · overdub · growing take", c.reports)

        c.fm1_key(KEY, 100); c.pump(120); c.fm1_key(KEY, 0)
        c.pump(400)
        # The FM-1's own notes went to the computer and on to the bridge.
        self.assertIn([0x9E, PITCH, 100], c.fm1_midi)
        self.assertIn([0x8E, PITCH, 0], c.fm1_midi)

        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec again: finish the take
        c.pump(400)
        self.assertEqual(c.reports[-1], "Track 3 (Bass) · IDLE · overdub")

        # The FM-1 can step to the recorded note, and Go CR shows it on the Rhythm.
        c.fm1_turn("SELECT", 1)
        c.pump(200)
        selects = [f for f in c.fm1_out if f[4:6] == [90, 2]]
        self.assertTrue(selects, "the FM-1 selected a note on Track 3")
        step = selects[-1][6]
        c.fm1_tap("SEL")
        c.pump(1500)
        jump = next(r for r in reversed(c.reports) if r.startswith("CR grid"))
        shown_step, page, base = map(int, re.match(r"CR grid -> Step (\d+) · Page (\d) · Base (\d+)", jump).groups())
        self.assertEqual((shown_step - 1, base), (step, PITCH - 1))
        status = c.rhythm.status()
        self.assertEqual((status["base"], status["page"], c.rhythm.restarts), (base, page - 1, 1))
        row = base + 3 - PITCH
        self.assertEqual([p for p in range(32) if c.rhythm.led(p) == LIT], [row * 8 + step % 8])
        self.assertEqual(c.rhythm.pattern_writes, [])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class Fm1RecordHubChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def test_fm1_key_records_into_track3_and_go_cr_shows_it(self):
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(200)       # Rhythm: Sample, Track 3
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL"); c.pump(200)   # Bass on the FM-1
        c.rhythm_tap(9); c.pump(200)                         # Note
        c.rhythm_start()
        c.pump(200)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec: recording at once while playing
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3, c.hub_log_text())
        c.fm1_key(KEY, 100); c.pump(120); c.fm1_key(KEY, 0)
        c.pump(400)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec again: finish the take
        c.pump(400)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.fm1_value("hub_part_pitch"), PITCH)
        c.rhythm_stop()
        c.pump(200)
        # The FM-1 steps to the recorded note, and SEL restarts Buddy Grid there.
        c.fm1_turn("SELECT", 1)
        c.pump(200)
        step = c.fm1_value("cb_roll_selected")
        self.assertLess(step, 16, "the FM-1 selected a note on Track 3")
        c.fm1_tap("SEL")
        c.pump(2500)
        status = c.rhythm.status()
        base = PITCH - 1
        self.assertEqual((status["base"], status["page"], c.rhythm.restarts), (base, step // 8, 1), c.hub_log_text())
        row = base + 3 - PITCH
        self.assertEqual([p for p in range(32) if c.rhythm.led(p) == LIT], [row * 8 + step % 8])
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
