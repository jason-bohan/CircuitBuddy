"""The test hub itself: the FM-1 hosts the Rhythm as on the powered hub, with no bridge.
Buddy Grid's words reach the FM-1's USB host, and what the FM-1 sends back reaches the
synthetic card and the module (docs/LINKED_ROUTE_TESTS.md, "The test hub")."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_chain import CARD, CB_DRUM, title_hash  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

NOVATION = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubLink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def test_a_drum_row_tap_reads_its_sample_over_the_hub(self):
        c = self.c
        self.assertIsNone(c.bridge, "the test hub runs no bridge")
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        c._hub_in([0xCF, 5])              # the Rhythm announces its project, as it does on load
        c.pump(50)
        c.rhythm_tap(8)                   # Sample
        c.rhythm_tap(0)                   # number 1: the drum kit
        c.rhythm.pad(8)                   # row 2: Track 2's Snare
        c.pump(60)
        c.rhythm.pad(8, 0)
        c.pump(1500)
        # The FM-1 asked the Rhythm itself: settings, the project, then that row's sample.
        sent = [m for ms, way, m in c.hub_log if way == "F->R" and m[:6] == NOVATION]
        self.assertIn(NOVATION + [0x49, 0xF7], sent, "the settings query")
        self.assertIn((3, 7, 5), c.card.reads)
        self.assertIn((5, 7, 1), c.card.reads)
        self.assertEqual((c.fm1_value("cb_page"), c.fm1_value("direct_slot"), c.fm1_value("direct_title")),
                         (CB_DRUM, 1, title_hash("Snare.wav")))
        self.assertEqual(c.card.writes, [])

    def test_the_log_names_what_crossed(self):
        c = self.c
        c.rhythm_tap(8)
        c.pump(100)
        text = c.hub_log_text()
        self.assertIn("R->F af 70 10  Buddy Grid AF 112 kit state", text)
        self.assertIn("Buddy Grid AF 94 slot colour", text)
        with self.assertRaises(AssertionError):
            c.bridge_storage()


if __name__ == "__main__":
    unittest.main()
