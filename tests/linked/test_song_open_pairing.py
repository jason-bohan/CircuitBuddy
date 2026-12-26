"""Songs Open checks that Parts and Knobs are one saved revision (#1014).

Jason found it on the bench: a SAVE interrupted after the new Parts file but
before the new Knobs file, then a cold Open, loaded the new notes with the old
knobs and said "Song opened". The FM-1 now writes a version 2 knob file whose
record names the Parts file it was saved with (size and CRC-32), and Open says
so when the knob file it loads names other Parts, or none.

Compiled FM-1 hub with the shipped 08blunt.mod (Buddy Play tracks chosen), the
Songs guide and SEL Open, and a synthetic card. See docs/SONG_OPEN.md.
"""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_song_open as bp_open
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
from test_hub_parts_format_compat import part_file
from test_hub_song_open import text_hash
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project as native_project
from rhythm_standin import RhythmStandin

PARTS_1 = part_file(2, 1)       # project B's two Parts generations: different bytes
PARTS_2 = part_file(2, 2)
SONG = native_project("Song", [80]*8)   # both saved Rhythm projects (setUp)
EDITED = SONG[:-1] + bytes([SONG[-1] ^ 1])  # the same project after a Rhythm edit + Save


def pair(parts, slot, gen, native=SONG, version=3):
    """The record: paired (bit 0), slot, generation, whole-file size and
    CRC-32; v3 adds the saved Rhythm project's CRC-32 (flag bit 1)."""
    record = struct.pack("<HII", gen, len(parts), zlib.crc32(parts))
    if version == 2:
        return bytes([1, slot]) + record
    return bytes([3, slot]) + record + struct.pack("<I", zlib.crc32(native))


def knobs(cutoff, gen, version=3, parts=None, slot=0, parts_gen=0, native=SONG):
    row = DEFAULTS.copy()
    row[0] = cutoff
    if parts is not None:
        record = pair(parts, slot, parts_gen, native, version)
    else:
        record = None
    return knob_file([("Blunt", session_row(row))], gen=gen, version=version, pair=record)


