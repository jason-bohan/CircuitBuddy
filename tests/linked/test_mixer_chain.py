"""Buddy Mixer through the whole route (#550): the Rhythm's Mixer button opens the
FM-1 mixer, and the FM-1's kit fader trims each native Rhythm track from its own
saved level. The card fixture gives the followed project's tracks distinct levels."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

VOLUMES = [100, 90, 80, 70, 60, 50, 40, 127]
CARD = {"name": "Mix Kit", "slots": [0] * 8, "volumes": VOLUMES,
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [3000, -3000] * 40}]}
CB = [0xF0, 0x7D, 0x43, 0x42]


def kit_trim(percent, tracks):
    """What the bridge should send: CC 29 on each track's channel (0-7 here), its saved
    level scaled by the kit fader."""
    return [[0xB0 + i, 29, round(VOLUMES[i] * percent / 100)] for i in tracks]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class MixerChain(unittest.TestCase):
    track8_module = None

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})},
                       card=CARD, track8_module=self.track8_module)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.assertIn("Following Mix Kit. Tap a drum row.", self.c.reports)

    def mixer(self):
        return {k: self.c.fm1_value(k) for k in ("mixer_open", "mixer_selected", "mixer_level", "mixer_return")}

    def open_kit_channel(self):
        c = self.c
        c.rhythm_tap(14)               # Rhythm Mixer: opens on release
        c.pump(300)
        self.assertEqual(self.mixer()["mixer_open"], 1)
        c.fm1_turn("SELECT", -7)       # the kit's channel, first
        c.pump(100)
        self.assertEqual(self.mixer()["mixer_selected"], 0)

    def turn(self, name, steps):
        c = self.c
        sent = len(c.rhythm.received)
        c.fm1_turn(name, steps)
        c.pump(300)
        return c.rhythm.received[sent:]

    @hub_covered('test_hub_controls_chain.HubMixerChain')
    def test_rhythm_mixer_opens_and_closes_the_fm1_mixer(self):
        c = self.c
        self.assertEqual(self.mixer()["mixer_open"], 0)
        self.open_kit_channel()
        self.assertIn(CB + [107, 4, 1, 0xF7], c.fm1_out, "the FM-1 told the bridge it opened")
        c.rhythm_tap(14)
        c.pump(300)
        self.assertEqual(self.mixer()["mixer_open"], 0)
        self.assertIn(CB + [107, 4, 0, 0xF7], c.fm1_out)

    @hub_covered('test_hub_controls_chain.HubMixerChain')
    def test_kit_fader_trims_every_native_track_from_its_own_level(self):
        self.open_kit_channel()
        self.assertEqual(self.turn("K1", -10), kit_trim(90, range(8)))
        self.assertEqual(self.mixer()["mixer_level"], 90)
        self.assertEqual(self.turn("K1", -40), kit_trim(50, range(8)))
        self.assertEqual(self.turn("K1", 50), kit_trim(100, range(8)), "back to each track's saved level")

    @hub_covered('test_hub_controls_chain.HubMixerChain')
    def test_return_level_stays_on_the_fm1(self):
        self.open_kit_channel()
        self.assertEqual(self.turn("K2", -6), [])
        self.assertEqual(self.mixer()["mixer_return"], 94)
        self.assertEqual(self.c.rhythm.pattern_writes, [])


class MixerTrack8FormantChain(MixerChain):
    """With the pack's Formant on Track 8, the kit fader leaves Track 8 to it."""
    track8_module = "formant"

    @hub_covered('test_hub_controls_chain.HubMixerChain')
    def test_kit_fader_trims_every_native_track_from_its_own_level(self):
        self.open_kit_channel()
        self.assertEqual(self.turn("K1", -10), kit_trim(90, range(7)))
        self.assertEqual(self.turn("K1", 10), kit_trim(100, range(7)))


if __name__ == "__main__":
    unittest.main()
