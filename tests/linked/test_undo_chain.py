"""Undo the last take through the whole route (#606, docs/FM1_PANEL_CONTROLS.md
"Undo the last take"). An FM-1 key is recorded into Track 3 Bass from the
Rhythm's Rec while the Rhythm plays. Holding FM-1 REC sends the undo request
(AF 75 06). The real bridge shows it pending on the FM-1's cue band, removes the
take at the next bar, shows the result and stores the empty phrase. A second
hold has nothing to undo. While a pass is armed, a hold finishes it instead and
keeps the take. Nothing restarts or writes the Rhythm patterns.

UndoHubChain runs both checks on the test hub with no bridge (#744): Bass is picked on the
FM-1, the Rhythm's REC (AF 109) arms Track 3's part in the FM-1 (firmware/hub-parts.h), and a
held FM-1 REC undoes the take at the next bar line, as the bridge does (at once when stopped)."""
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
SAMPLE, NOTE, REC = 8, 9, 16             # Rhythm buttons
KEY, PITCH = 5, 58                       # FM-1 key 5 at the default octave
BAND = 108                               # bridge → FM-1 text band: kind 0 pending, 1 result


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class UndoChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def notes(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]["phrase"]["notes"]

    def setUp(self):
        self.c = c = Chain(self.host, lane_storage())      # Track 3 Bass, an empty phrase
        self.addCleanup(c.close)
        c.pump(400)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)
        c.rhythm_tap(NOTE)                  # Track 3's Note view
        c.rhythm_start()
        c.pump(200)
        c.rhythm_press(REC)
        c.rhythm_press(REC, False)          # arm: recording at once while playing
        c.pump(300)
        c.fm1_key(KEY, 100)
        c.pump(120)
        c.fm1_key(KEY, 0)
        c.pump(400)
        c.rhythm_press(REC)
        c.rhythm_press(REC, False)          # finish the take
        c.pump(400)
        self.assertEqual(c.reports[-1], "Track 3 (Bass) · IDLE · overdub")
        recorded = self.notes()
        self.assertEqual([n["pitch"] for n in recorded.values()], [PITCH])

    def hold_rec(self, ms):
        c = self.c
        c.fm1_buttons("REC")
        c.pump(ms)
        c.fm1_buttons()
        c.pump(300)

    def bands(self, since):
        return [m[5] for m in self.c.to_fm1[since:] if m[:5] == CB + [BAND]]

    @hub_covered("UndoHubChain")
    def test_holding_fm1_rec_undoes_the_take_at_the_next_bar(self):
        c = self.c
        reports, since = len(c.reports), len(c.to_fm1)
        self.hold_rec(800)
        c.pump(2500)                        # past the next bar line
        self.assertEqual(c.reports[reports:], ["Undo at next bar - Engine 3", "Undid last take - Engine 3"])
        self.assertEqual(self.bands(since), [0, 1], "pending, then the result, on the FM-1")
        self.assertEqual(self.notes(), {}, "the take is gone from the stored phrase")

        # One level only: a second hold has nothing to undo.
        reports = len(c.reports)
        self.hold_rec(800)
        c.pump(2500)
        self.assertIn("Nothing to undo", " ".join(c.reports[reports:]))
        self.assertEqual(self.notes(), {})
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered("UndoHubChain")
    def test_a_hold_while_armed_finishes_the_pass_and_keeps_the_take(self):
        c = self.c
        c.rhythm_press(REC)
        c.rhythm_press(REC, False)          # arm a new pass
        c.pump(300)
        self.assertEqual(c.reports[-1], "Track 3 (Bass) · RECORD · overdub · growing take")
        reports = len(c.reports)
        self.hold_rec(800)
        c.pump(2500)
        self.assertEqual(c.reports[reports:], ["Track 3 (Bass) · IDLE · overdub"], "finished, not undone")
        self.assertEqual([n["pitch"] for n in self.notes().values()], [PITCH])
        self.assertEqual(c.rhythm.pattern_writes, [])

