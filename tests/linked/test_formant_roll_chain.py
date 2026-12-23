"""A hosted Formant lane's piano roll through the whole route (#596, the
acceptance of #515). The pack publishes Formant on physical Rhythm Track 8, and
Buddy Track 8 is assigned to it. In the shipped Buddy Grid module, Sample +
number 8 opens that lane's Note grid, and the compiled FM-1 opens its roll. A
pad drawn on the grid is stored on the Formant lane. FM-1 keys and the lane's
playback go to Rhythm Track 8's channel. Sample takes the FM-1 back to the
Formant controls with Formant still assigned. Nothing is written to the Rhythm
patterns. Control: Organ in the same slot opens its roll the same way."""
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

SLOTS = "CircuitBuddy.Slots.7.5"
SAMPLE = 8                               # Rhythm button
CB_ROLL, CB_ORGAN, CB_FORMANT = 10, 16, 17
ORGAN, FORMANT = 7, 8                    # engine kinds
C4_PAD, C4 = 24, 60                      # step 1 at base 60
KEY, PITCH = 5, 58                       # FM-1 key 5 at the default octave
TRACK8_ON, TRACK8_OFF = 0x97, 0x87       # Rhythm Track 8: channel 8


def storage(kind):
    """Track 3 Bass as usual, and Buddy Track 8 assigned to kind with an empty phrase."""
    seed = lane_storage()
    slots = json.loads(seed[SLOTS])
    slots += [None] * (8 - len(slots))
    slots[7] = {"type": kind, "phrase": slots[2]["phrase"]}
    seed[SLOTS] = json.dumps(slots)
    return seed


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class FormantRollChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def open_track8(self, kind):
        c = Chain(self.host, storage(kind), track8_module="formant")
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_press(SAMPLE)
        c.pump(30)
        c.rhythm_tap(7)                  # number 8
        c.rhythm_press(SAMPLE, False)
        c.pump(400)
        return c

    def lane(self, c):
        return json.loads(c.bridge_storage()[SLOTS])[7]

    def to_track8(self, c, since):
        return [m for m in c.to_rhythm[since:] if m[0] in (TRACK8_ON, TRACK8_OFF)]

    @hub_covered("FormantRollHubChain.test_formant_note_grid_draws_plays_and_returns_on_the_hub")
    def test_formant_note_grid_opens_its_roll_and_returns_to_formant(self):
        c = self.open_track8(FORMANT)
        self.assertEqual(c.reports[-1], "Track 8 · Formant")
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL, "the FM-1 shows the Formant lane's roll")

        c.rhythm_pad(C4_PAD)
        c.pump(60)
        c.rhythm_pad(C4_PAD, 0)
        c.pump(300)
        self.assertEqual(self.lane(c)["phrase"]["notes"], {"0": {"pitch": C4, "velocity": 96, "gate": 5}})
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)

        # An FM-1 key from the roll plays the pack's Formant on Rhythm Track 8.
        since = len(c.to_rhythm)
        c.fm1_key(KEY, 100)
        c.pump(100)
        c.fm1_key(KEY, 0)
        c.pump(100)
        self.assertEqual(self.to_track8(c, since), [[TRACK8_ON, PITCH, 100], [TRACK8_OFF, PITCH, 0]])

        # Sample: back to the Formant controls, still Formant, keys still on Track 8.
        c.rhythm_tap(SAMPLE)
        c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        self.assertEqual(self.lane(c)["type"], FORMANT)
        since = len(c.to_rhythm)
        c.fm1_key(KEY, 100)
        c.pump(100)
        c.fm1_key(KEY, 0)
        c.pump(100)
        self.assertEqual(self.to_track8(c, since), [[TRACK8_ON, PITCH, 100], [TRACK8_OFF, PITCH, 0]])

        # Playing: the drawn note sounds on Track 8 and is released.
        since = len(c.to_rhythm)
        c.rhythm_start()
        c.pump(2200)
        c.rhythm_stop()
        c.pump(200)
        played = self.to_track8(c, since)
        self.assertIn([TRACK8_ON, C4, 96], played)
        self.assertEqual(played[-1][0], TRACK8_OFF, "no note left hanging")
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered("FormantRollHubChain.test_organ_opens_its_roll_on_the_hub")
    def test_organ_in_the_same_slot_opens_its_roll_too(self):
        c = self.open_track8(ORGAN)
        self.assertEqual(c.reports[-1], "Track 8 · Organ")
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)
        c.rhythm_tap(SAMPLE)
        c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)
        self.assertEqual(c.rhythm.pattern_writes, [])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class FormantRollHubChain(unittest.TestCase):
    """The same on the powered hub, no bridge: the FM-1 keeps Track 8's part itself
    (firmware/hub-parts.h, rack slot 7) and plays it on the Rhythm's Formant (hub-formant.h)."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def to_track8(self, c, since):
        return [m for m in c.to_rhythm[since:] if len(m) == 3 and m[0] in (TRACK8_ON, TRACK8_OFF)]

    def fm1_key(self, c):
        since = len(c.to_rhythm)
        c.fm1_key(KEY, 100)
        c.pump(100)
        c.fm1_key(KEY, 0)
        c.pump(100)
        return self.to_track8(c, since)

    def test_formant_note_grid_draws_plays_and_returns_on_the_hub(self):
        from test_hub_formant_chain import CARD
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="formant")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])             # the Rhythm announces its project
        c.pump(100)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)                  # number 8: the Rhythm's Formant
        c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT, c.hub_log_text())
        self.assertEqual(self.fm1_key(c), [[TRACK8_ON, PITCH, 100], [TRACK8_OFF, PITCH, 0]])

        c.rhythm_tap(9)                  # Note: Track 8's grid, the FM-1 roll
        c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)
        c.rhythm_pad(C4_PAD)
        c.pump(60)
        c.rhythm_pad(C4_PAD, 0)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1, c.hub_log_text())
        self.assertEqual(self.fm1_key(c), [[TRACK8_ON, PITCH, 100], [TRACK8_OFF, PITCH, 0]])

        since = len(c.to_rhythm)
        c.rhythm_start()
        c.pump(2200)
        c.rhythm_stop()
        c.pump(200)
        played = self.to_track8(c, since)
        self.assertIn([TRACK8_ON, C4, 96], played)
        self.assertEqual(played[-1][0], TRACK8_OFF, "no note left hanging")

        c.rhythm_tap(SAMPLE)             # back to the Formant controls
        c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_organ_opens_its_roll_on_the_hub(self):
        # Track 4: on the hub Track 8 takes an FM-1 engine only once the Rhythm's card shows it
        # free (test_hub_track8_ownership.py), and this stand-in has no Arrhythmia engine status.
        c = Chain(self.host, {}, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(3)
        c.pump(300)
        c.fm1_turn("SELECT", 5)          # WTS -> Organ in Choose engine
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN, c.hub_log_text())
        c.rhythm_tap(9)
        c.pump(400)
        c.rhythm_pad(C4_PAD)
        c.pump(60)
        c.rhythm_pad(C4_PAD, 0)
        c.pump(300)
        self.assertEqual((c.fm1_value("cb_page"), c.fm1_value("hub_part_notes")), (CB_ROLL, 1))
        c.rhythm_tap(SAMPLE)
        c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)


if __name__ == "__main__":
    unittest.main()
