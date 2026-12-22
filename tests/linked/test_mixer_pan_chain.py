"""Buddy Mixer pan through the whole route (#612, docs/BUDDY_MIXER_PAN.md).
WTS is assigned to slots 3 and 4. Rhythm Mixer opens the FM-1 mixer. Holding
Mixer and turning Macro 3 makes the shipped Buddy Grid module send a pan word
(AF 50). The real bridge sends that lane's pan to the compiled FM-1 (SysEx 107
kind 8), and the FM-1's slot 3 strip shows it with its level unchanged, while
slot 4 stays centred. A plain turn then changes only the level. With the mixer
closed, hold-and-turn pans nothing. Nothing is written to the Rhythm."""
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
MIXER, MACRO3 = 14, 2                     # Rhythm button; zero-based macro knob
CARD = {"name": "Mix Kit", "slots": [0] * 8, "volumes": [100] * 8,
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [3000, -3000] * 40}]}


def wts_storage():
    seed = lane_storage()
    slots = json.loads(seed[SLOTS])
    phrase = slots[2]["phrase"]
    slots[2] = {"type": 2, "patch": [40, 0, 90], "phrase": phrase}       # slot 3 WTS
    slots.append({"type": 2, "patch": [60, 0, 90], "phrase": phrase})    # slot 4 WTS
    seed[SLOTS] = json.dumps(slots)
    return seed


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class MixerPanChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, wts_storage(), card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def turn(self, steps, hold_mixer):
        """Turn Macro 3, alone or with Mixer held; return the module's words and the pan frames."""
        c, words = self.c, []
        since = len(c.to_fm1)
        if hold_mixer:
            c.rhythm_press(MIXER)
            c.pump(30)
        for msg in c.rhythm.knob(MACRO3, steps):
            words.append(list(msg))
            c.to_bridge("rhythm", msg)
        c.pump(200)
        if hold_mixer:
            c.rhythm_press(MIXER, False)
            c.pump(300)
        return words, [m for m in c.to_fm1[since:] if m[:6] == CB + [107, 8]]

    def strip(self, index):
        """Select the FM-1 mixer strip at index; return its (level, pan)."""
        c = self.c
        c.fm1_turn("SELECT", index - c.fm1_value("mixer_selected"))
        c.pump(100)
        self.assertEqual(c.fm1_value("mixer_selected"), index)
        return c.fm1_value("mixer_level"), c.fm1_value("mixer_pan")

    @hub_covered('test_hub_controls_chain.HubMixerChain.test_held_mixer_turn_pans_a_wts_slot')
    def test_hold_mixer_and_turn_pans_only_that_wts_lane(self):
        c = self.c
        c.rhythm_tap(MIXER)
        c.pump(300)
        self.assertEqual(c.fm1_value("mixer_open"), 1)

        words, pans = self.turn(5, hold_mixer=True)
        self.assertEqual(words, [[0xAF, 50, 69]], "the module's pan word for slot 3")
        self.assertEqual(pans, [CB + [107, 8, 2, 69, 0xF7]], "the bridge pans slot 3")
        self.assertEqual(c.fm1_value("mixer_open"), 1, "the mixer stays open")
        self.assertEqual(self.strip(2), (100, 5), "slot 3: panned right, level unchanged")
        self.assertEqual(self.strip(3), (100, 0), "slot 4 stays centred")

        # A plain turn: level only.
        _, pans = self.turn(-5, hold_mixer=False)
        self.assertEqual(pans, [])
        self.assertEqual(self.strip(2), (95, 5))
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_hold_and_turn_with_the_mixer_closed_pans_nothing(self):
        c = self.c
        self.assertEqual(c.fm1_value("mixer_open"), 0)
        _, pans = self.turn(5, hold_mixer=True)
        self.assertEqual(pans, [])
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
