"""The followed project's kit through the whole route (#550, slice 1): the card's
samples, read by the real bridge, reach the compiled FM-1 host as its kit; a
Rhythm track choice in Buddy Grid's Sample view shows that track's sample on the
FM-1. The card is a fixture on a synthetic card (tools/rhythm_card.py) that
the bridge reads over the Rhythm's file SysEx."""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered, hub_gap  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

KICK = [int(20000 * math.sin(i / 9) * (1 - i / 600)) for i in range(600)]
SNARE = [(i * 7919) % 4000 - 2000 for i in range(300)]
CARD = {"name": "Linked Kit", "slots": [0, 1, 0, 0, 0, 0, 0, 0],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": KICK},
                    {"id": 1, "name": "Snare.wav", "pcm": SNARE},
                    {"id": 2, "name": "Unused.wav", "pcm": [1000] * 50}]}
CB = [0xF0, 0x7D, 0x43, 0x42]
CB_DRUM = 8


def title_hash(name):
    h = 0
    for ch in name.encode():
        h = (h * 31 + ch) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


def pcm16(data):
    """The bridge's 3-byte 7-bit PCM packing (cmd 58)."""
    out = []
    for i in range(0, len(data), 3):
        u = data[i] | data[i + 1] << 7 | (data[i + 2] & 3) << 14
        out.append(u - 65536 if u >= 32768 else u)
    return out


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class KitChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.c = Chain(self.host, {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})},
                       card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def kit_sysex(self, cmd):
        return [m for m in self.c.to_fm1 if m[:4] == CB and m[4] == cmd]

    @hub_gap(10)
    def test_follow_uploads_the_projects_kit_to_the_fm1(self):
        c = self.c
        self.assertIn("Following Linked Kit. Tap a drum row.", c.reports)
        # The bridge retired the old kit, declared each sample the project uses, then sent its PCM.
        self.assertEqual(self.kit_sysex(55)[-1], CB + [55, 7, 0xF7])
        frames = {m[6]: m[7] + 128 * m[8] + 16384 * m[9] for m in self.kit_sysex(56) if m[5] == 7}
        self.assertEqual(frames, {0: len(KICK), 1: len(SNARE)}, "only the samples the project's tracks use")
        for slot, source in ((0, KICK), (1, SNARE)):
            sent = [x for m in self.kit_sysex(58) if m[5:7] == [7, slot] for x in pcm16(m[7:-1])]
            self.assertEqual(sent, source)
        # The FM-1 took it: pack 7, both samples in its pool, nothing playing.
        self.assertEqual(c.fm1_value("kit_pack"), 7)
        self.assertEqual(c.fm1_value("kit_pool_used"), len(KICK) + len(SNARE))
        self.assertEqual(c.fm1_value("kit_active"), 0)
        # It read the project and its two samples from the card over the Rhythm's file SysEx (#592).
        self.assertIn((3, 7, 5), c.card.reads)
        self.assertLessEqual({(5, 7, 0), (5, 7, 1)}, set(c.card.reads))
        self.assertNotIn((5, 7, 2), c.card.reads, "the unused sample stays on the card")
        # Following is read-only for the Rhythm.
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertFalse([m for m in c.to_rhythm if m[0] != 0xF0 and m[0] & 0xF0 in (0x80, 0x90)])

    @hub_covered("test_hub_link (the FM-1 reads the row's sample itself)")
    def test_rhythm_track_choice_shows_its_sample_on_the_fm1(self):
        c = self.c
        c.rhythm_tap(8)                # Sample
        c.rhythm_tap(0)                # number 1: the drum kit
        c.pump(300)
        self.assertIn("Rhythm track 1 · Kick.wav", c.reports)
        # In the kit's Sample view each pad row is a drum track: row 2 is Track 2's Snare.
        for pad, track, name, slot in ((8, 1, "Snare.wav", 1), (0, 0, "Kick.wav", 0)):
            sent = len(c.to_fm1)
            c.rhythm.pad(pad)
            c.pump(60)
            c.rhythm.pad(pad, 0)
            c.pump(200)
            self.assertIn(f"Rhythm track {track + 1} · {name}", c.reports)
            view = [m for m in c.to_fm1[sent:] if m[:4] == CB and m[4] == 52]
            self.assertTrue(view, "the bridge sent the sample view")
            self.assertEqual(view[-1][5:7], [track, slot])
            self.assertEqual((c.fm1_value("cb_page"), c.fm1_value("direct_slot"), c.fm1_value("direct_title")),
                             (CB_DRUM, slot, title_hash(name)))
        # Looking at a sample re-sends no kit and writes nothing.
        self.assertEqual(c.fm1_value("kit_pool_used"), len(KICK) + len(SNARE))
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class DamagedCardRead(unittest.TestCase):
    """A sample whose read ends with a wrong CRC never reaches the FM-1 (#592)."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    @hub_covered('tests/bench/test_direct_rhythm.py (a read with a bad CRC)')
    def test_a_checksum_mismatch_sends_no_pcm_for_that_sample(self):
        c = Chain(self.host, {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})},
                  card=CARD)
        self.addCleanup(c.close)
        c.card.bad_crc.add((5, 7, 1))       # the snare
        c.pump(1500)
        self.assertIn((5, 7, 1), c.card.reads)
        sent = {m[6] for m in c.to_fm1 if m[:5] == CB + [58] and m[5] == 7}
        self.assertIn(0, sent, "the kick still arrives")
        self.assertNotIn(1, sent, "no PCM from a read that failed its checksum")
        self.assertEqual(c.card.writes, [])
