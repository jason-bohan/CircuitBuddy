"""SM8 (#1017) combined rehearsal on the compiled hub: save, cold reopen by
name and interrupted SAVE across two packs with the same native title.

Runs what is on main: the Songs manual guide and its SEL Open (#1165), the
pack-switch beacon check (#1166) and the shipped Parts writer behind the
Rhythm's own Save. Every write goes to the synthetic card in
tools/rhythm_card.py, which commits only verified bytes at rename, so a
"power loss" here is the FM-1 and its RAM going away mid-transfer, not a
physical in-place card interruption. See docs/SONG_MANAGER_COLD_REOPEN.md.
"""
import re
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
import test_hub_song_open
from rhythm_card import project

FILES = [240, 0, 32, 41, 1, 99, 3]
RENAME = 0x07


def text_hash(text):
    h = 0
    for b in text.encode():
        h = (31 * h + b) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"
# Every literal FM-1 status line, so the log reads back as text.
NAMES = {text_hash(s): s for path in [*FIRMWARE.glob("*.h"), *FIRMWARE.glob("*.c")]
         for s in re.findall(r'"([^"\\\n]{3,60})"', path.read_text(errors="ignore"))}
# Lines the firmware builds at run time (song-open.h, #1170).
NAMES.update({text_hash(f"Song opened - {n} take{' needs' if n == 1 else 's need'} WAV"):
              f"Song opened - {n} take{' needs' if n == 1 else 's need'} WAV" for n in range(1, 9)})


