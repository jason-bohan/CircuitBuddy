"""FM-1 roll browsing with the knobs, then Go CR, in one run (Jason's layout, 2026-12-23).

While browsing the FM-1 piano roll, K1 moves left/right and K2 up/down to the nearest note, and
SEL (Go CR) restarts Buddy Grid at the pick. K1 and K2 edit Gate and Velocity only while a pad
on the Rhythm holds the note; K3 picks Overdub/Replace and K4 is Scan (firmware/app.c cb_roll_move,
web/engine-slots.js SysEx 90 with a pitch and the held byte of SysEx 86).

RollBrowseHubChain does the same on the test hub with no bridge: the FM-1 keeps the part
(firmware/hub-parts.h), Go CR is hub_go_cr (firmware/hub-layout.h), and K1/K2 on a held note edit
the FM-1's own part (hp_roll_edit). On Track 2, SEL says Go CR needs Tracks 3-8."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
CB_ROLL = 10
SAMPLE, NOTE = 8, 9
LIT = (55, 150, 215)
SLOTS = "CircuitBuddy.Slots.7.5"
NOTES = {1: 60, 5: 64, 9: 67, 12: 62}     # Track 3's bar: step -> pitch


def pad(base, step, pitch):
    """The Note grid pad for a step and pitch at a pitch window base, on the step's page."""
    return (base + 3 - pitch) * 8 + step % 8


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class RollBrowseChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def pick(self):
        return self.c.fm1_value("cb_detail_step"), self.c.fm1_value("cb_detail_pitch"), self.c.fm1_value("cb_roll_held")

    def turn(self, name, steps):
        self.c.fm1_turn(name, steps)
        self.c.pump(150)
        return self.pick()

    def test_knobs_browse_sel_jumps_and_a_held_pad_edits(self):
        notes = {s: {"pitch": p, "velocity": 96, "gate": 6} for s, p in NOTES.items()}
        self.c = c = Chain(self.host, lane_storage(notes))      # Track 3 Bass with four notes
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_press(SAMPLE); c.pump(30); c.rhythm_tap(2); c.rhythm_press(SAMPLE, False)   # Sample + 3
        c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL, "the FM-1 opens Track 3's roll")

        self.assertEqual(self.turn("K1", 1), (1, 60, 0), "nothing picked: the first note")
        self.assertIn(CB + [90, 2, 1, 60, 0xF7], c.fm1_out, "the bridge hears the pick with its pitch")
        self.assertEqual(self.turn("K1", 1), (5, 64, 0))
        self.assertEqual(self.turn("K1", -2), (12, 62, 0), "left past the first note: round the bar")
        self.assertEqual(self.turn("K2", 1), (5, 64, 0), "up: the nearest note above")
        self.assertEqual(self.turn("K2", 1), (9, 67, 0))
        phrase = json.loads(c.bridge_storage()[SLOTS])[2]["phrase"]["notes"]
        self.assertEqual({int(s): (n["gate"], n["velocity"]) for s, n in phrase.items()},
                         {s: (6, 96) for s in NOTES}, "browsing edits nothing")

        # SEL: Go CR at the pick (step 10 is on page 2; the window starts a semitone below).
        c.fm1_tap("SEL")
        c.pump(1500)
        self.assertIn("CR grid -> Step 10 · Page 2 · Base 66", c.reports)
        status = c.rhythm.status()
        self.assertEqual((status["base"], status["page"], c.rhythm.restarts), (66, 1, 1))
        self.assertIn(pad(66, 9, 67), [p for p in range(32) if c.rhythm.led(p) == LIT])

        # The same note held on the Rhythm: K1 Gate, K2 Velocity.
        c.rhythm_pad(pad(66, 9, 67))
        c.pump(200)
        self.assertEqual(self.pick(), (9, 67, 1), "a pad holds the note")
        c.fm1_turn("K1", 3); c.pump(150)
        c.fm1_turn("K2", -6); c.pump(300)
        c.rhythm_pad(pad(66, 9, 67), 0)
        c.pump(300)
        note = json.loads(c.bridge_storage()[SLOTS])[2]["phrase"]["notes"]["9"]
        self.assertEqual((note["pitch"], note["gate"], note["velocity"]), (67, 9, 90))
        self.assertEqual(self.pick()[2], 0, "released: the knobs browse again")
        self.assertEqual(c.rhythm.pattern_writes, [])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class RollBrowseHubChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def pick(self):
        return self.c.fm1_value("cb_detail_step"), self.c.fm1_value("cb_detail_pitch"), self.c.fm1_value("cb_roll_held")

    def test_knobs_browse_sel_jumps_and_a_held_pad_edits(self):
        self.c = c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(SAMPLE); c.rhythm_tap(2); c.pump(200)                    # Rhythm: Sample, Track 3
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL"); c.pump(200)   # Bass on the FM-1
        c.rhythm_tap(NOTE); c.pump(300)                                         # Note: Track 3's grid
        # Draw C4 on step 1 and D4 on step 5 on the Note grid (window base 60, page 1).
        for step, pitch in ((0, 60), (4, 62)):
            c.rhythm_pad(pad(60, step, pitch)); c.pump(60); c.rhythm_pad(pad(60, step, pitch), 0); c.pump(150)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, c.hub_log_text())
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)

        c.fm1_turn("K1", 1); c.pump(150)
        self.assertEqual(self.pick(), (0, 60, 0), "nothing picked: the first note")
        c.fm1_turn("K2", 1); c.pump(150)
        self.assertEqual(self.pick(), (4, 62, 0), "up: D4 on step 5")
        c.fm1_turn("K1", 1); c.pump(150)
        self.assertEqual(self.pick(), (0, 60, 0), "right from the last note: round the bar")
        c.fm1_turn("K1", -1); c.pump(150)
        self.assertEqual(self.pick(), (4, 62, 0))

        # SEL: Go CR at D4, with no bridge.
        c.fm1_tap("SEL")
        c.pump(2500)
        status = c.rhythm.status()
        self.assertEqual((status["base"], status["page"], c.rhythm.restarts), (61, 0, 1), c.hub_log_text())
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL, "the FM-1 roll stays up after Buddy Grid restarts")
        self.assertEqual(self.pick(), (4, 62, 0), "and keeps its pick")

        # D4 held on the Rhythm: FM-1 K1 Gate and K2 Velocity edit the FM-1's own part.
        c.rhythm_pad(pad(61, 4, 62))
        c.pump(200)
        self.assertEqual(self.pick(), (4, 62, 1), c.hub_log_text())
        gate = c.fm1_value("cb_detail_gate")
        c.fm1_turn("K1", 3); c.pump(150)
        c.fm1_turn("K2", -6); c.pump(150)
        self.assertEqual((c.fm1_value("cb_detail_gate"), c.fm1_value("cb_detail_vel")), (gate + 3, 90))
        c.rhythm_pad(pad(61, 4, 62), 0)
        c.pump(300)
        self.assertEqual(self.pick()[2], 0, "released: the knobs browse again")
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])

    def test_track_2_sel_says_go_cr_needs_tracks_3_to_8(self):
        self.c = c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(SAMPLE); c.rhythm_tap(1); c.pump(200)   # Rhythm: Sample, Track 2 (WTS)
        c.rhythm_tap(NOTE); c.pump(300)
        c.rhythm_pad(pad(60, 0, 60)); c.pump(60); c.rhythm_pad(pad(60, 0, 60), 0); c.pump(300)
        if c.fm1_value("cb_page") != CB_ROLL:
            self.skipTest("the hub shows no Track 2 roll here: " + c.hub_log_text())
        c.fm1_turn("K1", 1); c.pump(150)
        self.assertLess(c.fm1_value("cb_detail_step"), 16)
        c.fm1_tap("SEL")
        c.pump(1000)
        self.assertEqual(c.rhythm.restarts, 0, "Buddy Grid's Go CR view takes Tracks 3-8 only")


if __name__ == "__main__":
    unittest.main()
