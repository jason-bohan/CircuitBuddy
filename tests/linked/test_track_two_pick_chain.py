"""Track 2 tap vs hold through the whole route, with the bridge connected as
web/rhythm-samples.html connects it (trackTwoPicker on; #568, the #502 Gate 1
contract): a Track 2 tap in the shipped Buddy Grid module only focuses the
assigned sound; a hold opens the compiled FM-1's picker once; cancel sends no
choice and changes nothing; only SEL applies, and the bridge confirms it."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
PICK = 111                     # the Track 2 picker command: op 5 offer, 6 choice, 7 result
WTS, BASS = 0, 1


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class TrackTwoPickChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})},
                       card=CARD, bridge_options={"trackTwoPicker": True})
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.assertIn("Track 2 pilot connected. Stop the Rhythm, then hold Track 2.", self.c.reports)
        self.c.to_bridge("rhythm", [0xFC])      # the pilot changes engines only once it has seen Stop
        self.c.pump(100)
        self.c.rhythm_tap(8)                    # Sample
        self.c.pump(200)

    def picks(self, op, since=0, sent_by_fm1=False):
        msgs = self.c.fm1_out if sent_by_fm1 else self.c.to_fm1
        return [m for m in msgs[since:] if m[:4] == CB and len(m) > 5 and m[4] == PICK and m[5] == op]

    def hold_track_two(self):
        c = self.c
        c.rhythm_press(1, True)                 # number 2, held past the module's hold time
        c.pump(800)
        c.rhythm_press(1, False)
        c.pump(1500)

    @hub_covered("tests/firmware/test_hub_engines.py, the Track 2 hold")
    def test_a_tap_only_focuses_the_assigned_sound(self):
        c = self.c
        since = len(c.to_fm1)
        c.rhythm_tap(1)
        c.pump(600)
        self.assertIn("WTS · play the FM-1 keys. Rhythm button 1 returns to the drum kit.", c.reports)
        self.assertEqual(self.picks(5, since), [], "a tap offers no picker")
        self.assertEqual(c.fm1_value("track_two_picker"), 0)

    @hub_covered("tests/firmware/test_hub_engines.py, the Track 2 hold")
    def test_a_hold_offers_once_and_cancel_changes_nothing(self):
        c = self.c
        since, out = len(c.to_fm1), len(c.fm1_out)
        self.hold_track_two()
        self.assertEqual(len(self.picks(5, since)), 1, "one offer per hold")
        self.assertEqual(c.fm1_value("track_two_picker"), 1, "the FM-1 shows the picker")
        c.fm1_turn("SELECT", 1)                 # browse to Bass, then leave without SEL
        c.pump(300)
        self.assertEqual(c.fm1_value("track_two_picked"), BASS)
        c.fm1_tap("HOME")
        c.pump(1500)
        self.assertEqual(c.fm1_value("track_two_picker"), 0, "the picker closed")
        self.assertEqual(self.picks(6, out, sent_by_fm1=True), [], "cancel sends no choice")
        self.assertEqual(self.picks(7, since), [], "so the bridge applies nothing")
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)

    @hub_covered("tests/firmware/test_hub_engines.py, the Track 2 hold")
    def test_sel_applies_the_choice_and_the_bridge_confirms_it(self):
        c = self.c
        since, out = len(c.to_fm1), len(c.fm1_out)
        self.hold_track_two()
        offer = self.picks(5, since)[-1]
        c.fm1_turn("SELECT", 1)
        c.pump(300)
        c.fm1_tap("SEL")
        c.pump(4000)
        choice = self.picks(6, out, sent_by_fm1=True)
        self.assertEqual(len(choice), 1, "SEL sends one choice")
        self.assertEqual(choice[0][8:12], offer[8:12], "for the offer the FM-1 was shown")
        self.assertEqual(choice[0][12], BASS)
        result = self.picks(7, since)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][8:13], offer[8:12] + [BASS], "the bridge applied Bass and said so")
        self.assertEqual(c.fm1_value("track_two_picked"), BASS)
        self.assertEqual(c.fm1_value("track_two_picker"), 0)
        # Choosing an engine reads the Rhythm and writes nothing to it.
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)


if __name__ == "__main__":
    unittest.main()
