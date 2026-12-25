"""Songs Open previous version (SM5 #1014, docs/SONG_OPEN.md).

Each project keeps two Parts generations. Open reads the newest; on a clean
guide result, EDIT picks the older one and SEL twice opens it, with no fall
back to the newest. Compiled FM-1 host on the test hub, shipped Buddy Grid
module, disposable card fixtures (the Open rig in test_hub_song_open.py);
only the tests written here run from this file.
"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_song_open as song_open
from test_hub_rack_save import ENTRY, RACK
from test_hub_song_open import text_hash

REFS = 48      # six assigned-take references of 8 bytes after the rack


def newer_generation(parts_wav, generation, depth):
    """The same parts file saved again: header generation and Track 4's
    Chord depth changed (rack entry 3, byte 2)."""
    data = bytearray(parts_wav)
    at = data.index(b"cbpt")
    size = struct.unpack_from("<I", data, at + 4)[0]
    body = at + 8
    assert data[body:body + 4] == b"CBP1"
    struct.pack_into("<H", data, body + 6, generation)
    data[body + size - REFS - RACK + 3*ENTRY + 2] = depth
    return bytes(data)


class SongOpenPrevious(song_open.HubSongOpen):
    """Pack B has generation 1 (depth 91, 8 notes) and a newer generation 2
    (depth 77, same notes); Pack A only generation 1 (depth 40, 2 notes)."""

    def start(self, older=None):
        c = self.c
        files = self.start_on_pack_a_files()
        name, wav = files[8][2]
        files[8][4] = ("04_CB Parts 06-0002.wav", newer_generation(wav, 2, 77))
        if older is not None:
            files[8][2] = (name, older(wav))
        return files

    def open(self, previous):
        c = self.c
        if previous:
            c.fm1_tap("EDIT"); c.pump(100)       # Previous
            c.fm1_tap("SEL"); c.pump(200)        # asks first
            self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Parts in RAM will be replaced"))
            self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, "still on the result")
        c.fm1_tap("SEL"); c.pump(4000)

    def test_open_reads_the_newest_and_previous_reads_the_older(self):
        c = self.c
        self.start()
        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=False)
        self.assertEqual(c.card.reads[before:], [(5, 8, 4), (5, 8, 3)], "generation 2, then its take")
        self.assertEqual(c.fm1_value("hub_rack_35"), 77)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))

        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=True)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)], "generation 1, then its take")
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertFalse(c.card.writes)

    def test_edit_again_goes_back_to_the_newest(self):
        c = self.c
        self.start()
        self.guide_to_match(8)
        c.fm1_tap("EDIT"); c.pump(100)
        c.fm1_tap("EDIT"); c.pump(100)
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.card.reads[before:], [(5, 8, 4), (5, 8, 3)])
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))

    def test_only_one_generation_changes_nothing(self):
        c = self.c
        self.start()
        self.guide_to_match(8)
        self.open(previous=False)                # pack B's newest is in RAM
        self.guide_to_match(7)                   # pack A has one generation
        before = len(c.card.reads)
        self.open(previous=True)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("No previous version - nothing changed"))
        self.assertNotIn((5, 7, 2), c.card.reads[before:], "no parts file read")
        self.assertFalse(c.card.writes)

    def test_tied_generations_are_not_a_previous_version(self):
        # Pacdot's case on #1201: two saves both named and stamped generation 1.
        c = self.c
        files = self.start()
        name, wav = files[8][2]
        files[8][4] = ("04_CB Parts 06-0001.wav", newer_generation(wav, 1, 77))
        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=True)
        self.assertFalse([r for r in c.card.reads[before:] if r[2] in (2, 4)], "no parts file read")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Saves not ordered - nothing changed"))
        self.assertFalse(c.card.writes)

    def test_a_third_parts_file_is_ambiguous(self):
        # Pacdot's case on #1201: generation 2 plus two different generation 1 files.
        c = self.c
        files = self.start()
        name, wav = files[8][2]
        files[8][6] = ("06_CB Parts 06-0001.wav", newer_generation(wav, 1, 66))
        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=True)
        self.assertFalse([r for r in c.card.reads[before:] if r[2] in (2, 4, 6)], "no parts file read")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Saves not ordered - nothing changed"))
        self.assertFalse(c.card.writes)

    def test_generations_across_the_wrap_keep_their_order(self):
        # 9999 then 0001: 0001 is the newer save, so Previous reads 9999.
        c = self.c
        files = self.start()
        name, wav = files[8][2]
        files[8][2] = ("02_CB Parts 06-9999.wav", newer_generation(wav, 9999, 91))
        files[8][4] = ("04_CB Parts 06-0001.wav", newer_generation(wav, 1, 77))
        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=True)
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))

    def test_unreadable_older_generation_does_not_fall_back(self):
        c = self.c
        self.start(older=lambda wav: wav[:60])   # cut short
        self.guide_to_match(8)
        before = len(c.card.reads)
        self.open(previous=True)
        reads = c.card.reads[before:]
        self.assertIn((5, 8, 2), reads)
        self.assertNotIn((5, 8, 4), reads, "never the newest instead")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version unreadable"))
        self.assertFalse(c.card.writes)


# Only the tests written here run from this file.
for _name in dir(song_open.HubSongOpen):
    if _name.startswith("test_") and _name not in SongOpenPrevious.__dict__:
        setattr(SongOpenPrevious, _name, None)


if __name__ == "__main__":
    unittest.main()
