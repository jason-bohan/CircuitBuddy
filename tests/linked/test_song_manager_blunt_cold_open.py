"""SM8: manual Blunt Open in one cold test-hub session (#1017).

The Rhythm owner selects the native project; the stand-in models that applied
slot and serves its bytes. The shipped Blunt module stays running throughout.
The test checks exact Buddy data and outgoing cutoff, not physical native
audio or automatic project application (which needs the Grid beacon).
All media is synthetic; no real card or device writes.
"""

import shutil
import struct
import sys
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_song_open as bp_open
import test_hub_rack_save as rack_save
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project, wav
from rhythm_project_format import pattern_offset
from rhythm_standin import RhythmStandin
from test_hub_song_open import text_hash
from test_song_open_pairing import knobs

PROBES = r"""
    else if(!strcmp(what,"whole_take_frames"))*got=(int)track_clips[0].frames;
    else if(!strcmp(what,"whole_take_hash")){
        unsigned h=0;for(unsigned i=0;i<track_clips[0].frames;i++)h=31u*h+(uint16_t)*track_at(0,i);*got=h&0x7fffffffu;
    }
    else if(!strcmp(what,"whole_native_crc")){
        struct song_native_deps *d=sb_deps(sb());*got=d?(int)(direct_le32(d->native_crc)&0x7fffffffu):-1;
    }
"""


class WholeBlunt(bp_open.BuddyPlaySongOpen):
    @classmethod
    def setUpClass(cls):
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def probe(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                s = app.read_text()
                marker = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert s.count(marker) == 1
                app.write_text(s.replace(marker, marker + PROBES))
            return result

        with patch("shutil.copytree", side_effect=probe):
            super().setUpClass()

    def setUp(self):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        a = bytearray(project("Song A", [80] * 8))
        b = bytearray(project("Song B", [80] * 8))
        a[pattern_offset(0, 0) + 3 * 8 + 2] = 1
        b[pattern_offset(0, 0) + 3 * 8 + 2] = 8
        self.native_b = bytes(b)
        c.card.projects = {5: ("Song A", bytes(a)), 6: ("Song B", bytes(b))}
        files = rack_save.HubRackSave.pack_files(8)
        parts = bytearray(files[2][1])
        n = struct.unpack_from("<I", parts, 40)[0]
        pcm = [1234] * 960
        take = wav(pcm, 48000)
        parts[44 + n - 48 : 44 + n - 40] = (
            bytes([11])
            + len(take).to_bytes(3, "little")
            + struct.pack("<I", zlib.crc32(take))
        )
        self.parts = bytes(parts)
        self.take = take
        self.expected_hash = 0
        for value in [1234] * 441:
            self.expected_hash = (
                31 * self.expected_hash + (value & 65535)
            ) & 0x7FFFFFFF
        c.card.samples[10] = ("10_CB Take 01.wav", take)
        c.card.samples[11] = ("11_CB Parts 07-0001.wav", self.parts)
        c.card.samples[12] = (
            "12_CB Knobs 07-0001.wav",
            knobs(91, 1, parts=self.parts, slot=11, parts_gen=1, native=self.native_b),   # v3: this song's saved project
        )
        c.card.samples[2] = ("02_CB Knobs 06-0001.wav", knobs(38, 1))
        c.rhythm.apply_project(5)
        c.pump(1800)
        c._hub_in([0xFC])
        c.pump(100)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(100)
        self.assertEqual(c.fm1_value("bp_ready"), 0, "initially no BP route")

    def open_b(self, changed_take=False):
        c = self.c
        # Owner explicitly chooses a Buddy Play track before selecting B,
        # as bench row 1.57a specifies. No Grid substitution.
        c.rhythm_tap(3)
        c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertEqual(self.last_cutoff(0), 38)
        self.open_songs()
        c.pump(1500)
        c.fm1_turn("SELECT", 1)
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_project"), 6)
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        self.assertEqual(
            c.fm1_value("whole_native_crc"), zlib.crc32(self.native_b) & 0x7FFFFFFF
        )
        c.fm1_turn("K3", 1)
        c.pump(100)
        self.manual_pack(7)
        c.rhythm.apply_project(6)
        c.to_bridge("rhythm", [0xCF, 6])
        c.pump(1800)
        self.assertEqual(c.rhythm.slot, 6)
        c.fm1_tap("SEL")
        c.pump(2200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        if changed_take:
            # After the native selection was verified, replace the actual
            # take under the same name/size: only the bound CRC changes.
            changed = bytearray(self.take)
            changed[-1] ^= 1
            c.card.samples[10] = ("10_CB Take 01.wav", bytes(changed))
        start = len(c.hub_log)
        before = len(c.card.reads)
        c.fm1_tap("SEL")
        c.pump(6500)
        cutoffs = [
            m
            for _, way, m in c.hub_log[start:]
            if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27
        ]
        status = c.fm1_value("songs_open_status")
        self.assertEqual(c.rhythm.slot, 6)
        self.assertEqual(c.card.reads[before:], [(5, 7, 11), (5, 7, 10), (5, 7, 12)])
        self.assertFalse(
            any(m and m[0] in (0xCF, 0xFA, 0xFB, 0xFC) for m in self.requests(start))
        )
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("whole_take_frames"), 0 if changed_take else 441)
        self.assertEqual(
            c.fm1_value("whole_take_hash"), 0 if changed_take else self.expected_hash
        )
        self.assertTrue(cutoffs)
        self.assertEqual(cutoffs[-1], [0xB3, 27, 91])
        expected = "Song opened - 1 take needs WAV" if changed_take else "Song opened"
        self.assertEqual(status, text_hash(expected))
        self.assertFalse(c.card.writes)

    def test_manual_blunt_one_cold_session(self):
        self.open_b()

    def test_changed_take_warns_but_preserves_parts_and_cutoff(self):
        self.open_b(changed_take=True)


# Do not repeat the parent's existing individual knob-only test here.
for _name in dir(bp_open.BuddyPlaySongOpen):
    if _name.startswith("test_") and _name not in WholeBlunt.__dict__:
        setattr(WholeBlunt, _name, None)


if __name__ == "__main__":
    unittest.main()
