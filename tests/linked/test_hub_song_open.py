"""SM7 one-step Open at the end of the Songs manual guide (#1016).

Compiled FM-1 host on the test hub, shipped Buddy Grid module, disposable
card fixtures. Reuses the Songs browser rig and its test probes; only the
tests written here run from this file. See docs/SONG_OPEN.md.
"""
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
import test_hub_song_browser as songs
from rhythm_card import project


PROBES = r"""
    else if(!strcmp(what,"songs_open_diff")){
        struct song_native_deps *d=sb_deps(sb());*got=sb_guide(d)?(int)so_diff_count(d,sb_guide(d)):-1;
    }
    else if(!strcmp(what,"songs_open_diff_view"))*got=so_open.diff;
    else if(!strcmp(what,"songs_open_pending"))*got=so_open.pending;
    else if(!strcmp(what,"songs_open_status")){
        uint32_t h=0;for(const char *p=direct.status?direct.status:"";*p;p++)h=31u*h+(uint8_t)*p;*got=(int)(h&0x7fffffffu);
    }
    else if(!strncmp(what,"songs_open_diff_item",20) && what[20]>='0' && what[20]<='9' && !what[21]){
        struct song_native_deps *d=sb_deps(sb());struct sb_manual_guide *g=sb_guide(d);*got=-1;
        if(g && so_diff_count(d,g)>(unsigned)(what[20]-'0')){
            char line[32];so_diff_item(d,g,what[20]-'0',line);
            uint32_t h=0;for(const char *p=line;*p;p++)h=31u*h+(uint8_t)*p;*got=(int)(h&0x7fffffffu);
        }
    }"""


KICK = bytes.fromhex("524946462800000057415645666d7420100000000100010080bb00000077010002001000646174610400000000000000")


def text_hash(text):
    h = 0
    for ch in text.encode():
        h = (31*h + ch) & 0xffffffff
    return h & 0x7fffffff


