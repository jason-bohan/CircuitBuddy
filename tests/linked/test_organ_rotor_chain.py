"""Rhythm Start as the Organ's Rotor through the whole route (#608,
docs/ORGAN_ENGINE.md#sound-and-controls). With Track 3 Organ focused in the
shipped Buddy Grid module, turning Rhythm Start (AF 111) sets the rotor speed.
The real bridge sends the Organ patch to the compiled FM-1 (SysEx 98) and saves
it, and the FM-1's rotor speed follows with the stops unchanged. With Track 2
WTS focused instead, the same knob leaves the Organ alone."""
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
SAMPLE, START = 8, 1                      # Rhythm button; zero-based macro knob (AF 111)
ORGAN, CB_ORGAN = 7, 16
STOPS, SPEED = 1, 64                      # the stored Organ patch


def organ_storage():
    seed = lane_storage()
    slots = json.loads(seed[SLOTS])
    slots[2] = {"type": ORGAN, "patch": [STOPS, SPEED], "phrase": slots[2]["phrase"]}   # Track 3 Organ
    seed[SLOTS] = json.dumps(slots)
    return seed


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class OrganRotorChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, organ_storage())
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def focus(self, index):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(index)
        c.pump(300)

    def turn_start(self, steps):
        """Turn Rhythm Start; return the module's words and what the bridge sent the FM-1."""
        c = self.c
        since, words = len(c.to_fm1), []
        for msg in c.rhythm.knob(START, steps):
            words.append(list(msg))
            c.to_bridge("rhythm", msg)
        c.pump(300)
        return words, [m for m in c.to_fm1[since:] if not (m[:4] == CB and m[4] == 107)]

    def organ_patch(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]["patch"]

    @hub_covered('test_hub_controls_chain.HubMixerChain.test_start_on_the_fm1_organ_page_sets_its_rotor')
    def test_start_sets_the_rotor_on_the_focused_organ(self):
        c = self.c
        self.focus(2)                       # number 3
        self.assertEqual(c.reports[-1], "Track 3 · Organ")
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)
        self.assertEqual((c.fm1_value("organ_stops"), c.fm1_value("organ_speed")), (STOPS, SPEED))

        words, sent = self.turn_start(10)
        self.assertEqual(words, [[0xAF, 111, SPEED + 10]], "Start, from the stored speed")
        self.assertEqual(sent, [CB + [98, 2, STOPS, SPEED + 10, 0xF7]], "the Organ patch for slot 2")
        self.assertEqual((c.fm1_value("organ_stops"), c.fm1_value("organ_speed")), (STOPS, SPEED + 10))
        self.assertEqual(self.organ_patch(), [STOPS, SPEED + 10], "saved")
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('test_hub_controls_chain.HubMixerChain.test_start_on_the_fm1_organ_page_sets_its_rotor')
    def test_start_on_another_lane_leaves_the_organ_alone(self):
        c = self.c
        self.focus(1)                       # number 2: Track 2 WTS
        self.assertIn("WTS", c.reports[-1])
        _, sent = self.turn_start(10)
        self.assertFalse([m for m in sent if m[:5] == CB + [98]], "no Organ patch")
        self.assertEqual(self.organ_patch(), [STOPS, SPEED])


if __name__ == "__main__":
    unittest.main()
