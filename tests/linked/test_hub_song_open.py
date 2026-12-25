"""SM7 one-step Open at the end of the Songs manual guide (#1016).

Compiled FM-1 host on the test hub, shipped Buddy Grid module, disposable
card fixtures. Reuses the Songs browser rig and its test probes; only the
tests written here run from this file. See docs/SONG_OPEN.md.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
import test_hub_song_browser as songs
from rhythm_card import project


class HubSongOpen(songs.HubSongBrowser):
    """The browser rig, without re-running the browser's own tests."""

    def two_packs(self):
        """Pack A and Pack B: the same native title, slot and bytes, but
        different Buddy racks, part counts and takes (as in the browser's
        guide-then-recall test)."""
        c = self.c
        c.card.packs = {7: "Pack A", 8: "Pack B"}
        files = {pack: test_hub_rack_save.HubRackSave.pack_files(pack) for pack in (7, 8)}
        native = bytearray(project("Same title", [0]*8))
        native[8:12] = (1).to_bytes(4, "little")
        projects = {pack: bytes(native) for pack in files}

        def entries(kind, pack):
            if kind == 2: return sorted(c.card.packs.items())
            if kind == 3 and pack in projects: return [(5, "Same title")]
            if kind == 5 and pack in files:
                return [(slot, value[0]) for slot, value in files[pack].items()]
            return []

        def file(kind, pack, slot):
            if kind == 3 and slot == 5: return projects.get(pack)
            if kind == 5: return files.get(pack, {}).get(slot, (None, None))[1]
            return None

        c.card.entries, c.card.file = entries, file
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


# Inherited browser tests run from test_hub_song_browser.py, not here.
for _name in dir(songs.HubSongBrowser):
    if _name.startswith("test_") and _name not in HubSongOpen.__dict__:
        setattr(HubSongOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