class HubSongOpen(songs.HubSongBrowser):
    """The browser rig, without re-running the browser's own tests."""

    @classmethod
    def setUpClass(cls):
        # The browser rig adds its probes inside its own copytree wrapper;
        # this wrapper runs first and adds the Open probes beside them.
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_open_probes(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + PROBES))
            return result

        with patch("shutil.copytree", side_effect=with_open_probes):
            super().setUpClass()

    def two_packs(self):
        """Pack A and Pack B: the same native title, slot and bytes, but
        different Buddy racks, part counts and takes (as in the browser's
        guide-then-recall test)."""
        c = self.c
        c.card.packs = {7: "Pack A", 8: "Pack B"}
        files = {pack: test_hub_rack_save.HubRackSave.pack_files(pack) for pack in (7, 8)}
        for pack in files:   # the native project's sample (PCM 0), so a K2 All scan is complete
            files[pack][0] = ("00_Kick.wav", KICK)
        native = bytearray(project("Same title", [0]*8))
        native[8:12] = (1).to_bytes(4, "little")
        projects = {pack: bytes(native) for pack in files}

        def entries(kind, pack):
            if kind == 2: return sorted(c.card.packs.items())
            if kind == 3 and pack in projects: return [(5, "Same title")]
            if kind == 5 and pack in files:
                return sorted((slot, value[0]) for slot, value in files[pack].items())
            return []

        def file(kind, pack, slot):
            if kind == 3 and slot == 5: return projects.get(pack)
            if kind == 5: return files.get(pack, {}).get(slot, (None, None))[1]
            return None

        c.card.entries, c.card.file = entries, file
        return files

    def start_on_pack_a_files(self):
        c = self.c
        files = self.two_packs()
        c.rhythm.pack = c.card.pack = 7
        c.rhythm.apply_project(5)
        c._hub_in([0xcf, 5])
        c.pump(3000)
        return files

    def start_on_pack_a(self):
        """Pack A's project is applied, but no Buddy track has been in
        front yet, so its recall is still waiting (today's behaviour)."""
        c = self.c
        self.two_packs()
        c.rhythm.pack = c.card.pack = 7
        c.rhythm.apply_project(5)
        c._hub_in([0xcf, 5])
        c.pump(3000)
        self.assertEqual(c.fm1_value("hub_focus"), 0)
        self.assertNotIn((5, 7, 2), c.card.reads, "recall waits for a track")

    def guide_to_match(self, pack):
        """Songs → All packs → row → Inspect → Guide, owner selects, SEL."""
        c = self.c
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
        c.rhythm.apply_project(5); c.pump(1500)
        c.rhythm.apply_project(5); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, "guide ends in a match")

    def test_sel_open_recalls_whole_buddy_song_without_a_track_pick(self):
        c = self.c
        self.start_on_pack_a()
        for pack, depth, notes, frames in ((8, 91, 8, 441), (7, 40, 2, 221)):
            with self.subTest(pack=pack):
                start = len(c.hub_log)
                self.guide_to_match(pack)
                before = len(c.card.reads)
                focus = c.fm1_value("hub_focus")
                c.fm1_tap("SEL"); c.pump(4000)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
                # Cold (pack 8): no Buddy track was ever in front, so only
                # Open can start this recall. Warm (back to 7): A -> B -> A.
                self.assertEqual(c.fm1_value("hub_focus"), focus, "Open picks no track")
                self.assertEqual(c.card.reads[before:], [(5, pack, 2), (5, pack, 3)],
                                 "the pack's parts file, then its take, read once")
                self.assertEqual(c.fm1_value("track_kind3"), 3)
                self.assertEqual(c.fm1_value("track_kind4"), 6)
                self.assertEqual(c.fm1_value("hub_rack_35"), depth)
                self.assertEqual(c.fm1_value("hub_part_notes"), notes)
                self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
                # The take already sits in Track 4's clip: bringing the
                # Resample track to the front reads nothing more.
                test_hub_rack_save.HubRackSave.focus_resample(c)
                self.assertEqual(c.card.reads[before:], [(5, pack, 2), (5, pack, 3)])
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_playing"), 0)
                self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc)
                                     for m in self.requests(start)),
                                 "Open sends no Program Change or transport")
                self.assertFalse(c.card.writes)

    def test_open_waits_for_a_track_without_sel(self):
        """Leaving the guide with HOME keeps today's deferred recall."""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        before = len(c.card.reads)
        c.fm1_tap("HOME"); c.pump(3000)
        self.assertEqual(c.card.reads[before:], [])
        self.assertNotEqual(c.fm1_value("hub_rack_35"), 91)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)

    def test_open_refused_when_project_changed_after_match(self):
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        before = len(c.card.reads)
        c.rhythm.apply_project(6); c._hub_in([0xcf, 6]); c.pump(300)
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertNotIn((5, 8, 2), c.card.reads[before:])
        self.assertNotEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertFalse(c.card.writes)

    def test_open_while_playing_waits_for_stop(self):
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        c.fm1_tap("SEL"); c._hub_in([0xfa]); c.pump(1500)
        self.assertNotEqual(c.fm1_value("hub_rack_35"), 91, "no recall while playing")
        c._hub_in([0xfc]); c.pump(4000)
        self.assertEqual(c.fm1_value("hub_rack_35"), 91, "the Open finishes after Stop")
        self.assertFalse(c.card.writes)


    def guide_with_changed_files(self, change):
        """The browser's sample fixture (pack 12, project 2: PCM 7 and a
        Flip on PCM 99), K2 All scan, then the guide with one file changed
        between the owner's selection and the recheck."""
        c = self.c
        native, samples = self.guide_pcm_fixture()
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
        change(native, samples)
        c.fm1_tap("SEL"); c.pump(3500)
        return native, samples

    def test_what_differs_lists_each_changed_sample(self):
        c = self.c
        def change(native, samples):
            samples[99][-1] ^= 1
            samples[7][-2] ^= 1
        self.guide_with_changed_files(change)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(c.fm1_value("songs_open_diff"), 2)
        self.assertEqual(c.fm1_value("songs_open_diff_item0"), text_hash("PCM 7 changed"))
        self.assertEqual(c.fm1_value("songs_open_diff_item1"), text_hash("PCM 99 changed"))
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 0)
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1)
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 0)
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1, "first SEL shows the list")
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(c.card.reads[before:], [])
        self.assertFalse(c.card.writes)

    def test_open_anyway_restores_parts_and_leaves_a_changed_take_empty(self):
        c = self.c
        files = self.start_on_pack_a_files()
        self.open_songs()
        self.search_all()
        c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 8)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        c.fm1_turn("K2", 1); c.pump(100)
        c.fm1_tap("SEL"); c.pump(4000)          # K2 All: samples, archives, takes
        self.assertEqual(c.fm1_value("songs_test_scan_skips"), 0, "complete scan")
        self.assertEqual(c.fm1_value("songs_test_takes"), 256 + 1, "one take, matching")
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(8)
        c.rhythm.apply_project(5); c.pump(1500)
        c.rhythm.apply_project(5); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        # Pack B's take changes on the card (same name and length).
        name, take = files[8][3]
        changed = bytearray(take); changed[-1] ^= 1
        files[8][3] = (name, bytes(changed))
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(c.fm1_value("songs_open_diff"), 1)
        self.assertEqual(c.fm1_value("songs_open_diff_item0"), text_hash("Takes differ: 1"))
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(200)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open anyway leaves Songs")
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.fm1_value("take_frames"), 0, "the changed take stays empty")
        self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc) for m in self.requests(start)))
        self.assertFalse(c.card.writes)

    def test_what_differs_names_a_changed_saved_project(self):
        c = self.c
        def change(native, samples):
            native[20] ^= 1
        self.guide_with_changed_files(change)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 6)
        self.assertEqual(c.fm1_value("songs_open_diff"), 1)
        self.assertEqual(c.fm1_value("songs_open_diff_item0"), text_hash("Saved project file changed"))
        self.assertFalse(c.card.writes)

    def test_missing_sample_is_listed_and_open_anyway_still_opens(self):
        """Pack B's project names a sample slot with no file on the card
        (missing since before Inspect, so no recheck can see it change).
        The guide still matches, but Open is not clean: What differs names
        the slot, and the second SEL opens B's parts anyway."""
        c = self.c
        self.start_on_pack_a()
        native = bytearray(project("Same title", [0, 120] + [0]*6))
        native[8:12] = (1).to_bytes(4, "little")
        file = c.card.file
        c.card.file = lambda kind, pack, slot: bytes(native) if (kind, pack, slot) == (3, 8, 5) else file(kind, pack, slot)
        self.guide_to_match(8)
        self.assertEqual(c.fm1_value("songs_open_diff"), 1)
        self.assertEqual(c.fm1_value("songs_open_diff_item0"), text_hash("PCM 120 missing"))
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1, "first SEL shows the list")
        self.assertEqual(c.card.reads[before:], [])
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertIn((5, 8, 2), c.card.reads, "B's parts file")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened - 1 item differs"))
        self.assertFalse(c.card.writes)

    def test_clean_match_has_nothing_to_list(self):
        c = self.c
        self.guide_with_changed_files(lambda native, samples: None)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(c.fm1_value("songs_open_diff"), 0)
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 0)


    def test_song_opened_waits_for_the_take_check(self):
        """Song opened appears only after the take's own CRC-checked read."""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        held = []
        answer = c.card.answer
        def hold_take(msg):
            replies = answer(msg)
            if msg[:8] == songs.FILES+[1] and msg[16:19] == [5, 8, 3] and not held:
                held[:] = [replies[-1]]
                return replies[:-1]
            return replies
        c.card.answer = hold_take
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertTrue(held, "the take read is in flight")
        self.assertEqual(c.fm1_value("hub_rack_35"), 91, "parts are back")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Opening song - checking takes"))
        c.card.answer = answer
        c._hub_in(held[0]); c.pump(1500)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))

    def test_changed_take_ends_with_take_needs_wav(self):
        c = self.c
        files = self.start_on_pack_a_files()
        self.guide_to_match(8)
        name, take = files[8][3]
        changed = bytearray(take); changed[-1] ^= 1
        files[8][3] = (name, bytes(changed))   # no K2 All scan: the guide can't see it
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened - 1 take needs WAV"))
        self.assertFalse(c.card.writes)

    def test_left_warning_does_not_arm_the_next_guide(self):
        """What differs opened on one guide, then left with SEQ: a new
        mismatched guide's first SEL only shows its own list (#1016 review)."""
        c = self.c
        def change(native, samples):
            samples[99][-1] ^= 1
        native, samples = self.guide_with_changed_files(change)
        c.fm1_tap("SEL"); c.pump(300)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1)
        c.fm1_tap("SEQ"); c.pump(300)                # leave Songs with the list open
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        # A fresh Songs visit: same row, K2 All, guide, another change.
        self.select_global_native_row()
        c.fm1_tap("EDIT"); c.pump(1800)
        c.fm1_turn("K2", 1); c.pump(100)
        c.fm1_tap("SEL"); c.pump(2000)
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
        samples[7][-2] ^= 1
        c.fm1_tap("SEL"); c.pump(3500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 0, "no list carried over")
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(1500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, "first SEL only shows the list")
        self.assertEqual(c.fm1_value("songs_open_diff_view"), 1)
        self.assertEqual(c.card.reads[before:], [])

# Inherited browser tests run from test_hub_song_browser.py, not here.
for _name in dir(songs.HubSongBrowser):
    if _name.startswith("test_") and _name not in HubSongOpen.__dict__:
        setattr(HubSongOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