class SongOpenPairing(bp_open.BuddyPlaySongOpen):
    """Project B (slot 6, file number 07) gets Parts and Knobs files."""

    def card(self, *files, bad_crc=()):
        c = self.c
        for slot, name, data in files:
            c.card.samples[slot] = (name, data)
        c.card.bad_crc.update((5, 7, slot) for slot in bad_crc)

    def open_b(self):
        c = self.c
        self.guide_to_project_b()
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(6000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        self.assertEqual(c.card.writes, [], "Open writes nothing")
        return start

    def status(self):
        return self.c.fm1_value("songs_open_status")

    def previous(self, older, bad_crc=(), warm=False, interrupted=False):
        c = self.c
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1), (11, "11_CB Parts 07-0002.wav", PARTS_2),
                  (3, "03_CB Knobs 07-0007.wav", older),
                  (12, "12_CB Knobs 07-0008.wav", knobs(77, 8, parts=PARTS_2, slot=11, parts_gen=2)),
                  bad_crc=bad_crc)
        if interrupted:
            c.card.samples.pop(12)  # interrupted after Parts, before newer Knobs
        if warm:
            self.assertEqual(self.last_cutoff(self.open_b()), 77)
        self.guide_to_project_b()
        start = len(c.hub_log)
        c.fm1_tap("EDIT"); c.pump(100)
        c.fm1_tap("SEL"); c.pump(200)
        c.fm1_tap("SEL"); c.pump(6500)
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertIn((5, 7, 10), c.card.reads)
        self.assertFalse(c.card.writes)
        return start

    def test_previous_finds_knobs_by_bytes_not_generation_or_slot(self):
        start = self.previous(knobs(91, 7, parts=PARTS_1, slot=55, parts_gen=1))
        self.assertEqual(self.last_cutoff(start), 91)
        self.assertEqual(self.status(), text_hash("Previous version opened"))

    def test_previous_accepts_only_surviving_commit_after_interruption(self):
        start = self.previous(knobs(91, 7, parts=PARTS_1, slot=10, parts_gen=1), interrupted=True)
        self.assertEqual(self.last_cutoff(start), 91)
        self.assertEqual(self.status(), text_hash("Previous version opened"))

    def test_previous_replaces_newer_live_knobs(self):
        start = self.previous(knobs(91, 7, parts=PARTS_1, slot=10, parts_gen=1), warm=True)
        self.assertEqual(self.last_cutoff(start), 91)
        self.assertEqual(self.status(), text_hash("Previous version opened"))

    def test_previous_refuses_legacy_pair_without_native_proof(self):
        start = self.previous(knobs(91, 7, version=2, parts=PARTS_1, slot=10, parts_gen=1))
        self.assertNotIn(self.last_cutoff(start), (77, 91))
        self.assertEqual(self.status(), text_hash("Previous parts - knobs not restored"))

    def test_previous_rejects_changed_native(self):
        start = self.previous(knobs(91, 7, parts=PARTS_1, slot=10, parts_gen=1, native=EDITED))
        self.assertNotIn(self.last_cutoff(start), (77, 91))
        self.assertEqual(self.status(), text_hash("Previous parts - knobs not restored"))

    def test_previous_rejects_bad_knob_transfer(self):
        start = self.previous(knobs(91, 7, parts=PARTS_1, slot=10, parts_gen=1), bad_crc=(3,))
        self.assertNotIn(self.last_cutoff(start), (77, 91))
        self.assertEqual(self.status(), text_hash("Previous parts - knobs not restored"))

    def test_saved_together_opens_plainly(self):
        """Parts 2 with the Knobs file that names Parts 2: one revision."""
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1), (11, "11_CB Parts 07-0002.wav", PARTS_2),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, parts=PARTS_1, slot=10, parts_gen=1)),
                  (12, "12_CB Knobs 07-0002.wav", knobs(77, 2, parts=PARTS_2, slot=11, parts_gen=2)))
        start = self.open_b()
        self.assertIn((5, 7, 11), self.c.card.reads, "the newest Parts file")
        self.assertEqual(self.last_cutoff(start), 77)
        self.assertEqual(self.status(), text_hash("Song opened"))

    def test_interrupted_save_flags_knobs_from_an_earlier_save(self):
        """Jason's case: Parts 2 was written, the SAVE stopped before Knobs 2.
        The only knob file names Parts 1, so Open must not say plain
        "Song opened"."""
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1), (11, "11_CB Parts 07-0002.wav", PARTS_2),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, parts=PARTS_1, slot=10, parts_gen=1)))
        start = self.open_b()
        self.assertIn((5, 7, 11), self.c.card.reads)
        self.assertEqual(self.last_cutoff(start), 91)
        self.assertEqual(self.status(), text_hash("Song opened - knobs from an earlier save"))

    def test_unreadable_newest_knobs_fall_back_and_are_flagged(self):
        """Pacdot's control: both files were saved, then the newest Knobs file
        no longer reads. The knob reader falls back to Knobs 1, which names
        Parts 1, while Parts 2 is open: flagged, not "Song opened"."""
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1), (11, "11_CB Parts 07-0002.wav", PARTS_2),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, parts=PARTS_1, slot=10, parts_gen=1)),
                  (12, "12_CB Knobs 07-0002.wav", knobs(77, 2, parts=PARTS_2, slot=11, parts_gen=2)),
                  bad_crc=(12,))
        start = self.open_b()
        self.assertEqual(self.last_cutoff(start), 91, "fell back to Knobs 1")
        self.assertEqual(self.status(), text_hash("Song opened - knobs from an earlier save"))

    def test_old_knob_file_without_record_is_not_paired(self):
        """A version 1 knob file (saved before the record existed) can't show
        which Parts it belongs to."""
        self.card((11, "11_CB Parts 07-0001.wav", PARTS_1),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, version=1)))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened - knobs not paired"))

    def test_record_survives_a_copy_to_other_slots(self):
        """Matching is by the Parts file's size and CRC, not its slot or
        number, so a byte-for-byte copy elsewhere still pairs."""
        self.card((20, "20_CB Parts 07-0002.wav", PARTS_2),
                  (21, "21_CB Knobs 07-0009.wav", knobs(77, 9, parts=PARTS_2, slot=11, parts_gen=2)))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened"))

    def test_unreadable_only_knob_file_is_flagged(self):
        """Pacdot, PR 1209: the only knob file doesn't read, so defaults
        play. That is not "no knob file": Open says the knobs weren't verified."""
        data = knobs(91, 1, parts=PARTS_1, slot=10, parts_gen=1)
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1),
                  (3, "03_CB Knobs 07-0001.wav", data[:44] + b"BAD!" + data[48:]))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened - knobs not verified"))

    def test_no_knob_file_opens_plainly(self):
        """Control: a project with Parts and no knob file at all."""
        self.c.card.samples.pop(3)
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened"))

    def test_rhythm_project_changed_since_save_is_flagged(self):
        """Pacdot, #1014 8079999533: Parts and Knobs still match, but the
        Rhythm project in the same slot was edited and saved afterwards."""
        self.c.card.projects[6] = ("Song B", EDITED)
        self.card((11, "11_CB Parts 07-0001.wav", PARTS_1),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, parts=PARTS_1, slot=11, parts_gen=1)))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened - Rhythm project changed since save"))

    def test_version_2_knob_file_cannot_vouch_for_the_rhythm_project(self):
        self.card((11, "11_CB Parts 07-0001.wav", PARTS_1),
                  (3, "03_CB Knobs 07-0001.wav", knobs(91, 1, version=2, parts=PARTS_1, slot=11, parts_gen=1)))
        self.open_b()
        self.assertEqual(self.status(), text_hash("Song opened - Rhythm project not verified"))


