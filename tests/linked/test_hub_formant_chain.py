"""Formant on the Rhythm's Track 8 from Buddy Grid on the test hub (no bridge),
firmware/hub-formant.h. The FM-1 asks the Rhythm's card which engine owns Track 8, as
web/formant-live.js does over the bridge. With the stock Formant engine there, Sample + 8
opens the FM-1's Formant page seeded from the project's Track 8, which the FM-1 reads
itself; its knobs and Buddy Grid's keyboard then play and shape Track 8 on its channel.
Without Formant, Sample + 8 opens Choose engine as before."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

SAMPLE = 8                          # Rhythm button
CB_SLOT, CB_FORMANT = 12, 17        # FM-1 pages: Choose engine, Formant
TRACK8 = 7                          # Track 8's MIDI channel (0-based) on the stand-in
ENGINE_STATUS = [0xF0, 0, 0x20, 0x29, 0, 0x60, 0x10, 0x0B, 0xF7]
CARD = {"name": "Voices", "slots": [0, 0, 0, 0, 0, 0, 0, 3], "volumes": [100] * 8,
        "tunes": [64] * 7 + [50], "starts": [0] * 7 + [20],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [3000, -3000] * 40}]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubFormantChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, module):
        c = self.c = Chain(self.host, {}, card=CARD, hub=True, track8_module=module)
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])            # the Rhythm announces its project
        c.pump(100)
        return c

    def value(self, key):
        return self.c.fm1_value(key)

    def open_track8(self):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)                 # number 8
        c.pump(1500)

    def sent(self, since):
        return [m for m in self.c.to_rhythm[since:] if len(m) == 3 and m[0] & 15 == TRACK8 and m[0] < 0xF0]

    def test_the_fm1_asks_which_engine_owns_track_8(self):
        c = self.start("formant")
        self.assertIn(ENGINE_STATUS, c.to_rhythm, "the engine status question")
        self.assertEqual(self.value("hf_state"), 2, c.hub_log_text())

    def test_sample_8_opens_formant_from_the_project(self):
        self.start("formant")
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_FORMANT, self.c.hub_log_text())
        self.assertEqual(self.value("formant_preset"), 3, "Track 8's sample slot")
        self.assertEqual(self.value("formant_morph"), 50, "Track 8's Tune")
        self.assertEqual(self.value("formant_attack"), 20, "Track 8's Start")

    def test_fm1_knobs_send_track_8_ccs(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        c.fm1_turn("K1", 4)             # Vowel
        c.pump(200)
        self.assertEqual(self.value("formant_morph"), 54)
        self.assertIn([0xB0 | TRACK8, 21, 54], self.sent(since))

    def test_rhythm_knob_1_turns_the_vowel(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        for msg in c.rhythm.knob(0, 5):     # Buddy Grid sends AF 96 (Tune) for knob 1
            c._hub_in(msg)
        c.pump(200)
        self.assertEqual(self.sent(since), [[0xB0 | TRACK8, 21, 55]])

    def test_unknown_macros_wait_for_the_rhythm(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_turn("SELECT", 2)         # Tail/Tone page: Sustain, Release
        c.pump(100)
        since = len(c.to_rhythm)
        c.fm1_turn("K1", 3)
        c.pump(100)
        self.assertEqual(self.sent(since), [], "Sustain's value is not known yet")
        c._hub_in([0xB0 | TRACK8, 24, 70])   # the Rhythm's own Sustain knob
        c.pump(100)
        c.fm1_turn("K1", 3)
        c.pump(100)
        self.assertIn([0xB0 | TRACK8, 24, 73], self.sent(since))

    def test_buddy_grid_keyboard_plays_track_8(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        c.rhythm_pad(24)
        c.pump(100)
        c.rhythm_pad(24, 0)
        c.pump(100)
        notes = [m for m in self.sent(since) if m[0] & 0xE0 == 0x80]
        self.assertEqual([m[0] >> 4 for m in notes], [9, 8], self.c.hub_log_text())

    def test_without_formant_sample_8_opens_choose_engine(self):
        self.start(None)
        self.assertEqual(self.value("hf_state"), 3, "no answer: not Formant")
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_SLOT)
        self.assertEqual(self.value("slot_number"), 7)


if __name__ == "__main__":
    unittest.main()
