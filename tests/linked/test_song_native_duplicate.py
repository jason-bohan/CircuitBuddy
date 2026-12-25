"""Songs: Duplicate through the native Save As guide (SM5 #1014, docs/SONG_SELECTION.md).

The Rhythm copies a project by saving it unedited into another slot. On the
guide's first screen EDIT picks Duplicate; the FM-1 then needs the newly listed
destination to be byte-identical to the source (whole-file CRC) and the source
unchanged, else it refuses with "Not an exact copy". The existing SAVE Buddy
copy then gives the copy its own sidecars. Compiled FM-1 host on the test hub,
shipped Buddy Grid, disposable card fixtures; only the tests written here run
from this file.
"""
import shutil
import sys
import unittest
from zlib import crc32
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
import test_hub_song_browser as songs
from rhythm_card import project
from test_hub_song_browser import pattern_offset

PROBES = r"""
    else if(!strcmp(what,"songs_dup")){struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->save.duplicate:-1;}
    else if(!strcmp(what,"songs_save_reason")){struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->save.reason:-1;}"""

MATCH, REFUSED, WAIT = 19, 20, 14     # SG_SAVE_MATCH, SG_SAVE_REFUSED, SG_SAVE_WAIT


class SongNativeDuplicate(songs.HubSongBrowser):

    @classmethod
    def setUpClass(cls):
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_probes(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + PROBES))
            return result

        with patch("shutil.copytree", side_effect=with_probes):
            super().setUpClass()

    def arm_duplicate(self, buddy=False):
        c = self.c
        if buddy:
            from hub_walkthrough import BP_CARD
            from rhythm_card import wav
            from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
            c.card.accept_writes = True
            c.card.samples.update(test_hub_rack_save.HubRackSave.pack_files(7))
            knobs = DEFAULTS.copy(); knobs[0] = 55
            c.card.samples[4] = ("04_CB Knobs 06-0001.wav", knob_file([("Blunt", session_row(knobs))]))
            sample = next(s for s in BP_CARD["samples"] if s["id"] == 80)
            c.card.samples[80] = (sample["name"], wav(sample["pcm"], sample["rate"]))
        rows, files = self.save_guide_fixture(arm_only=True)
        if buddy:
            other = bytearray(project("Other", [0]*8))
            other[8:12] = (1).to_bytes(4, "little")
            files[0] = other
        self.assertEqual(c.fm1_value("songs_dup"), 0, "Save As by default")
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_dup"), 1)
        c.fm1_tap("SEL"); c.pump(3500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), WAIT)
        return rows, files

    def owner_saves(self, rows, files, image):
        """The owner's unedited native SAVE into the first free slot (1)."""
        c = self.c
        rows[1] = "Copy"; files[1] = image
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1200)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
        c.fm1_tap("SEL"); c.pump(4500)

    def test_an_exact_copy_is_verified_without_writing(self):
        c = self.c
        start = len(c.hub_log)
        rows, files = self.arm_duplicate()
        self.owner_saves(rows, files, bytes(files[5]))
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), MATCH, c.hub_log_text(20))
        self.assertIn((3, 7, 1), c.card.reads)
        self.assertFalse(c.card.writes)
        self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc) for m in self.requests(start)),
                         "no Program Change or transport")

    def test_an_edited_destination_is_not_a_duplicate(self):
        c = self.c
        rows, files = self.arm_duplicate()
        edited = bytearray(files[5])
        edited[pattern_offset(0, 0) + 3*8 + 2] = 1     # the Save As step edit
        self.owner_saves(rows, files, edited)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), REFUSED)
        self.assertEqual(c.fm1_value("songs_save_reason"), 8, "Not an exact copy")
        c.fm1_tap("SAVE"); c.pump(300)
        self.assertFalse(c.card.writes, "no Buddy copy from a refused guide")

    def test_a_change_elsewhere_in_the_file_is_not_a_duplicate(self):
        c = self.c
        rows, files = self.arm_duplicate()
        changed = bytearray(files[5])
        changed[0x28CEC] ^= 1                           # a sample slot byte, no step mask
        self.owner_saves(rows, files, changed)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), REFUSED)
        self.assertEqual(c.fm1_value("songs_save_reason"), 8)

    def test_edit_goes_back_to_save_as(self):
        c = self.c
        self.save_guide_fixture(arm_only=True)
        c.fm1_tap("EDIT"); c.pump(100)
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_dup"), 0)

    def test_the_copy_gets_its_own_buddy_sidecars(self):
        c = self.c
        rows, files = self.arm_duplicate(buddy=True)
        original = dict(c.card.samples)
        self.owner_saves(rows, files, bytes(files[5]))
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), MATCH)
        c.fm1_tap("SAVE"); c.pump(200)
        self.assertFalse(c.card.writes, "separate confirmation before copying")
        c.fm1_tap("SEL"); c.pump(8500)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1, c.hub_log_text(40))
        slots = [slot for slot, name, ok in c.card.written]
        self.assertEqual([name for slot, name, ok in c.card.written],
                         [f"{slots[0]:02}_CB Parts 02-0001.wav", f"{slots[1]:02}_CB Knobs 02-0001.wav"])
        self.assertEqual(c.card.samples[slots[0]][1], original[2][1])
        self.assertEqual(c.card.samples[slots[1]][1], original[4][1])
        self.assertTrue(all(c.card.samples[k] == v for k, v in original.items()), "source files kept")


    def open_copy_title(self):
        c = self.c
        c.fm1_tap("SAVE"); c.pump(200)
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 0, "still awaiting copy confirmation")
        c.fm1_tap("SEL"); c.pump(8500)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertEqual(len(c.card.written), 2)
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)

    def test_name_duplicate_without_reopening_browser(self):
        c = self.c
        source = bytearray(project("Source", [0]*8))
        source[8:12] = (1).to_bytes(4, "little")
        source[pattern_offset(0,0)+3*8+2] = 0
        c.card.samples[110] = ("110_CB Title 06-0001.wav", self.title_wave(7,5,"Original",source))
        rows, files = self.arm_duplicate(buddy=True)
        self.assertEqual(source, files[5])
        self.owner_saves(rows, files, bytes(files[5]))
        self.open_copy_title()
        before = dict(c.card.samples)
        c.fm1_tap("SEL"); c.fm1_tap("HOME"); c.pump(150)
        self.assertEqual(c.card.samples, before)
        c.fm1_turn("K4", -1); c.pump(100)
        c.fm1_tap("SAVE"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1, "empty name")
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(len(c.card.written), 3, c.hub_log_text(10))
        self.assertTrue(all(c.card.samples[k] == v for k,v in before.items()))
        slot, name, ok = c.card.written[-1]
        self.assertTrue(ok)
        self.assertIn("CB Title 02-0001.wav", name)
        raw = c.card.samples[slot][1]
        self.assertEqual(raw[49:52], bytes([7,1,1]))
        self.assertEqual(raw[56:57], b"A")
        self.assertIn((5,7,slot), c.card.reads)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 0, "writer result replaces preflight")
        c.fm1_tap("SEQ"); c.pump(200)
        self.open_songs()
        c.fm1_turn("K2", 1); c.pump(7000)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        self.assertEqual(c.fm1_value("songs_name_hash"), songs.title_hash("A"))
        c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), songs.title_hash("Original"))

    def test_name_save_as_binds_changed_destination(self):
        c = self.c
        _, files = self.copy_fixture()
        self.open_copy_title()
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(len(c.card.written), 3)
        slot, name, ok = c.card.written[-1]
        self.assertIn("CB Title 02-0001.wav", name)
        self.assertTrue(ok)
        self.assertNotEqual(crc32(files[1]), crc32(files[5]))
        self.assertEqual(c.card.samples[slot][1][52:56], crc32(files[1]).to_bytes(4,"little"))

    def test_name_copy_does_not_replace_intervening_title(self):
        c = self.c
        _, files = self.copy_fixture()
        self.open_copy_title()
        c.card.samples[110] = ("110_CB Title 02-0001.wav", self.title_wave(7,1,"Other",files[1]))
        before = dict(c.card.samples)
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(len(c.card.written), 2)

    def test_name_copy_refuses_replaced_destination(self):
        c = self.c
        _, files = self.copy_fixture()
        self.open_copy_title()
        before = dict(c.card.samples)
        files[1][pattern_offset(0,0)+2] ^= 1
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(7000)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 3)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(len(c.card.written), 2)


# Only the tests written here run from this file.
for _name in dir(songs.HubSongBrowser):
    if _name.startswith("test_") and _name not in SongNativeDuplicate.__dict__:
        setattr(SongNativeDuplicate, _name, None)


if __name__ == "__main__":
    unittest.main()
