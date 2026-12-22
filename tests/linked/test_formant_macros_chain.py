"""Formant macros from the Rhythm knobs through the whole route (#624). The pack
publishes Formant on physical Rhythm Track 8 and Buddy Track 8 is assigned to
it; Sample + number 8, then Sample, opens the Formant controls on the compiled
FM-1. With nothing held, the shipped Buddy Grid module sends Tune as AF 96 and
Start as AF 111, and the real bridge turns them into Track 8's native Morph
(CC 21) and Attack (CC 22). A further macro (Decay, CC 23) has no value until
Track 8 reports one, so the first turn only asks for it; after Track 8 sends
CC 23 the same turn moves from that value. Nothing is written to the Rhythm
patterns."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered  # noqa: E402
from test_formant_roll_chain import FORMANT, storage  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

SAMPLE = 8                               # Rhythm button
CB_FORMANT = 17                          # FM-1 Formant controls page
TUNE, START, DECAY = 0, 1, 2             # zero-based Rhythm macros
TRACK8_CC = 0xB7                         # control change on Rhythm Track 8's channel
MORPH, ATTACK, DECAY_CC = 21, 22, 23


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class FormantMacroChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        c = self.c = Chain(self.host, storage(FORMANT), track8_module="formant")
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_press(SAMPLE)
        c.pump(30)
        c.rhythm_tap(7)                  # number 8: the Formant lane's Note grid
        c.rhythm_press(SAMPLE, False)
        c.pump(400)
        c.rhythm_tap(SAMPLE)             # back to the Formant controls
        c.pump(400)

    def turn(self, knob, delta):
        """Turn a Rhythm macro; return the module's words and what reached Track 8."""
        c = self.c
        since, reports = len(c.to_rhythm), len(c.reports)
        words = c.rhythm.knob(knob, delta)
        for msg in words:
            c.to_bridge("rhythm", msg)
        c.pump(300)
        sent = [m for m in c.to_rhythm[since:] if m[0] == TRACK8_CC]
        return words, sent, c.reports[reports:]

    def test_tune_and_start_move_morph_and_attack(self):
        c = self.c
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        self.assertEqual(c.fm1_value("formant_morph"), 0)

        words, sent, _ = self.turn(TUNE, 5)
        self.assertEqual(words, [[0xAF, 96, 69]], "the module sends Tune, not knob 1")
        self.assertEqual(sent, [[TRACK8_CC, MORPH, 5]])
        self.assertEqual(c.fm1_value("formant_morph"), 5, "the FM-1 shows the new Morph")

        words, sent, _ = self.turn(START, 3)
        self.assertEqual(words, [[0xAF, 111, 67]])
        self.assertEqual(sent, [[TRACK8_CC, ATTACK, 3]])
        self.assertEqual(c.fm1_value("formant_morph"), 5, "Attack leaves Morph alone")
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('test_hub_formant_chain.test_unknown_macros_wait_for_the_rhythm')
    def test_decay_waits_for_track_8_to_report_it(self):
        c = self.c
        self.assertEqual(c.fm1_value("formant_known"), 0)
        _, sent, reports = self.turn(DECAY, 4)
        self.assertEqual(sent, [], "no guessed Decay value reaches Track 8")
        self.assertEqual(reports, ["Formant: move Decay on native Rhythm Track 8 once to pick up its current value."])

        c.to_bridge("rhythm", [TRACK8_CC, DECAY_CC, 40])      # Decay moved on the Rhythm itself
        c.pump(200)
        self.assertEqual(c.fm1_value("formant_known"), 1, "the FM-1 marks Decay known")
        _, sent, reports = self.turn(DECAY, 4)
        self.assertEqual(sent, [[TRACK8_CC, DECAY_CC, 44]])
        self.assertEqual(reports, [])
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