class SongManagerColdReopen(test_hub_song_open.HubSongOpen):
    """The Open rig, plus a record of every FM-1 status line."""

    @classmethod
    def setUpClass(cls):
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_status_log(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                header = Path(dst) / "direct-rhythm.h"
                source = header.read_text()
                needle = "static void direct_status(const char *s){\n    direct.status=s;"
                assert source.count(needle) == 1
                header.write_text(source.replace(needle, (
                    "static const char *so_test_log[32];static unsigned so_test_log_n;\n" + needle +
                    "if(so_test_log_n<32)so_test_log[so_test_log_n]=s;so_test_log_n++;")))
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + r"""
    else if(!strcmp(what,"so_test_status_n"))*got=(int)so_test_log_n;
    else if(!strncmp(what,"so_test_status_",15)){
        unsigned i=0;for(const char *p=what+15;*p>='0'&&*p<='9';p++)i=10u*i+(unsigned)(*p-'0');
        *got=-1;
        if(i<32 && i<so_test_log_n && so_test_log[i]){
            uint32_t h=0;for(const char *p=so_test_log[i];*p;p++)h=31u*h+(uint8_t)*p;*got=(int)(h&0x7fffffffu);
        }
    }"""))
            return result

        shutil.copytree = with_status_log
        try:
            super().setUpClass()
        finally:
            shutil.copytree = original

    # -- evidence helpers ---------------------------------------------------

    def statuses(self, since=0):
        c = self.c
        n = min(c.fm1_value("so_test_status_n"), 32)
        return [NAMES.get(c.fm1_value(f"so_test_status_{i}"), "other")
                for i in range(since, n)]

    def assert_opened(self, log):
        """A whole Open: parts and take both landed, in either order of the
        two lines (#1170 holds "Song opened" until the takes pass)."""
        self.assertIn("Song opened", log)
        self.assertIn("Saved take recalled", log)
        self.assertFalse([s for s in log if "missing/changed" in s or "not opened" in s or "needs WAV" in s], log)

    def status_mark(self):
        return min(self.c.fm1_value("so_test_status_n"), 32)

    # -- fixtures -----------------------------------------------------------

    def two_packs(self, files=None):
        """Pack A (7) and Pack B (8) with the same native title, slot and
        bytes but different racks, parts and takes. `files` carries a card
        between power cycles; writes land in the current pack's store."""
        c = self.c
        c.card.packs = {7: "Pack A", 8: "Pack B"}
        if files is None:
            files = {pack: dict(test_hub_rack_save.HubRackSave.pack_files(pack)) for pack in (7, 8)}
            for pack in files:   # the sample the native project plays (PCM 0): a project with
                files[pack][0] = ("00_Kick.wav", test_hub_song_open.KICK)   # missing media can't Open clean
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
        c.card.accept_writes = True
        self.files = files
        return files

    def follow_pack(self, pack):
        """The Rhythm and its card are on `pack`; Parts writes land there."""
        c = self.c
        c.rhythm.pack = c.card.pack = pack
        c.card.samples = self.files[pack]

    def start_on_pack_a(self, files=None):
        c = self.c
        self.two_packs(files)
        self.follow_pack(7)
        c.rhythm.apply_project(5)
        c._hub_in([0xcf, 5])
        c.pump(3000)
        self.assertEqual(c.fm1_value("hub_focus"), 0)

    def guide_to_match(self, pack):
        super().guide_to_match(pack)
        self.follow_pack(pack)

    def power_cycle(self):
        """FM-1 off and on: RAM gone, the card (and its two packs) kept."""
        files = self.files
        self.c.close()
        self.setUp()
        self.start_on_pack_a(files)

    def open_by_name(self, pack):
        c = self.c
        self.guide_to_match(pack)
        mark = self.status_mark()
        before = len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0, "Open leaves Songs")
        return before, mark

    def add_part_note(self, pad=2):
        c = self.c
        c.rhythm_tap(9); c.pump(250)
        c.rhythm_pad(pad); c.pump(80); c.rhythm_pad(pad, 0); c.pump(200)

    def rhythm_save(self):
        c = self.c
        start = len(c.hub_log)
        c.rhythm_tap(25); c.pump(4000)   # shipped Buddy Grid Save / exit
        return start

    def parts_names(self, pack):
        return sorted(name for name, _ in self.files[pack].values() if "CB Parts" in name)

    def hold_read(self, pack, slot):
        """Keep back the CRC footer of the next read of (5, pack, slot)."""
        c = self.c
        answer, held = c.card.answer, []

        def delay(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [1] and msg[16:19] == [5, pack, slot] and not held:
                held[:] = replies[-1:]
                c.card.answer = answer
                return replies[:-1]
            return replies

        c.card.answer = delay
        return held

    def wait_for(self, held, limit=70):
        for _ in range(limit):
            if held: return
            self.c.pump(100)
        self.fail("the held read was never requested")

    def no_pc_or_transport(self, start):
        self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc) for m in self.requests(start)),
                         "Open and SAVE send no Program Change or transport")

    def test_save_then_cold_reopen_by_name_across_two_packs(self):
        """Duplicate title, cold A -> B, edit and Rhythm Save on B, power
        off, then cold B -> A by name: each pack gets its own revision."""
        c = self.c
        self.start_on_pack_a()
        wire = len(c.hub_log)
        before, mark = self.open_by_name(8)
        self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
        self.assert_opened(self.statuses(mark))
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.assertFalse(c.card.writes, "Open writes nothing")
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.add_part_note()
        self.assertEqual(c.fm1_value("hub_part_notes"), 9)
        mark = self.status_mark()
        self.rhythm_save()
        self.assertEqual(self.statuses(mark)[-1], "Parts saved to Rhythm")
        # Slot 0 is free but every track of the native project points at it,
        # so the Parts guard (#1162) skips it: the new generation lands in 1.
        self.assertEqual(c.card.written, [(1, "01_CB Parts 06-0002.wav", True)])
        self.assertEqual(self.parts_names(8), ["01_CB Parts 06-0002.wav", "02_CB Parts 06-0001.wav"],
                         "new generation beside the previous one")
        self.assertEqual(self.parts_names(7), ["02_CB Parts 06-0001.wav"], "Pack A untouched")
        self.no_pc_or_transport(wire)

        self.power_cycle()
        c = self.c
        for pack, reads, notes, depth in ((8, [(5, 8, 1), (5, 8, 3)], 9, 91),
                                          (7, [(5, 7, 2), (5, 7, 3)], 2, 40),
                                          (8, [(5, 8, 1), (5, 8, 3)], 9, 91)):
            with self.subTest(pack=pack):
                wire = len(c.hub_log)
                before, mark = self.open_by_name(pack)
                self.assertEqual(c.card.reads[before:], reads, "newest generation of this pack only")
                self.assert_opened(self.statuses(mark))
                self.assertEqual(c.fm1_value("hub_part_notes"), notes)
                self.assertEqual(c.fm1_value("hub_rack_35"), depth)
                self.no_pc_or_transport(wire)
        self.assertFalse(c.card.writes)

    def test_interrupted_save_reopens_previous_revision(self):
        """Power lost mid-SAVE (during the data stream, or before the
        rename commits it): nothing half-written is listed, the FM-1 never
        says saved, and a cold Open by name gets B's previous revision."""
        for step in ("data", "rename"):
            with self.subTest(step=step):
                if step != "data":
                    self.c.close(); self.setUp()
                c = self.c
                self.start_on_pack_a()
                self.open_by_name(8)
                test_hub_rack_save.HubRackSave.focus_resample(c)
                self.add_part_note()
                answer, cut = c.card.answer, []
                command = 0x02 if step == "data" else RENAME

                def power_lost(msg, answer=answer, cut=cut, command=command):
                    if cut or msg[:8] == FILES + [command]:
                        cut.append(msg); return []
                    return answer(msg)

                c.card.answer = power_lost
                mark = self.status_mark()
                c.rhythm_tap(25); c.pump(1500)
                self.assertTrue(cut, "the SAVE reached the cut")
                self.assertNotIn("Parts saved to Rhythm", self.statuses(mark))
                self.assertEqual(c.card.written, [])
                self.assertEqual(self.parts_names(8), ["02_CB Parts 06-0001.wav"])

                self.power_cycle()
                c = self.c
                before, mark = self.open_by_name(8)
                self.assertEqual(c.card.reads[before:], [(5, 8, 2), (5, 8, 3)])
                self.assert_opened(self.statuses(mark))
                self.assertEqual(c.fm1_value("hub_part_notes"), 8, "previous good revision")
                self.assertEqual(c.fm1_value("hub_rack_35"), 91)
                self.assertFalse(c.card.writes)

    def test_unreadable_new_revision_falls_back_on_open(self):
        """The new generation was committed but no longer reads back: Open
        reports the checksum, loads the previous generation and its take."""
        c = self.c
        self.start_on_pack_a()
        self.open_by_name(8)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.add_part_note(); self.rhythm_save()
        self.power_cycle()
        c = self.c
        c.card.bad_crc.add((5, 8, 1))
        before, mark = self.open_by_name(8)
        self.assertEqual(c.card.reads[before:], [(5, 8, 1), (5, 8, 2), (5, 8, 3)])
        log = self.statuses(mark)
        self.assertIn("Read failed checksum", log)
        self.assert_opened(log)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.assertFalse(c.card.writes)

    def test_open_with_changed_take_after_skipped_scan(self):
        """K2 All skipped, so the guide never checked the take. Its bytes
        change before SEL: the parts load, the take is refused by CRC and
        the last line says so. Nothing plays and nothing is written."""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        name, take = self.files[8][3]
        take = bytearray(take); take[-2] ^= 1
        self.files[8][3] = (name, bytes(take))
        mark = self.status_mark()
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        log = self.statuses(mark)
        refused = ("Saved take missing/changed - choose WAV", "Song opened - 1 take needs WAV")
        self.assertIn(log[-1], refused, log)
        self.assertNotIn("Saved take recalled", log)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.fm1_value("take_frames"), 0, "the changed take is not in the clip")
        self.assertEqual(c.fm1_value("take_playing"), 0)
        self.assertFalse(c.card.writes)

    def test_open_with_delayed_take(self):
        """The take's read is slow. Until it verifies, the clip stays
        empty; once it does, the take is recalled and the Open finishes.
        (Since #1170, "Song opened" waits for the take check.)"""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        held = self.hold_read(8, 3)
        mark = self.status_mark()
        c.fm1_tap("SEL")
        self.wait_for(held)
        c.pump(300)
        self.assertNotIn("Saved take recalled", self.statuses(mark))
        self.assertEqual(c.fm1_value("take_frames"), 0)
        c._hub_in(held[0]); c.pump(2000)
        self.assert_opened(self.statuses(mark))
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.fm1_value("take_frames"), 441)
        self.assertFalse(c.card.writes)

    def test_project_change_during_open_read(self):
        """The owner loads another project while Open is reading B's parts:
        B's parts are never applied and the Open ends as not opened."""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        held = self.hold_read(8, 2)
        mark = self.status_mark()
        wire = len(c.hub_log)
        c.fm1_tap("SEL")
        self.wait_for(held)
        c.rhythm.apply_project(6); c._hub_in([0xcf, 6]); c.pump(200)
        c._hub_in(held[0]); c.pump(3000)
        self.assertEqual(self.statuses(mark)[-1], "Project changed - song not opened")
        self.assertFalse([s for s in self.statuses(mark) if s.startswith("Song opened")])
        self.assertNotIn((5, 8, 3), c.card.reads, "no take read for a cancelled Open")
        self.assertNotEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertNotEqual(c.fm1_value("hub_part_notes"), 8)
        self.no_pc_or_transport(wire)
        self.assertFalse(c.card.writes)

    def test_replug_after_match_refuses_open(self):
        """A USB replug between the match and SEL (as when the Rhythm is
        power-cycled for a card swap) retires the guide: SEL reads nothing."""
        c = self.c
        self.start_on_pack_a()
        self.guide_to_match(8)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail"))); c.pump(150)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail"))); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        before, mark = len(c.card.reads), self.status_mark()
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertEqual(c.card.reads[before:], [])
        self.assertNotIn("Opening song", self.statuses(mark))
        self.assertNotEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertFalse(c.card.writes)


# Inherited tests run from their own files, not here.
for _name in dir(test_hub_song_open.HubSongOpen):
    if _name.startswith("test_") and _name not in SongManagerColdReopen.__dict__:
        setattr(SongManagerColdReopen, _name, None)


if __name__ == "__main__":
    unittest.main()
