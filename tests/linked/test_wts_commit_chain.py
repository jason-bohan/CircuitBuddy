"""A WTS take committed to the Rhythm through the whole route (#550): FM-1 keys
recorded by the real bridge, bar 1 staged into the shipped Buddy Grid module with
an SDK restart, and written by the module into native track 7 through the host's
pattern mailbox (tools/rhythm_standin.py records those writes)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok, hub_gap  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

TRACK7 = 6
KEYS = (0, 4, 7)


def steps(row):
    """Bar 1 of a written native row: {step: (MIDI pitch, velocity)} for each step that is
    on. The native step stores MIDI pitch + 12 (grid.c put_note, and its reader)."""
    return {s: (row[5 * s] - 12, row[5 * s + 2]) for s in range(16) if row[5 * s + 1]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class WtsCommitChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    @hub_gap(8)
    def test_a_wts_take_lands_on_native_track_7_only(self):
        c = Chain(self.host, lane_storage())
        self.addCleanup(c.close)
        c.pump(500)
        c.rhythm_tap(8); c.rhythm_tap(1)                     # Sample, then WTS on number 2
        c.pump(400)
        self.assertIn("WTS · play the FM-1 keys. Rhythm button 1 returns to the drum kit.", c.reports)
        self.assertEqual(c.rhythm.status()["safe"], 1)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec: arm
        c.pump(200)
        self.assertEqual(c.reports[-1], "Armed. Press Play on either instrument.")
        c.rhythm_start()
        c.pump(250)
        played = len(c.fm1_midi)
        for key in KEYS:                                     # three notes, half a beat apart
            c.fm1_key(key, 100); c.pump(120); c.fm1_key(key, 0); c.pump(380)
        # The FM-1's own notes, channel 15, as the bridge records them.
        pitches = [m[1] for m in c.fm1_midi[played:] if m[0] == 0x9E and m[2]]
        self.assertEqual(len(pitches), 3)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec again: finish, commit bar 1
        c.pump(3000)

        self.assertEqual(c.reports[-1], "1 bar(s) in the bridge draft. Bar 1 is on track 7. "
                                        "Save the full phrase for an SD archive.")
        self.assertEqual(c.rhythm.restarts, 1, "the bridge staged the take with one restart")
        self.assertEqual(c.rhythm.status()["result"], 2, "the module confirmed the write")
        # One write, to native track 7 only, holding exactly the played notes in order.
        self.assertEqual([t for t, _ in c.rhythm.pattern_writes], [TRACK7])
        row = c.rhythm.pattern_writes[0][1]
        written = steps(row)
        self.assertEqual([p for _, (p, _) in sorted(written.items())], pitches)
        self.assertEqual({v for _, v in written.values()}, {100})
        gaps = [b - a for a, b in zip(sorted(written), sorted(written)[1:])]
        self.assertEqual(gaps, [4, 4], "half a beat apart at 120 bpm: four sixteenths")
        # Steps 17-20 carry the module's own marker, so it can recognise the bar later.
        self.assertEqual([row[5 * s] for s in range(16, 20)], [74, 81, 55, 49])


if __name__ == "__main__":
    unittest.main()
