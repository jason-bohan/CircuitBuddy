"""Standalone Parts SAVE keeps the last complete Parts + Knobs revision (#1014).

Pacdot's reproduction (#1014 comment 8080574071): a joined SAVE A wrote Parts
100 and Knobs 101; SAVE B wrote Parts 102 and stopped before its knobs. A
fresh FM-1 that never chose a Buddy Play track has read no knob file, so a
plain Parts SAVE used to rotate over Parts 100, the only Parts that A's knob
file names. SAVE now reads the newest knob file's record from the card first,
overwrites the uncommitted Parts 102 instead, and refuses if that record
can't be read. See docs/SONG_OPEN.md.
"""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_parts_save_target as target
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
from test_hub_parts_format_compat import part_file
from test_hub_track8_ownership import text_hash

A_PARTS = part_file(2, 1)
B_PARTS = part_file(2, 2)


def knobs_naming(parts, slot, gen, version=2):
    record = bytes([1, slot]) + struct.pack("<HII", gen, len(parts), zlib.crc32(parts))
    return knob_file([("Blunt", session_row(DEFAULTS.copy()))], gen=1, version=version,
                     pair=record if version == 2 else bytes(12))


class PartsSavePin(target.PartsSaveTarget):
    def card_after_interrupted_save(self, c, knob_version=2):
        """Project 5 (file number 06): A complete, B's Parts without knobs."""
        c.card.samples[100] = ("100_CB Parts 06-0001.wav", A_PARTS)
        c.card.samples[101] = ("101_CB Knobs 06-0001.wav", knobs_naming(A_PARTS, 100, 1, knob_version))
        c.card.samples[102] = ("102_CB Parts 06-0002.wav", B_PARTS)

    def save(self, c):
        start = len(c.card.written)
        c.fm1_tap("SAVE")
        idle = 0
        for _ in range(900):
            c.pump(20)
            busy = c.fm1_value("direct_job") != 0 or c.card.session
            idle = 0 if busy else idle + 1
            if idle >= 40:
                break
        return c.card.written[start:]

    def test_plain_parts_save_overwrites_the_uncommitted_parts(self):
        c = self.rig()
        self.card_after_interrupted_save(c)
        written = self.save(c)
        self.assertEqual(written, [(102, "102_CB Parts 06-0003.wav", True)], c.hub_log_text(30))
        self.assertEqual(c.card.samples[100][1], A_PARTS, "A's last complete Parts survive")
        self.assertIn((5, c.card.pack, 101), c.card.reads, "the knob record was read")

    def test_unreadable_knob_file_refuses_the_rotation(self):
        c = self.rig()
        self.card_after_interrupted_save(c)
        c.card.bad_crc.add((5, c.card.pack, 101))
        written = self.save(c)
        self.assertEqual(written, [], "nothing written when the last complete pair can't be told")
        self.assertEqual(c.card.samples[100][1], A_PARTS)
        self.assertEqual(c.card.samples[102][1], B_PARTS)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Knob file unreadable: parts not saved"))

    def test_old_knob_file_keeps_the_usual_rotation(self):
        """A version 1 knob file names no Parts: rotation is as before."""
        c = self.rig()
        self.card_after_interrupted_save(c, knob_version=1)
        written = self.save(c)
        self.assertEqual(written, [(100, "100_CB Parts 06-0003.wav", True)])


for _name in dir(target.PartsSaveTarget):
    if _name.startswith("test_") and _name not in PartsSavePin.__dict__:
        setattr(PartsSavePin, _name, None)


if __name__ == "__main__":
    unittest.main()