class SongOpenPairingNoRoute(SongOpenPairing):
    """Pacdot, PR 1209: a cold FM-1 opens the song before any Buddy Play
    track is chosen, so no knob file is read. The song's knobs went
    unchecked, and Open must not say plain "Song opened"."""

    def setUp(self):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        image = native_project("Song", [80]*8)
        c.card.projects = {5: ("Song A", image), 6: ("Song B", image)}
        c.card.samples[3] = ("03_CB Knobs 07-0001.wav", knobs(91, 1, parts=PARTS_1, slot=10, parts_gen=1))
        c.pump(1800)
        c._hub_in([0xfc]); c.pump(100)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(3000)

    def open_cold(self):
        c = self.c
        self.guide_to_project_b()
        c.fm1_tap("SEL"); c.pump(6000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertEqual(c.card.writes, [], "Open writes nothing")

    def test_previous_without_route_reports_partial_recall(self):
        self.previous(knobs(91, 7, parts=PARTS_1, slot=10, parts_gen=1))
        self.assertNotIn((5, 7, 3), self.c.card.reads)
        self.assertEqual(self.status(), text_hash("Previous parts - knobs not restored"))

    def test_open_without_buddy_play_route_says_knobs_not_checked(self):
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1))
        self.open_cold()
        self.assertNotIn((5, 7, 3), self.c.card.reads, "no route, no knob read")
        self.assertEqual(self.status(), text_hash("Song opened - knobs not checked"))

    def test_open_without_route_or_knob_file_opens_plainly(self):
        self.c.card.samples.pop(3)
        self.card((10, "10_CB Parts 07-0001.wav", PARTS_1))
        self.open_cold()
        self.assertEqual(self.status(), text_hash("Song opened"))


for _name in dir(bp_open.BuddyPlaySongOpen):
    if _name.startswith("test_") and _name not in SongOpenPairing.__dict__:
        setattr(SongOpenPairing, _name, None)
for _name in dir(SongOpenPairing):
    if _name.startswith("test_") and _name not in SongOpenPairingNoRoute.__dict__:
        setattr(SongOpenPairingNoRoute, _name, None)


if __name__ == "__main__":
    unittest.main()
