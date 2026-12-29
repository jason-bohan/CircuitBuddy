"""Buddy Play parts on the test hub (#1280): FM-1 REC on the Buddy Play page records a part,
SAVE on that page writes it with the knobs, and it comes back from the card.

The real 08blunt.mod chooses the tracks on the Rhythm stand-in, a writable synthetic card
answers the file service, and the FM-1 host runs the firmware (tests/linked/chain.py)."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import BLUNT, BP_CARD  # noqa: E402
from rhythm_standin import RhythmStandin  # noqa: E402

try:
    import unicorn
except ImportError:
    unicorn = None

HPF_BUDDY = 64


def parts_records(raw):
    """The flags and the Buddy Play record (bars, notes) of a CB Parts file's cbpt chunk."""
    assert raw[36:40] == b"cbpt" and raw[44:48] == b"CBP1"
    flags, at = raw[49], 52
    records = 14 + bool(flags & 16) + bool(flags & HPF_BUDDY)
    width = 5 if flags & 4 else 4
    parts = []
    for _ in range(records):
        bars, count = struct.unpack_from("<BH", raw, at)
        at += 3
        parts.append((bars, [tuple(raw[at + i * width:at + i * width + 4]) for i in range(count)]))
        at += count * width
    return flags, parts[-1] if flags & HPF_BUDDY else None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayHubPartsSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def blunt(self, samples=None):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        if samples is not None:
            c.card.samples = dict(samples)
        c.pump(1500)
        c.to_bridge("rhythm", [0xCF, 5])        # the Rhythm loads project 6
        c.pump(100)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for i in (3, 4, 5):                     # 08blunt.mod: tracks 4-6 play Buddy Play
            c.rhythm_tap(i)
        c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        return c

    def test_rec_records_a_part_that_saves_and_reloads(self):
        c = self.blunt()
        # The project's parts haven't been read yet (08blunt.mod never brings a Tracks 2-8 slot
        # forward), so the first REC reads them instead of arming: recording first would cancel
        # that read and a later SAVE would lose the saved synth parts.
        c.fm1_tap("REC")
        self.assertEqual(c.fm1_value("hub_part_rec"), 0)
        c.pump(2500)
        c.fm1_tap("REC")
        self.assertEqual(c.fm1_value("hub_part_rec"), 1, c.hub_log_text(30))
        c.rhythm_start()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3)
        c.fm1_key(7, 100)
        c.pump(200)
        c.fm1_key(7, 0)
        c.pump(600)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_buddy_notes"), 1)
        pitch = c.fm1_value("hub_part_buddy_pitch")
        bars = c.fm1_value("hub_part_buddy_bars")

        c.fm1_tap("SAVE")
        for _ in range(1500):
            c.pump(10)
            if len(c.card.written) == 2 and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(len(c.card.written), 2, c.hub_log_text(40))
        slot, name, ok = c.card.written[0]
        self.assertIn("CB Parts 06-0001.wav", name)
        self.assertIn("CB Knobs 06-0001.wav", c.card.written[1][1])
        self.assertTrue(ok)
        flags, buddy = parts_records(c.card.samples[slot][1])
        self.assertTrue(flags & HPF_BUDDY, flags)
        self.assertEqual(buddy[0], 1)
        self.assertEqual([n[1] for n in buddy[1]], [pitch])

        restored = self.blunt(c.card.samples)
        restored.fm1_tap("REC")                 # reads the saved parts
        restored.pump(3000)
        self.assertEqual(restored.fm1_value("hub_part_buddy_notes"), 1, restored.hub_log_text(30))
        self.assertEqual(restored.fm1_value("hub_part_buddy_pitch"), pitch)
        self.assertEqual(restored.fm1_value("hub_part_buddy_bars"), bars)   # the cold reopen keeps the length
        self.assertIn(restored.fm1_value("hub_part_rec"), (0, 4))   # not armed: that REC only read the parts
        self.assertFalse(restored.card.writes)


if __name__ == "__main__":
    unittest.main()
