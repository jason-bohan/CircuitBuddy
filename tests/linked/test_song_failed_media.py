"""Keep failed K2 All media evidence through the Songs Open guide (#1016).

Compiled FM-1, shipped Rhythm module and disposable card fixture. The guide
must not promote an incomplete scan into a verified CRC baseline, nor erase
its negative evidence. The user may deliberately Open anyway, without writes.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_song_open as song_open
from rhythm_card import project
from rhythm_project_format import pattern_offset


class SongFailedMedia(song_open.HubSongOpen):
    def inspect(self, bad, scan=True):
        c = self.c
        native = bytearray(project("Same", [7] * 8))
        native[8:12] = (1).to_bytes(4, "little")
        at = pattern_offset(7, 7) + 31 * 8
        native[at+2], native[at+5] = 32, 99
        audio = bytearray(song_open.KICK)
        samples = {7: bytearray(audio), 99: bytearray(audio)}
        if bad:
            samples[7][28] ^= 1  # invalid byte rate; ordinary filename unchanged
        entries, fetch = c.card.entries, c.card.file

        def listing(kind, pack):
            if (kind, pack) == (5, 12):
                return [(7, "Kit.wav"), (99, "Flip.wav")]
            return entries(kind, pack)

        def read(kind, pack, slot):
            if (kind, pack, slot) == (3, 12, 1):
                return bytes(native)
            if (kind, pack) == (5, 12):
                return bytes(samples[slot]) if slot in samples else None
            return fetch(kind, pack, slot)

        c.card.entries, c.card.file = listing, read
        self.select_global_native_row()
        c.fm1_tap("EDIT"); c.pump(1800)
        if scan:
            c.fm1_turn("K2", 1); c.pump(100)
            self.scan(1 if bad else 2)
        return samples

    def scan(self, valid):
        c = self.c
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_scan_total"), 2)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), valid)
        self.assertEqual(c.fm1_value("songs_test_scan_skips"), 0)

    def verify_guide(self):
        c = self.c
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
        c.fm1_tap("SEL"); c.pump(3500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)

    def test_invalid_wav_receipt_requires_deliberate_open_anyway(self):
        c = self.c
        self.inspect(bad=True)
        self.verify_guide()
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), -1, "failed scan is not a valid baseline")
        self.assertEqual(c.fm1_value("songs_open_diff"), 1)
        self.assertEqual(c.fm1_value("songs_open_diff_item0"), song_open.text_hash("PCM 7 check failed"))
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(len(c.card.reads), before)
        self.assertFalse(c.card.writes)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertNotEqual(c.fm1_value("songs_open_status"), song_open.text_hash("Song opened"))
        self.assertFalse(c.card.writes)

    def test_valid_scan_replaces_bad_receipt(self):
        c = self.c
        samples = self.inspect(bad=True)
        samples[7][28] ^= 1
        self.scan(2)  # deliberate fresh K2 scan replaces the failed result
        self.verify_guide()
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), 2)
        self.assertEqual(c.fm1_value("songs_open_diff"), 0)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertFalse(c.card.writes)

    def test_no_optional_scan_does_not_invent_failed_receipt(self):
        c = self.c
        self.inspect(bad=True, scan=False)
        self.verify_guide()
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), -1)
        self.assertEqual(c.fm1_value("songs_open_diff"), 0)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertFalse(c.card.writes)


# Reuse the rig and probes, not the inherited test cases.
for _name in dir(song_open.HubSongOpen):
    if _name.startswith("test_") and _name not in SongFailedMedia.__dict__:
        setattr(SongFailedMedia, _name, None)

if __name__ == "__main__":
    unittest.main()
