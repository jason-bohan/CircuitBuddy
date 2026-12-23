"""#520 on the test hub: after the Rhythm is unplugged and plugged back in, the FM-1 never
guesses which project it plays. The card here holds one saved project (5), which is exactly
the case where a listing used to stand in for the project: an unsaved project 9, or no word
from the Rhythm at all, must not show project 5's samples. Reselecting project 5 on the
Rhythm (its Program Change) reads it again (docs/LINKED_ROUTE_TESTS.md)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubReconnectProject(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def tap_snare_row(self):
        c = self.c
        c.rhythm_tap(8)                   # Sample
        c.rhythm_tap(0)                   # number 1: the drum kit
        c.rhythm.pad(8)                   # row 2: Track 2's Snare
        c.pump(60)
        c.rhythm.pad(8, 0)
        c.pump(1500)

    def replug(self):
        c = self.c
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(100)
        self.assertEqual(c.fm1_value("direct_connected"), 0)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(400)
        self.assertEqual(c.fm1_value("direct_connected"), 1)

    def load(self, project):
        self.c._hub_in([0xCF, project])   # the Rhythm's Program Change on project load
        self.c.pump(50)

    def project_a_then_replug(self):
        c = self.c
        self.load(5)
        self.tap_snare_row()
        self.assertIn((3, 7, 5), c.card.reads)
        self.assertIn((5, 7, 1), c.card.reads)
        self.assertEqual(c.fm1_value("direct_slot"), 1)
        self.replug()
        self.assertEqual(c.fm1_value("direct_view"), 2, "the old waveform is hidden after the unplug")
        return len(c.card.reads)

    def test_no_word_from_the_rhythm_shows_nothing(self):
        before = self.project_a_then_replug()
        self.tap_snare_row()
        self.assertEqual(self.c.card.reads[before:], [], "no project or sample was read")
        self.assertEqual(self.c.fm1_value("direct_view"), 2)

    def test_an_unsaved_project_b_never_shows_a(self):
        before = self.project_a_then_replug()
        self.load(9)
        self.tap_snare_row()
        self.assertEqual(self.c.card.reads[before:], [], "project 5's file is not project 9")
        self.assertEqual(self.c.fm1_value("direct_view"), 2)

    def test_reselecting_a_reads_it_again(self):
        before = self.project_a_then_replug()
        self.load(5)
        self.tap_snare_row()
        self.assertEqual(self.c.card.reads[before:], [(3, 7, 5), (5, 7, 1)])
        self.assertEqual(self.c.fm1_value("direct_slot"), 1)
        self.assertEqual(self.c.fm1_value("direct_view"), 1)


if __name__ == "__main__":
    unittest.main()
