"""Check legacy v1 records align with Track 3, not the new Track 2 in v2."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CARD  # noqa: E402


def part_file(version, generation):
    """Original CBP1 layout: a valid 48 kHz WAV, two sections, numbered tracks."""
    body = bytearray(b"CBP1" + bytes([version, 1]) + struct.pack("<H", generation))
    for section in range(2):
        for track in range(3 if version == 1 else 2, 9):
            pitch = {2: 55, 3: 60}.get(track)
            body += struct.pack("<BH", 1, int(pitch is not None))
            if pitch is not None:
                body += bytes([0, pitch + 7 * section, 96, 5])
    wave = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
            + b"cbpt" + struct.pack("<I", len(body)) + body + bytes(len(body) & 1)
            + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(wave)) + wave


class PartsFormatCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def read(self, version):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples[2] = ("02_CB Parts 06-0001.wav", part_file(version, 1))
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(3000)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("hub_focus"), 2)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1 if version == 1 else 2)
        c.rhythm_start()
        c.pump(200)
        c.rhythm_press(13)
        c.pump(100)
        c.rhythm_pad(1)
        c.pump(80)
        c.rhythm_pad(1, 0)
        c.rhythm_press(13, False)
        c.pump(2300)
        self.assertEqual(c.fm1_value("hub_part_section"), 2)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 67)
        c.rhythm_stop()
        c.pump(300)
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(300)
        self.assertEqual(c.fm1_value("hub_focus"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), -1 if version == 1 else 62)
        self.assertEqual(c.card.writes, [])

    def test_legacy_v1(self):
        self.read(1)

    def test_current_v2(self):
        self.read(2)


if __name__ == "__main__":
    unittest.main()
