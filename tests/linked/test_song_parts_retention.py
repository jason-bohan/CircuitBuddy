"""A standalone Parts SAVE must keep the last joined revision (#1014).

Boot the compiled hub on the stock Grid, with no Buddy Play selection. The
card already has two Parts generations when the Rhythm reports its project.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_parts_backup as backup
from chain import build_serve_host
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
from test_song_open_pairing import PARTS_1, PARTS_2, knobs, pair


@unittest.skipIf(backup.target.unicorn is None, "unicorn is not installed")
class SongPartsRetention(unittest.TestCase):
    load = backup.PartsBackup.load
    add_note = staticmethod(backup.PartsBackup.add_note)

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def save(self, first, second=None, bad_crc=()):
        samples = {100: ("100_CB Parts 06-0001.wav", PARTS_1),
                   101: ("101_CB Knobs 06-0001.wav", first),
                   102: ("102_CB Parts 06-0002.wav", PARTS_2)}
        if second is not None:
            samples[103] = ("103_CB Knobs 06-0002.wav", second)
        c = self.load(samples, bad_crc)
        self.assertNotIn((5, 7, 101), c.card.reads, "no prior Knobs observation")
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.add_note(c, 2)
        c.fm1_tap("SAVE")
        c.pump(6500)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3, "keep live edits")
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertFalse(c.card.session)
        return c, samples

    def test_interrupted_joined_save_keeps_older_pair_on_cold_retry(self):
        c, samples = self.save(knobs(91, 1, parts=PARTS_1, slot=100, parts_gen=1))
        self.assertEqual(c.card.written, [(102, "102_CB Parts 06-0003.wav", True)])
        self.assertIn((5, 7, 101), c.card.reads)
        self.assertEqual(c.card.samples[100], samples[100])
        self.assertEqual(c.card.samples[101], samples[101])

    def test_newest_commit_after_a_copy_uses_bytes_instead_of_slot(self):
        # Slot hints came from a different card, before the files moved.
        c, samples = self.save(knobs(91, 1, parts=PARTS_1, slot=102, parts_gen=1),
                               knobs(77, 2, parts=PARTS_2, slot=100, parts_gen=2))
        self.assertIn((5, 7, 103), c.card.reads)
        self.assertEqual(c.card.written, [(100, "100_CB Parts 06-0003.wav", True)])
        self.assertEqual(c.card.samples[102], samples[102])

    def test_newer_unpaired_knobs_do_not_hide_older_commit(self):
        c, samples = self.save(knobs(91, 1, parts=PARTS_1, slot=100, parts_gen=1), knobs(77, 2))
        self.assertIn((5, 7, 103), c.card.reads)
        self.assertIn((5, 7, 101), c.card.reads)
        self.assertEqual(c.card.written, [(102, "102_CB Parts 06-0003.wav", True)])
        self.assertEqual(c.card.samples[100], samples[100])

    def test_legacy_only_keeps_newest_readable_parts(self):
        c, samples = self.save(knobs(91, 1, version=1))
        self.assertIn((5, 7, 101), c.card.reads)
        self.assertEqual(c.card.written, [(100, "100_CB Parts 06-0003.wav", True)])
        self.assertEqual(c.card.samples[102], samples[102])

    def test_duplicate_preset_hashes_abort_even_with_valid_file_crc(self):
        row = ("Blunt", session_row(DEFAULTS))
        c, _ = self.save(knob_file([row, row], version=2, pair=pair(PARTS_1, 100, 1)))
        self.assertEqual(c.card.writes, [])

    def test_unreadable_knobs_or_missing_paired_parts_refuse_rotation(self):
        for bad_crc, paired in (([(5, 7, 101)], PARTS_1), ([], PARTS_1 + b"x")):
            with self.subTest(bad_crc=bad_crc):
                c, samples = self.save(knobs(91, 1, parts=paired, slot=100, parts_gen=1),
                                       bad_crc=bad_crc)
                self.assertEqual(c.card.writes, [])
                self.assertEqual({i: c.card.samples[i] for i in samples}, samples)


if __name__ == "__main__":
    unittest.main()
