"""Same-pack Buddy Play project recall on the compiled Blunt + hosted FM-1.

Applied and queued project notices are injected explicitly; the module's track
selection and heartbeat and card file transfer are real code in the test hub.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_standin import RhythmStandin
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayProjectFollow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for project, slot, cutoff in ((5, 2, 38), (6, 3, 91)):
            knobs = DEFAULTS.copy()
            knobs[0] = cutoff
            c.card.samples[slot] = (f"{slot:02d}_CB Knobs {project + 1:02d}-0001.wav",
                                    knob_file([("Blunt", session_row(knobs))]))
        c.to_bridge("rhythm", [0xCF, 5])
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3000)
        self.assertEqual(c.fm1_value("cb_page"), 18)
        return c

    def assert_cutoff(self, c, expected, start=0):
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(50))
        cutoffs = [m[2] for _, way, m in c.hub_log[start:]
                   if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27]
        self.assertTrue(cutoffs, c.hub_log_text(50))
        self.assertEqual(cutoffs[-1], expected, c.hub_log_text(50))

    def follow(self, c, notice, expected, slot):
        start = len(c.hub_log)
        n = len(c.card.reads)
        c.to_bridge("rhythm", [0xCF, notice])
        c.pump(400)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.fm1_turn("PRESET", 1)
        c.pump(3000)
        self.assert_cutoff(c, expected, start)
        self.assertEqual(c.card.reads[n:], [] if slot is None else [(5, 7, slot)])
        self.assertEqual(c.card.writes, [])

    def test_a_b_a_uses_each_projects_own_knob_file(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.assertEqual(c.card.reads, [(5, 7, 2)])
        self.follow(c, 6, 91, 3)
        self.follow(c, 5, 38, 2)

    def test_queued_project_cannot_reuse_the_old_saved_knobs(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.follow(c, 0x40 | 6, 127, None)
        self.follow(c, 6, 91, 3)

    def test_project_without_file_does_not_inherit_previous_knobs(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.follow(c, 7, 127, None)
        self.follow(c, 5, 38, 2)

    def test_reloading_same_project_reads_the_saved_values_again(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        knobs = DEFAULTS.copy()
        knobs[0] = 72
        name, _ = c.card.samples[2]
        c.card.samples[2] = name, knob_file([("Blunt", session_row(knobs))])
        self.follow(c, 5, 72, 2)

    def test_reconnect_without_project_notice_does_not_use_old_saved_rows(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        n = len(c.card.reads)
        start = len(c.hub_log)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(3000)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        if c.fm1_value("bp_ready") != 2:
            c.fm1_turn("PRESET", 1)
            c.pump(3000)
        self.assert_cutoff(c, 127, start)
        self.assertEqual(c.card.reads[n:], [])
        self.assertEqual(c.card.writes, [])
        self.follow(c, 6, 91, 3)


if __name__ == "__main__":
    unittest.main()
