"""SM7 native restore: the FM-1 loads the song's saved project on the Rhythm (#1016).

Jason chose (2026-12-25) that Open brings back the Rhythm's own project. On the
Songs guide's project step the owner picks only the pack; SEL arms the load
(unsaved Rhythm edits are lost), a second SEL sends the stock channel 16 Program
Change for the song's slot, and the guide goes on only once the Rhythm reports
the load (Buddy Grid's AF 67 load count, or a low Program Change back).

Compiled FM-1 host on the test hub, shipped Buddy Grid module, the stand-in's
Program Change Rx model (tools/rhythm_standin.py). Reuses the Open rig; only
the tests written here run from this file. See docs/SONG_OPEN.md.
"""
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_song_browser as songs
import test_hub_song_open as song_open
from test_hub_song_open import text_hash


PROBES = r"""
    else if(!strcmp(what,"songs_load"))*got=so_open.load;"""


class HubSongLoad(song_open.HubSongOpen):
    """The Open rig, without re-running the browser's or Open's own tests."""

    @classmethod
    def setUpClass(cls):
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_load_probes(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + PROBES))
            return result

        with patch("shutil.copytree", side_effect=with_load_probes):
            super().setUpClass()

    def setUp(self):
        super().setUp()
        self.c.rhythm.program_change_rx, self.c.rhythm.program_change_echo = True, False
        self.c.rhythm.load_accepted = True

    def guide_to_project_step(self, pack=8, playing_slot=2):
        """The Rhythm plays another project (slot 2) in pack A; the owner
        follows the guide to pack B's project step and selects nothing."""
        c = self.c
        self.two_packs()
        c.rhythm.pack = c.card.pack = 7
        c.rhythm.apply_project(playing_slot)
        c._hub_in([0xcf, playing_slot])
        c.pump(3000)
        self.open_songs()
        self.search_all()
        if pack == 8:
            c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), pack)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1,
                         f"Songs error {c.fm1_value('songs_error')}")
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(pack)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2, "project step")
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 255)
        c.pump(1500)   # Buddy Grid's next AF 67: the baseline load count

    def program_changes(self, start):
        return [m for m in self.requests(start) if m and m[0] == 0xcf]

    def test_sel_loads_the_saved_project_then_opens(self):
        c = self.c
        self.guide_to_project_step()
        applies, start = c.rhythm.applies, len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_load"), 1, "first SEL only arms (edits lost warning)")
        self.assertEqual(self.program_changes(start), [])
        self.assertEqual(c.rhythm.applies, applies)
        c.fm1_tap("SEL"); c.pump(3500)
        self.assertEqual(self.program_changes(start), [[0xcf, 5]], "one instant Program Change")
        sent = self.requests(start)
        before_pc = sent[:sent.index([0xcf, 5])]
        self.assertEqual(before_pc[-1], [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x49, 0xF7],
                         "sent right after a fresh settings query (the pack check)")
        self.assertEqual(c.rhythm.applies, applies + 1)
        self.assertEqual(c.fm1_value("songs_load"), 0)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5,
                         "the load counts as the owner's selection: recheck, then a match")
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)], "pack B's parts and take")
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(len(self.program_changes(start)), 1, "Open itself sends nothing more")
        self.assertFalse(any(m and m[0] in (0xfa, 0xfb, 0xfc) for m in self.requests(start)))
        self.assertFalse(c.card.writes)

    def test_pack_changed_on_the_rhythm_before_the_send_loads_nothing(self):
        """Pacdot's review: the owner switches packs on the Rhythm between the
        arm and the second SEL, with no notice the FM-1 sees. The Program
        Change names only a slot, so the fresh settings reply must name the
        guide's pack before anything is sent."""
        c = self.c
        self.guide_to_project_step()
        start, applies = len(c.hub_log), c.rhythm.applies
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_load"), 1)
        c.rhythm.pack = c.card.pack = 7
        c.fm1_tap("SEL"); c.pump(4500)
        self.assertIn([0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x49, 0xF7], self.requests(start),
                      "a fresh settings query before any send")
        self.assertEqual(self.program_changes(start), [], "no Program Change into pack A")
        self.assertEqual(c.rhythm.applies, applies)
        self.assertEqual(c.fm1_value("songs_load"), 0)
        self.assertFalse(c.card.writes)

    def test_pack_changed_during_the_baseline_wait_loads_nothing(self):
        """Pacdot's delayed path: no AF 67 arrives, so the send waits for the
        baseline; the pack switch happens during that wait."""
        c = self.c
        hub_in = c._hub_in

        def no_beacon(msg):
            if len(msg) == 3 and list(msg[:2]) == [0xAF, 67]:
                return
            hub_in(msg)

        with patch.object(c, "_hub_in", side_effect=no_beacon):
            self.guide_to_project_step()
            start, applies = len(c.hub_log), c.rhythm.applies
            c.fm1_tap("SEL"); c.pump(300)
            self.assertEqual(c.fm1_value("songs_load"), 1)
            c.fm1_tap("SEL"); c.pump(100)
            self.assertEqual(c.fm1_value("songs_load"), 2, "waiting for a baseline")
            self.assertEqual(self.program_changes(start), [])
            c.rhythm.pack = c.card.pack = 7
            c.pump(4500)
        self.assertIn([0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x49, 0xF7], self.requests(start))
        self.assertEqual(self.program_changes(start), [], "the pack check gates the delayed send too")
        self.assertEqual(c.rhythm.applies, applies)

    def test_low_program_change_alone_does_not_confirm(self):
        """The Renode 7474 sent no Program Change back, so one arriving after a
        rejected load is no proof of it."""
        c = self.c
        c.rhythm.load_accepted = False
        self.guide_to_project_step()
        start, reads = len(c.hub_log), len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        c.fm1_tap("SEL"); c.pump(150)
        self.assertEqual(self.program_changes(start), [[0xcf, 5]])
        c._hub_in([0xcf, 5]); c.pump(4000)
        self.assertEqual(c.rhythm.slot, 2)
        self.assertNotEqual(c.fm1_value("songs_test_guide_stage"), 5, "never a match from the Program Change alone")
        self.assertNotEqual(c.fm1_value("songs_open_status"), text_hash("Project loaded on Rhythm"))
        self.assertNotIn((3, 8, 5), c.card.reads[reads:], "no recheck read of pack B's project")

    def test_rejected_load_is_not_confirmed(self):
        """Renode 7474, 2026-12-25: a rejected load still moves the load count
        (Buddy Grid's AF 67 changes), but the slot word keeps the old project."""
        c = self.c
        c.rhythm.load_accepted = False
        self.guide_to_project_step()
        applies, start, reads = c.rhythm.applies, len(c.hub_log), len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        c.fm1_tap("SEL"); c.pump(4500)
        self.assertEqual(self.program_changes(start), [[0xcf, 5]])
        self.assertEqual(c.rhythm.applies, applies + 1, "the load count moved")
        self.assertEqual(c.rhythm.slot, 2, "the Rhythm stayed on its project")
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 2)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2, "not confirmed")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("No load seen - Program Change Rx?"))
        self.assertEqual(c.card.reads[reads:], [], "no recheck")

    def test_reload_of_the_current_project_asks_the_owner(self):
        """Already on the song's slot: a reload can't be told from a rejected
        request, so the owner checks the Rhythm and confirms."""
        c = self.c
        self.guide_to_project_step(playing_slot=5)
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(300)
        c.fm1_tap("SEL"); c.pump(3500)
        self.assertEqual(self.program_changes(start), [[0xcf, 5]])
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2, "waits for SEL Confirm")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Reload sent - check Rhythm, SEL"))
        c.fm1_tap("SEL"); c.pump(2500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(len(self.program_changes(start)), 1)

    def test_without_program_change_rx_nothing_loads(self):
        c = self.c
        c.rhythm.program_change_rx = False
        self.guide_to_project_step()
        applies, start, reads = c.rhythm.applies, len(c.hub_log), len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        c.fm1_tap("SEL"); c.pump(4500)
        self.assertEqual(self.program_changes(start), [[0xcf, 5]])
        self.assertEqual(c.rhythm.applies, applies)
        self.assertEqual(c.fm1_value("songs_load"), 0)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("No load seen - Program Change Rx?"))
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2, "back to the project step")
        self.assertEqual(c.card.reads[reads:], [], "no recheck without a load")

    def test_owner_selecting_by_hand_drops_the_armed_load(self):
        c = self.c
        self.guide_to_project_step()
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_load"), 1)
        c.rhythm.apply_project(5); c.pump(1500)   # the owner taps the project on the Rhythm
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        self.assertEqual(c.fm1_value("songs_load"), 0, "no reload on top of the owner's load")
        c.fm1_tap("SEL"); c.pump(2500)   # SEL Confirm, as before
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(self.program_changes(start), [])


# Inherited browser and Open tests run from their own files, not here.
for _base in (songs.HubSongBrowser, song_open.HubSongOpen):
    for _name in dir(_base):
        if _name.startswith("test_") and _name not in HubSongLoad.__dict__:
            setattr(HubSongLoad, _name, None)
del _base   # a module-level TestCase would be collected again from this file


if __name__ == "__main__":
    unittest.main()
