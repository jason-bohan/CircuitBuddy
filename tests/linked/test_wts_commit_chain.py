"""A WTS take committed to the Rhythm through the whole route (#550): FM-1 keys
recorded by the real bridge, bar 1 staged into the shipped Buddy Grid module with
an SDK restart, and written by the module into native track 7 through the host's
pattern mailbox (tools/rhythm_standin.py records those writes).

WtsCommitHubChain does the same on the test hub with no bridge: the FM-1 records Track 2's
part itself (firmware/hub-parts.h) and, when the pass ends, stages bar 1 into Buddy Grid
the same way (firmware/hub-layout.h hub_wts_commit)."""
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

    @hub_covered('test_wts_commit_chain.WtsCommitHubChain')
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


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class WtsCommitHubChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def test_the_rhythms_rec_records_the_take_too(self):
        # As in WtsCommitChain: the Rhythm's REC arms Track 2's WTS (Buddy Grid's AF 118 1), Play
        # starts the pass, and REC again (AF 118 2) ends it and puts bar 1 on track 7.
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(8); c.rhythm_tap(1); c.pump(3000)       # Sample, then WTS on number 2
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec: arm
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1, c.hub_log_text())
        c.rhythm_start()
        c.pump(250)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3, "recording with the clock")
        for key in KEYS:
            c.fm1_key(key, 100); c.pump(120); c.fm1_key(key, 0); c.pump(380)
        c.rhythm_press(16); c.rhythm_press(16, False)        # Rec again: finish, commit bar 1
        c.pump(3000)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text())
        self.assertEqual([t for t, _ in c.rhythm.pattern_writes], [TRACK7])
        written = steps(c.rhythm.pattern_writes[0][1])
        self.assertEqual([p for _, (p, _) in sorted(written.items())], [53 + key for key in KEYS])

    def test_stop_ends_a_rhythm_rec_pass_once(self):
        # Stop ends the pass (and Buddy Grid then sends AF 118 2): one commit, not two.
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(8); c.rhythm_tap(1); c.pump(3000)
        c.rhythm_press(16); c.rhythm_press(16, False); c.pump(200)
        c.rhythm_start(); c.pump(250)
        c.fm1_key(0, 100); c.pump(120); c.fm1_key(0, 0); c.pump(380)
        c.rhythm_stop()
        c.pump(3000)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text())
        self.assertEqual([t for t, _ in c.rhythm.pattern_writes], [TRACK7])

    def record(self, c):
        """One FM-1 REC pass on Track 2's WTS, three keys half a beat apart; their pitches.
        (On the hub the FM-1 records its own keys: no USB notes go out to watch.)"""
        c.fm1_tap("REC"); c.pump(200)                        # arm
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.rhythm_start()
        c.pump(250)
        for key in KEYS:
            c.fm1_key(key, 100); c.pump(120); c.fm1_key(key, 0); c.pump(380)
        c.fm1_tap("REC")                                     # finish: bar 1 goes to track 7
        c.pump(3000)
        return [53 + key for key in KEYS]               # FM-1 key 0 is F3 at the default octave

    def test_a_wts_take_lands_on_native_track_7_only(self):
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(8); c.rhythm_tap(1); c.pump(3000)       # Sample, then WTS on number 2
        self.assertEqual(c.rhythm.status()["safe"], 1)
        pitches = self.record(c)

        self.assertEqual(c.fm1_value("hub_part_notes"), 3, "the FM-1 keeps the part")
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text())
        self.assertEqual(c.rhythm.status()["result"], 2, "the module confirmed the write")
        self.assertEqual([t for t, _ in c.rhythm.pattern_writes], [TRACK7])
        row = c.rhythm.pattern_writes[0][1]
        written = steps(row)
        self.assertEqual([p for _, (p, _) in sorted(written.items())], pitches)
        self.assertEqual({v for _, v in written.values()}, {100})
        gaps = [b - a for a, b in zip(sorted(written), sorted(written)[1:])]
        self.assertEqual(gaps, [4, 4], "half a beat apart at 120 bpm: four sixteenths")
        self.assertEqual([row[5 * s] for s in range(16, 20)], [74, 81, 55, 49])

        # Holding REC undoes the pass, and the empty bar 1 goes back on track 7 too.
        c.rhythm_stop(); c.pump(200)
        c.fm1_buttons("REC"); c.pump(1200); c.fm1_buttons()  # held REC
        c.pump(3000)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertEqual(c.rhythm.restarts, 2, c.hub_log_text())
        self.assertEqual([t for t, _ in c.rhythm.pattern_writes], [TRACK7, TRACK7])
        self.assertEqual(steps(c.rhythm.pattern_writes[1][1]), {})


if __name__ == "__main__":
    unittest.main()
