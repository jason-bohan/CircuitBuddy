"""Song Manager SM8 (#1017): warm reopen cases on the compiled FM-1 hub.

Split off from the cold-reopen rehearsal (test_song_manager_cold_reopen.py,
PR 1168) by agreement on #1017: here the FM-1 stays powered between the
steps. Two packs hold the same native title and slot but different racks,
parts and takes. See docs/SONG_OPEN.md.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
import test_hub_song_open as song_open
from test_hub_song_open import text_hash

FILES = [240, 0, 32, 41, 1, 99, 3]


class SongManagerWarmReopen(song_open.HubSongOpen):
    """The Open rig, with a card that takes Parts writes into the pack in use."""

    def two_packs(self):
        files = super().two_packs()
        self.c.card.accept_writes = True
        self.files = files
        return files

    def follow_pack(self, pack):
        c = self.c
        c.rhythm.pack = c.card.pack = pack
        c.card.samples = self.files[pack]

    def start_on_pack_a(self):
        super().start_on_pack_a()
        self.follow_pack(7)

    def open_song(self, pack, program_change=False):
        c = self.c
        if program_change:
            self.guide_to_match_by_program_change(pack)
        else:
            self.guide_to_match(pack)
        self.follow_pack(pack)
        before = len(c.card.reads)
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        return before, start

    def guide_to_match_by_program_change(self, pack):
        """The guide as in guide_to_match, but the owner's reload is seen
        through the Rhythm's own low Program Change (Program Change Tx on),
        since after Buddy Grid's Save / exit its
        applied-project beacon no longer reaches the guide."""
        c = self.c
        self.open_songs()
        self.search_all()
        if pack == 8:
            c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), pack)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(pack)
        c.rhythm.apply_project(5); c._hub_in([0xcf, 5]); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, "guide ends in a match")

    def no_pc_or_transport(self, start):
        self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc) for m in self.requests(start)),
                         "Open and SAVE send no Program Change or transport")

    def test_warm_return_to_a_with_changed_take(self):
        """A -> B -> A with the FM-1 on: A's take changed on the card while
        B was open. A's rack and parts return; the take stays empty and B's
        take never stands in for it."""
        c = self.c
        self.start_on_pack_a()
        before, start = self.open_song(8)
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.fm1_value("take_frames"), 441, "B's take is loaded")

        name, take = self.files[7][3]
        changed = bytearray(take); changed[-1] ^= 1   # same name and length, new CRC
        self.files[7][3] = (name, bytes(changed))

        before, start = self.open_song(7)
        self.assertEqual(c.card.reads[before:], [(5, 7, 2), (5, 7, 3)])
        self.assertEqual(c.fm1_value("hub_rack_35"), 40, "A's rack")
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, "A's parts")
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened - 1 take needs WAV"))
        self.assertEqual(c.fm1_value("take_frames"), 0, "no take: neither A's changed one nor B's")
        self.no_pc_or_transport(start)
        self.assertFalse(c.card.writes)

    def test_open_after_interrupted_save_without_power_cycle(self):
        """B open, a note added, then the SAVE's data stream is cut. The
        FM-1 keeps running with the unsaved note and never says saved; the
        card keeps only B's previous generation. The owner's same-slot
        reload (the guide's fresh notice) drops the unsaved note, and Open
        restores B's previous revision."""
        c = self.c
        self.start_on_pack_a()
        self.open_song(8)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        c.rhythm_tap(9); c.pump(250)
        c.rhythm_pad(2); c.pump(80); c.rhythm_pad(2, 0); c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"), 9, "the unsaved edit")

        answer, cut = c.card.answer, []

        def link_lost(msg):
            if cut or msg[:8] == FILES + [0x02]:
                cut.append(msg); return []
            return answer(msg)

        c.card.answer = link_lost
        c.rhythm_tap(25); c.pump(6000)            # Buddy Grid Save / exit, then the timeout
        self.assertTrue(cut, "the SAVE reached its data stream")
        c.card.answer = answer
        self.assertNotEqual(c.fm1_value("songs_open_status"), text_hash("Parts saved to Rhythm"))
        self.assertEqual(c.card.written, [])
        self.assertEqual(sorted(n for n, _ in self.files[8].values() if "CB Parts" in n),
                         ["02_CB Parts 06-0001.wav"], "only the previous generation is listed")
        self.assertEqual(c.fm1_value("hub_part_notes"), 9, "the FM-1 still holds the edit")

        writes = len(c.card.writes)              # the cut SAVE's own requests
        before, start = self.open_song(8, program_change=True)
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(c.fm1_value("hub_part_notes"), 8, "B's previous revision")
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.no_pc_or_transport(start)
        self.assertEqual(len(c.card.writes), writes, "Open writes nothing")


# Inherited tests run from their own files, not here.
for _name in dir(song_open.HubSongOpen):
    if _name.startswith("test_") and _name not in SongManagerWarmReopen.__dict__:
        setattr(SongManagerWarmReopen, _name, None)


if __name__ == "__main__":
    unittest.main()