@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class UndoHubChain(unittest.TestCase):
    """The same on the test hub: the FM-1 keeps the part, so the checks read the FM-1."""
    IDLE, ARMED, RECORDING = 4, 1, 3      # hub_part_rec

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
        c.fm1_turn("SELECT", 2)             # Bass on the FM-1's engine picker
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(200)
        c.rhythm_tap(NOTE)
        c.pump(200)
        c.rhythm_start()
        c.pump(200)
        self.rhythm_rec()
        self.assertEqual(c.fm1_value("hub_part_rec"), self.RECORDING, c.hub_log_text())
        c.fm1_key(KEY, 100)
        c.pump(120)
        c.fm1_key(KEY, 0)
        c.pump(400)
        self.rhythm_rec()                   # finish the take
        self.assertEqual(c.fm1_value("hub_part_rec"), self.IDLE)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), PITCH)

    def rhythm_rec(self):
        c = self.c
        c.rhythm_press(REC)
        c.rhythm_press(REC, False)
        c.pump(300)

    def hold_rec(self, ms):
        c = self.c
        c.fm1_buttons("REC")
        c.pump(ms)
        c.fm1_buttons()
        c.pump(300)

    def test_holding_fm1_rec_undoes_the_take_at_the_next_bar(self):
        c = self.c
        queued, seen = False, []
        c.fm1_buttons("REC")
        for i in range(190):                # held 0.8 s, then up to 3 s more, past the next bar line
            if i == 40:
                c.fm1_buttons()
            c.pump(20)
            seen.append((c.fm1_value("hub_part_undo_at"), c.fm1_value("hub_part_notes")))
            if seen[-1][1] == 0 and i >= 40:
                break
            queued |= seen[-1] == (2, 1)    # queued for Track 3, the take still there
        self.assertTrue(queued, f"the undo waited for the bar line: {sorted(set(seen))}")
        self.assertEqual(c.fm1_value("hub_part_notes"), 0, "the take is gone")
        pulse = c.rhythm.status()["pulse"]
        self.assertTrue(pulse < 8 or pulse > 90, f"landed on the bar line (Rhythm pulse {pulse})")
        self.hold_rec(800)                  # one level only: nothing more to undo
        c.pump(2500)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertEqual(c.fm1_value("hub_part_undo_at"), 0)
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_stopped_the_undo_lands_at_once(self):
        c = self.c
        c.rhythm_stop()
        c.pump(300)
        self.hold_rec(800)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertEqual(c.fm1_value("hub_part_undo_at"), 0)

    def test_rec_play_waits_for_the_first_key(self):
        # REC + PLAY (web/engine-slots.js arm(true)): nothing records until the first FM-1 key, and
        # the part's loop begins at that key: it lands on step 1.
        c = self.c
        c.rhythm_stop()
        c.pump(300)
        c.fm1_buttons("REC", "PLAY"); c.pump(80); c.fm1_buttons(); c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), 2, "waiting for the first key")
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0, "nothing started yet")
        c.pump(700)
        c.fm1_key(KEY + 2, 100); c.pump(120); c.fm1_key(KEY + 2, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), self.RECORDING)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1, "the first key started the Rhythm, the FM-1 leading")
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.fm1_value(f"hub_part_gate_{PITCH + 2}") > 0, True, "the first key is on step 1")
        c.fm1_tap("REC"); c.pump(300)
        c.fm1_tap("PLAY"); c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_rec"), self.IDLE)

    def test_a_hold_while_armed_finishes_the_pass_and_keeps_the_take(self):
        c = self.c
        self.rhythm_rec()                   # a new pass
        self.assertEqual(c.fm1_value("hub_part_rec"), self.RECORDING)
        self.hold_rec(800)
        c.pump(500)
        self.assertEqual(c.fm1_value("hub_part_rec"), self.IDLE, "finished, not undone")
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
