"""SM8 (#1017): cold recall of a Duplicate named on the FM-1.

Use the compiled host and shipped Grid on a synthetic card. The owner's
native SAVE is modelled by copying the source bytes. The FM-1 writes the
Buddy files and title itself. Only committed files survive the host restart.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_song_native_duplicate as duplicate
from chain import Chain
from test_hub_song_browser import FILES
from test_kit_chain import CARD, title_hash


class SongManagerCopyReopen(duplicate.SongNativeDuplicate):
    def duplicate_and_name(self, interrupt=False):
        c = self.c
        rows, files = self.arm_duplicate(buddy=True)
        c.card.samples[110] = ("110_CB Title 06-0001.wav", self.title_wave(7, 5, "Original", files[5]))
        self.owner_saves(rows, files, bytes(files[5]))
        self.open_copy_title()
        committed = dict(c.card.samples)
        parts_slot = c.card.written[0][0]
        cut = []
        if interrupt:
            answer = c.card.answer

            def stop_at_rename(msg):
                if cut or msg[:8] == FILES + [0x07]:
                    cut.append(msg)
                    return []
                return answer(msg)

            c.card.answer = stop_at_rename

        c.fm1_tap("SEL")  # insert A
        c.fm1_tap("SAVE"); c.pump(7000)
        if interrupt:
            self.assertTrue(cut, "title transfer reached rename")
            self.assertEqual(c.card.samples, committed)
        else:
            self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
            self.assertEqual(len(c.card.written), 3)
        samples = dict(c.card.samples)
        c.close()

        # Start on the source with a fresh FM-1 and no old card session.
        self.c = c = Chain(self.host, {}, card=CARD, hub=True, hub_project=False)
        self.addCleanup(c.close)
        c.card.projects = {slot: (name, bytes(files[slot])) for slot, name in rows.items()}
        c.card.samples = samples
        c.pump(1800)
        c.rhythm.apply_project(5); c._hub_in([0xcf, 5]); c.pump(1200)
        c._hub_in([0xfc]); c.pump(100)
        self.open_songs()
        c.fm1_turn("K2", 1); c.pump(7000)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        return parts_slot

    def test_cold_open_named_duplicate(self):
        parts_slot = self.duplicate_and_name()
        c = self.c
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("A"))
        self.assertEqual(c.fm1_value("songs_project"), 1)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 2)
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(7)
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertEqual(c.card.reads[before:], [(5, 7, parts_slot), (5, 7, 3)],
                         "destination Parts, then the shared take")
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.fm1_value("hub_rack_35"), 40)
        self.assertFalse(c.card.writes)

    def test_cut_before_title_rename_lists_only_original(self):
        parts_slot = self.duplicate_and_name(interrupt=True)
        c = self.c
        self.assertIn("CB Parts 02-", c.card.samples[parts_slot][0])
        self.assertEqual(c.fm1_value("songs_total"), 1)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Original"))
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertFalse(c.card.writes)


for _name in dir(duplicate.SongNativeDuplicate):
    if _name.startswith("test_") and _name not in SongManagerCopyReopen.__dict__:
        setattr(SongManagerCopyReopen, _name, None)


if __name__ == "__main__":
    unittest.main()
