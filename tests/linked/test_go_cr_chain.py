"""#504 Go CR through the whole route in one run (#540): the compiled FM-1 host,
the real bridge (web/fm1-bridge.js) under Node, and the shipped Buddy Grid module
behind the Rhythm stand-in (tools/rhythm_standin.py). Each part only hears what
the others actually send. Shared fixture: Track 3 Bass, MIDI 64 at step 10."""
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

SDK = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60]
LIT = (55, 150, 215)


def storage():
    return lane_storage({10: {"pitch": 64, "velocity": 96, "gate": 18}})


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class GoCrChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)  # (host, shim)

    def setUp(self):
        self.c = Chain(self.host, storage())
        self.addCleanup(self.c.close)
        c = self.c
        c.pump(400)
        # On the Rhythm: Sample, Track 3, Note. Buddy Grid opens Track 3's Note view
        # and the bridge opens the same lane's roll on the FM-1.
        c.rhythm_tap(8); c.rhythm_tap(2); c.rhythm_tap(9)
        c.pump(200)
        self.assertIn("Track 3 · Bass", c.reports)
        # Start from another window, playing: Up three times (base 72), then Start.
        for _ in range(3):
            c.rhythm_tap(20)
        c.rhythm_start()
        c.pump(300)
        self.assertEqual((c.rhythm.status()["base"], c.rhythm.status()["running"]), (72, 1))
        # FM-1: zoom to Wide 2-Oct, then SELECT to the note.
        c.fm1_tap("EDIT")
        c.fm1_turn("SELECT", 1)
        c.pump(200)
        self.assertIn([0xF0, 0x7D, 0x43, 0x42, 90, 2, 10, 0xF7], c.fm1_out)
        self.fm1_before = self.fm1_view()

    def fm1_view(self):
        return {key: self.c.fm1_value(key) for key in
                ("cb_page", "cb_roll_page", "cb_roll_base", "cb_roll_zoom", "cb_detail_gate", "cb_detail_vel")}

    @hub_covered('test_roll_browse_chain.RollBrowseHubChain.test_knobs_browse_sel_jumps_and_a_held_pad_edits')
    def test_go_cr_moves_only_the_rhythm_window(self):
        c = self.c
        self.assertEqual(self.fm1_before["cb_roll_zoom"], 1)
        self.assertEqual((self.fm1_before["cb_detail_gate"], self.fm1_before["cb_detail_vel"]), (18, 96))
        sent, received = len(c.to_rhythm), len(c.to_fm1)
        clocks_before = sum(m == [0xF8] for m in c.to_fm1)
        c.fm1_tap("SEL")
        c.pump(1500)

        # The FM-1 asked, and the bridge moved the Rhythm.
        self.assertIn([0xF0, 0x7D, 0x43, 0x42, 0x5B, 2, 10, 64, 0xF7], c.fm1_out)
        self.assertIn("CR grid -> Step 11 · Page 2 · Base 63", c.reports)
        upload = c.to_rhythm[sent:]
        self.assertTrue(any(m[:7] == SDK + [0x04] for m in upload), "the bridge staged the view")
        self.assertTrue(any(m[:7] == SDK + [0x05] for m in upload), "and restarted Buddy Grid")
        self.assertEqual(c.rhythm.restarts, 1)

        # Buddy Grid: Track 3's window at page 2 / base 63, the note lit, still running.
        status = c.rhythm.status()
        self.assertEqual((status["base"], status["page"], status["running"]), (63, 1, 1))
        self.assertEqual(c.rhythm.led(18), LIT)                       # row 2 = MIDI 64, column 3 = step 11
        self.assertEqual([p for p in range(32) if c.rhythm.led(p) == LIT], [18])
        for _ in range(8):                                             # Follow is off: a whole bar later, still there
            c.pump(150)
            self.assertEqual(c.rhythm.status()["page"], 1)

        # Nothing was edited or saved, and the FM-1 kept its own view.
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertFalse([m for m in c.to_rhythm[sent:] if m[0] & 0xF0 in (0x80, 0x90)], "no notes to the Rhythm")
        self.assertNotIn(0x014BAF, [m[0] | m[1] << 8 | m[2] << 16 for m in c.rhythm.take_midi()])
        # (While playing, the bridge re-sends the roll's unchanged base each step.)
        base = self.fm1_before["cb_roll_base"]
        self.assertFalse([m for m in c.to_fm1[received:] if m[:2] == [0xAD, 105] or (m[:2] == [0xAD, 104] and m[2] != base)],
                         "nothing moves the FM-1 roll")
        self.assertEqual(self.fm1_view(), self.fm1_before)
        # The FM-1 kept receiving the Rhythm's clock across the restart.
        self.assertGreater(sum(m == [0xF8] for m in c.to_fm1) - clocks_before, 60)

    @hub_covered('test_roll_browse_chain.RollBrowseHubChain.test_track_2_sel_says_go_cr_needs_tracks_3_to_8')
    def test_tracks_one_and_two_never_reach_go_cr(self):
        # Go CR only targets Tracks 3-8: the bridge sends the FM-1 a roll for those
        # lanes alone. Tapping Track 1 or 2 on the Rhythm leaves the FM-1 on Track 3's
        # roll, so Go CR still names Track 3 and moves its window.
        c = self.c
        for track in (0, 1):
            c.rhythm_tap(track)
            c.pump(300)
        sent = len(c.fm1_out)
        c.fm1_tap("SEL")
        c.pump(1500)
        go_cr = [m for m in c.fm1_out[sent:] if m[:5] == [0xF0, 0x7D, 0x43, 0x42, 0x5B]]
        self.assertEqual(go_cr, [[0xF0, 0x7D, 0x43, 0x42, 0x5B, 2, 10, 64, 0xF7]])
        self.assertEqual((c.rhythm.status()["base"], c.rhythm.status()["page"]), (63, 1))
        self.assertEqual(self.fm1_view(), self.fm1_before)

    @hub_covered('test_roll_browse_chain.RollBrowseHubChain.test_a_held_pad_refuses_go_cr_without_restarting')
    def test_held_pad_refuses_without_restarting(self):
        c = self.c
        c.rhythm.pad(0)
        c.pump(400)                                    # past the hold time: releasing won't draw a note
        c.fm1_tap("SEL")
        c.pump(800)
        self.assertIn("Release the Rhythm pads before Go CR.", c.reports)
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.status()["base"], 72)
        self.assertEqual(self.fm1_view(), self.fm1_before)
        c.rhythm.pad(0, 0)


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class GoCrTrackTwo(unittest.TestCase):
    """Track 2 (WTS) has no FM-1 roll from the bridge, so SEL stays Note and
    sends no Go CR."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    @hub_covered('test_roll_browse_chain.RollBrowseHubChain.test_track_2_sel_says_go_cr_needs_tracks_3_to_8')
    def test_track_two_roll_has_no_note_to_jump_to(self):
        c = Chain(self.host, storage())
        self.addCleanup(c.close)
        c.pump(400)
        c.rhythm_tap(8); c.rhythm_tap(1); c.pump(300)
        self.assertIn("WTS · play the FM-1 keys. Rhythm button 1 returns to the drum kit.", c.reports)
        c.rhythm_tap(9)
        c.fm1_turn("SELECT", 1)
        c.pump(300)
        self.assertEqual(c.fm1_value("cb_detail_gate"), 0, "no note to select")
        sent, received = len(c.fm1_out), len(c.to_rhythm)
        c.fm1_tap("SEL")
        c.pump(800)
        self.assertFalse([m for m in c.fm1_out[sent:] if m[:5] == [0xF0, 0x7D, 0x43, 0x42, 0x5B]], "no Go CR")
        self.assertFalse([m for m in c.to_rhythm[received:] if m[:7] == SDK + [0x05]], "Buddy Grid not restarted")
        self.assertEqual(c.rhythm.restarts, 0)


if __name__ == "__main__":
    unittest.main()
