"""#1231 unchanged-native interrupted rename: actual legacy writers/readers,
then an isolated compiled candidate revision-binding verifier (not production).
The current manual keep-title outcome is intentionally unchanged.
"""

import os
import subprocess
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_buddy_play_song_open as bp_open
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project
from rhythm_standin import RhythmStandin
from test_hub_song_browser import title_hash
from test_hub_song_open import text_hash


class SongRevisionRecovery(bp_open.BuddyPlaySongOpen):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        root = Path(__file__).resolve().parents[2]
        cls.peer = Path(cls.folder.name) / "song-revision-binding"
        subprocess.run(
            [
                os.environ.get("CC", "cc"),
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wno-unused-function",
                "-I",
                str(root / "firmware"),
                "-I",
                str(root / "tests/linked"),
                str(root / "tests/linked/song_revision_binding_peer.c"),
                "-o",
                str(cls.peer),
            ],
            check=True,
        )

    def setUp(self):
        pass

    def save_pair(self, c, count):
        c.fm1_tap("SAVE")
        c.pump(100)
        for _ in range(1500):
            c.pump(10)
            if len(c.card.written) == count and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(len(c.card.written), count, c.hub_log_text(40))
        self.assertTrue(all(ok for _, _, ok in c.card.written))
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(
            c.fm1_value("cb_band_hash"), text_hash("Buddy parts + knobs saved")
        )

    def title(self, c, rename=False):
        self.c = c
        c.fm1_tap("HOME")
        c.pump(200)
        self.open_songs()
        self.assertEqual(
            c.fm1_value("songs_project"),
            5,
            (
                c.fm1_value("songs_state"),
                c.fm1_value("songs_error"),
                c.hub_log_text(30),
            ),
        )
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        c.fm1_turn("K4", -1)
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        if rename:
            c.fm1_tap("SEL")  # append A to old AA (new AAA)
        else:
            c.fm1_tap("SEL")
            c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(8000)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1, c.hub_log_text(30))

    def make_revisions(self):
        a = knobs.BuddyPlayKnobHub.joined_rig(self)
        self.save_pair(a, 2)
        self.title(a)
        old = dict(a.card.samples)
        native = dict(a.card.projects)
        self.assertEqual(len(a.card.written), 3)
        a.close()
        turn = Chain.fm1_turn
        pad = Chain.rhythm_pad

        def changed_turn(c, key, n):
            return turn(c, key, -24 if key == "K1" and n == -12 else n)

        def changed_pad(c, idx, *args, **kwargs):
            return pad(c, 8 if idx == 4 else idx, *args, **kwargs)

        with (
            patch.object(Chain, "fm1_turn", changed_turn),
            patch.object(Chain, "rhythm_pad", changed_pad),
        ):
            b = knobs.BuddyPlayKnobHub.joined_rig(self)
        self.assertNotEqual(b.join_cutoff, a.join_cutoff)
        self.assertEqual(b.card.projects, native)
        b.card.samples = dict(old)
        self.save_pair(b, 2)
        partial = dict(b.card.samples)
        self.assertTrue(all(partial[k] == v for k, v in old.items()))
        self.assertEqual(b.card.projects, native)
        a_parts = next(v[1] for v in old.values() if "CB Parts 06-0001" in v[0])
        b_parts = next(v[1] for v in partial.values() if "CB Parts 06-0002" in v[0])
        self.assertNotEqual(zlib.crc32(a_parts), zlib.crc32(b_parts))
        self.title(b, rename=True)
        complete = dict(b.card.samples)
        self.assertEqual(b.card.projects, native)
        self.assertTrue(all(complete[k] == v for k, v in partial.items()))
        b.close()
        return old, partial, complete, native, a.join_cutoff, b.join_cutoff

    def cold(self, samples, projects, title, cutoff, previous_cutoff=None):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples = dict(samples)
        c.card.projects = {**projects, 0: ("Control", project("Control", [0] * 8))}
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.pump(1800)
        c._hub_in([0xFC])
        c.pump(100)
        c.to_bridge("rhythm", [0xCF, 0])
        c.pump(100)
        c.rhythm_tap(3)
        c.pump(3000)
        self.guide_named(c, title)
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(6000)
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        status = c.fm1_value("songs_open_status")
        self.assertEqual(self.last_cutoff(start), cutoff, c.hub_log_text(40))
        self.assertFalse(c.card.writes)
        if previous_cutoff is not None:
            self.guide_named(c, title)
            start = len(c.hub_log)
            c.fm1_tap("EDIT")
            c.pump(100)
            c.fm1_tap("SEL")
            c.pump(200)
            c.fm1_tap("SEL")
            c.pump(6500)
            self.assertEqual(c.fm1_value("songs_open_pending"), 0)
            self.assertEqual(
                c.fm1_value("songs_open_status"), text_hash("Previous version opened")
            )
            self.assertEqual(self.last_cutoff(start), previous_cutoff)
            self.assertFalse(c.card.writes)
        c.close()
        return status

    def guide_named(self, c, title):
        self.open_songs()
        c.fm1_turn("K2", 1)
        c.pump(5000)
        self.assertEqual(c.fm1_value("songs_total"), 1)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash(title))
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 2)
        self.assertEqual(c.fm1_value("songs_test_detail_title_hash"), title_hash(title))
        c.fm1_turn("K3", 1)
        c.pump(100)
        self.manual_pack(7)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        c.fm1_tap("SEL")
        c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5, c.hub_log_text(40))

    def test_cold_ambiguity_and_candidate_revision_binding(self):
        old, partial, complete, projects, a, b = self.make_revisions()
        self.assertEqual(self.cold(old, projects, "AA", a), text_hash("Song opened"))
        status = self.cold(partial, projects, "AA", b, previous_cutoff=a)
        self.assertEqual(
            self.cold(complete, projects, "AAA", b), text_hash("Song opened")
        )
        # This is a characterization of the current deliberate manual path,
        # not an assertion that it already implements managed rename recovery.
        self.assertEqual(status, text_hash("Song opened"))
        native = projects[5][1]
        a_parts = self.archive(old, "Parts", 1)
        a_knobs = self.archive(old, "Knobs", 1)
        a_title = self.archive(old, "Title", 1)
        b_parts = self.archive(partial, "Parts", 2)
        b_knobs = self.archive(partial, "Knobs", 2)
        b_title = self.archive(complete, "Title", 2)
        # Real CBN1 and CBN2 contain their own CRC and the same suffix.
        # A whole-WAV CRC is a constant codeword residue, not name evidence.
        self.assertEqual(len(a_title), len(b_title))
        self.assertEqual(zlib.crc32(a_title), zlib.crc32(b_title))
        self.assertNotEqual(zlib.crc32(a_title[44:120]), zlib.crc32(b_title[44:120]))
        a4 = self.bind_title(a_knobs, a_title)
        rename4 = self.bind_title(b_knobs, b_title)
        keep4 = self.bind_title(b_knobs, a_title)
        self.assertNotEqual(
            rename4[68:76],
            keep4[68:76],
            "durable intent distinguishes rename from keep",
        )
        earlier = (a_parts, a4, a_title)
        self.assertEqual(
            self.verdict(native, (b_parts, a4, a_title), earlier),
            (0, 2, 3),
            "cut after Parts, before Knobs: older pair cannot certify new Parts",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4[:73], a_title), earlier),
            (0, 2, 3),
            "torn Knobs write",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, a_title), (a_parts, a4, b"")),
            (0, 0, 0),
            "do not offer an unverified previous title",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, a_title), earlier),
            (0, 2, 3),
            "offer A, never claim B complete",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, b_title), earlier),
            (2, 2, 2),
            "uncut rename B",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, keep4, a_title), earlier),
            (2, 2, 2),
            "explicit keep old B",
        )
        damaged = b_title[:-1] + bytes([b_title[-1] ^ 1])
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, damaged), earlier), (0, 2, 3)
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, b""), earlier), (0, 2, 3)
        )
        damaged_parts = b_parts[:-1] + bytes([b_parts[-1] ^ 1])
        self.assertEqual(
            self.verdict(native, (damaged_parts, rename4, b_title), earlier), (0, 2, 3)
        )
        edited_native = native[:-1] + bytes([native[-1] ^ 1])
        self.assertEqual(
            self.verdict(edited_native, (b_parts, rename4, b_title), earlier),
            (0, 0, 0),
            "no rollback to unavailable native bytes",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, rename4, b_title), earlier, slot=6),
            (0, 0, 0),
            "wrong destination",
        )
        self.assertEqual(
            self.verdict(native, (b_parts, b_knobs, a_title), earlier),
            (1, 2, 1),
            "legacy manual remains separate",
        )
        bad = bytearray(rename4)
        bad[52] = 1
        self.assertEqual(
            self.verdict(native, (b_parts, bytes(bad), b_title), earlier),
            (0, 2, 3),
            "unverified native binding",
        )

    @staticmethod
    def archive(files, kind, gen):
        [raw] = [v[1] for v in files.values() if f"CB {kind} 06-{gen:04}.wav" in v[0]]
        return raw

    @staticmethod
    def bind_title(knobs, title):
        # Candidate serialization only: use real v3 writer bytes and append
        # the proposed 8-byte binding. This is NOT emitted by firmware now.
        assert knobs[48] == 3
        core_crc = zlib.crc32(title[44:120])
        assert core_crc == int.from_bytes(title[120:124], "little")
        raw = bytearray(
            knobs[:68]
            + len(title).to_bytes(4, "little")
            + core_crc.to_bytes(4, "little")
            + knobs[68:]
        )
        raw[48] = 4
        raw[4:8] = (len(raw) - 8).to_bytes(4, "little")
        raw[40:44] = (int.from_bytes(knobs[40:44], "little") + 8).to_bytes(4, "little")
        return bytes(raw)

    def verdict(self, native, current, previous, slot=5):
        paths = []
        for i, raw in enumerate((native, *current, *previous)):
            p = Path(self.folder.name) / f"revision-{i}.bin"
            p.write_bytes(raw)
            paths.append(str(p))
        proc = subprocess.run(
            [str(self.peer), "7", str(slot), *paths],
            check=True,
            capture_output=True,
            text=True,
        )
        return tuple(map(int, proc.stdout.split()))


for _name in dir(bp_open.BuddyPlaySongOpen):
    if _name.startswith("test_") and _name not in SongRevisionRecovery.__dict__:
        setattr(SongRevisionRecovery, _name, None)

if __name__ == "__main__":
    unittest.main()
