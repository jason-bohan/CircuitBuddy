"""The 16-sound Buddy kit on the test hub, no bridge (#753). Step 1: with the idle kit in front,
the FM-1 reads the project's drum-track samples from the card itself and loads them into its kit
renderer (firmware/hub-kit.h), as web/rhythm-kit.js syncFmKit does over the bridge: a 44.1 kHz
take as it is, a 48 kHz one converted to 44.1 kHz at the same rounded length. Nothing is written
to the card."""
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

SAMPLE = 8                                   # Rhythm button
KICK = [int(20000 * (1 - i / 600)) * (1 if i % 18 < 9 else -1) for i in range(600)]
SNARE48 = [(i * 7919) % 4000 - 2000 for i in range(480)]
CARD = {"name": "Hub Kit", "slots": [0, 1, 0, 0, 0, 0, 0, 0],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": KICK},
                    {"id": 1, "name": "Snare.wav", "pcm": SNARE48, "rate": 48000},
                    {"id": 2, "name": "Unused.wav", "pcm": [1000] * 50}]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubKitSounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def kit(self):
        self.c.rhythm_tap(SAMPLE)
        self.c.rhythm_tap(0)                 # number 1: the drum kit, idle
        self.c.pump(4000)

    def test_the_idle_kit_loads_the_projects_drum_sounds_into_the_fm1(self):
        c = self.c
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 0, "nothing loads before the kit is in front")
        self.kit()
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 2, c.hub_log_text())
        self.assertEqual(c.fm1_value("hub_kit_pack"), 7)
        # Track 1's Kick is 44.1 kHz: copied as it is.
        self.assertEqual(c.fm1_value("hub_kit_fr1"), len(KICK))
        for n in (0, 1, 299, 599):
            self.assertEqual(c.fm1_value(f"hub_kit_sa1_{n}"), KICK[n])
        # Track 2's Snare is 48 kHz: 147/160 of its length, as the bridge rounds it.
        frames = (len(SNARE48) * 147 + 80) // 160
        self.assertEqual(c.fm1_value("hub_kit_fr2"), frames)
        self.assertEqual(c.fm1_value("hub_kit_sa2_0"), SNARE48[0])
        for n in (5, 100, frames - 2):   # linear interpolation between the two samples around n * 160 / 147
            at, frac = divmod(n * 160, 147)
            a, b = SNARE48[at], SNARE48[min(at + 1, len(SNARE48) - 1)]
            want = a + int((b - a) * frac / 147)
            self.assertLessEqual(abs(c.fm1_value(f"hub_kit_sa2_{n}") - want), 1, n)
        self.assertEqual(c.card.writes, [])

    def test_playing_waits_and_a_second_visit_loads_nothing_again(self):
        c = self.c
        c.rhythm_start()
        c.pump(200)
        self.kit()
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 0, "no card reads while the Rhythm plays")
        c.rhythm_stop()
        c.pump(200)
        self.kit()
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 2)
        reads = sum(1 for _, way, m in c.hub_log if way == "F->R" and m[:7] == [240, 0, 32, 41, 1, 99, 1])
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(1)
        c.pump(300)
        self.kit()
        again = sum(1 for _, way, m in c.hub_log if way == "F->R" and m[:7] == [240, 0, 32, 41, 1, 99, 1])
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 2)
        self.assertLessEqual(again - reads, 1, "the loaded sounds are not read again")


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubKitLoadIntegrity(unittest.TestCase):
    """A read whose CRC fails never makes its sound playable, and gives its pool room back
    (Pacdot's review of PR 754)."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def load(self, card, bad):
        c = Chain(self.host, {}, card=card, hub=True)
        self.addCleanup(c.close)
        c.card.bad_crc.update((5, 7, i) for i in bad)
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)
        c.pump(6000)
        return c

    def test_a_bad_crc_leaves_the_sound_unloaded(self):
        c = self.load(CARD, [0])
        self.assertEqual(c.fm1_value("hub_kit_fr1"), 0, "the Kick never became playable")
        self.assertEqual(c.fm1_value("hub_kit_sounds"), 1, "the Snare still loads")
        self.assertEqual(c.card.writes, [])

    def test_a_failed_read_gives_its_room_back(self):
        big = {"name": "Hub Kit", "slots": [0, 1, 0, 0, 0, 0, 0, 0],
               "samples": [{"id": 0, "name": "Long.wav", "pcm": [500] * 10000},
                           {"id": 1, "name": "Mid.wav", "pcm": [700] * 8000}]}
        c = self.load(big, [0])
        self.assertEqual(c.fm1_value("hub_kit_fr1"), 0)
        self.assertEqual(c.fm1_value("hub_kit_fr2"), 8000, "8,000 frames fit once the failed 10,000 are freed")
        self.assertEqual(c.fm1_value("hub_kit_sa2_7999"), 700)
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
