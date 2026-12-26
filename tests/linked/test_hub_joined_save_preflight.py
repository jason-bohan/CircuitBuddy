"""Joined Buddy SAVE (Parts + Knobs) slot preflight on the compiled hub (#1014).

The Songs detail SAVE runs two writers in a row: the Parts archive, then the
Buddy Play knob file. Each one that is saved for the first time needs a free
PCM slot that no saved native project refers to. These cases are the
acceptance list from the #1014 handoff for the joined lane: the red case
(only one safe slot for two first-time files), the positive case (two safe
slots, one pack-reference scan) and the negatives between the writers.

See docs/SONG_JOINED_SAVE.md.
"""
import re
import shutil
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_knob_hub as knobs
from rhythm_card import project, wav

FILES = knobs.FILES
RENAME = 0x07
FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"


def text_hash(text):
    h = 0
    for b in text.encode():
        h = (31 * h + b) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


# Every string literal in the firmware, so the status log reads back as text.
NAMES = {text_hash(s): s for path in [*FIRMWARE.glob("*.h"), *FIRMWARE.glob("*.c")]
         for s in re.findall(r'"([^"\\\n]{3,60})"', path.read_text(errors="ignore"))}


class JoinedSavePreflight(knobs.BuddyPlayKnobHub):
    @classmethod
    def setUpClass(cls):
        original = shutil.copytree

        def with_probes(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == FIRMWARE:
                header = Path(dst) / "direct-rhythm.h"
                source = header.read_text()
                needle = "static void direct_status(const char *s){\n    direct.status=s;"
                assert source.count(needle) == 1
                header.write_text(source.replace(needle, (
                    "static const char *jt_log[48];static unsigned jt_log_n;\n" + needle +
                    "if(jt_log_n<48)jt_log[jt_log_n]=s;jt_log_n++;")))
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + r"""
    else if(!strcmp(what,"jt_status_n"))*got=(int)jt_log_n;
    else if(!strncmp(what,"jt_status_",10)){
        unsigned i=0;for(const char *p=what+10;*p>='0'&&*p<='9';p++)i=10u*i+(unsigned)(*p-'0');
        *got=-1;
        if(i<48 && i<jt_log_n && jt_log[i]){
            uint32_t h=0;for(const char *p=jt_log[i];*p;p++)h=31u*h+(uint8_t)*p;*got=(int)(h&0x7fffffffu);
        }
    }
    else if(!strcmp(what,"jt_free_pages")){
        uint16_t held[64];unsigned n=0;uint16_t p;
        while(n<64 && (p=hp_lease())!=HP_NONE)held[n++]=p;
        for(unsigned i=0;i<n;i++)hp_give(held[i]);
        *got=(int)n;
    }"""))
            return result

        shutil.copytree = with_probes
        try:
            super().setUpClass()
        finally:
            shutil.copytree = original

    # -- helpers ------------------------------------------------------------

    def statuses(self, c, since=0):
        n = min(c.fm1_value("jt_status_n"), 48)
        return [NAMES.get(c.fm1_value(f"jt_status_{i}"), "?") for i in range(since, n)]

    def mark(self, c):
        return min(c.fm1_value("jt_status_n"), 48)

    @staticmethod
    def fill(c, free, referenced=()):
        """Every PCM slot holds a file except `free`; project 9 ("Other")
        refers to each slot in `referenced` (up to 8) without its file."""
        quiet = wav([0] * 32, 48000)
        for slot in range(128):
            if slot not in free and slot not in c.card.samples:
                c.card.samples[slot] = (f"{slot:02d}_Fill.wav", quiet)
        for slot in free:
            c.card.samples.pop(slot, None)
        refs = list(referenced)[:8]
        c.card.projects[9] = ("Other", project("Other", refs + [0] * (8 - len(refs))))

    def save(self, c, until=None, steps=900):
        """SAVE on the song detail; pump until the joined SAVE settles."""
        start = self.mark(c)
        c.fm1_tap("SAVE")
        idle = 0
        for _ in range(steps):
            c.pump(20)
            if until and until():
                break
            busy = c.fm1_value("direct_job") != 0 or c.card.session
            idle = 0 if busy else idle + 1
            if idle >= 40:
                break
        return self.statuses(c, start)

    def reopen_detail(self, c):
        """Leave the Buddy SAVE screen and open the same song's detail again."""
        c.fm1_tap("SEQ"); c.pump(300)
        c.fm1_buttons("HOME"); c.pump(40)
        c.fm1_buttons("HOME", "SEQ"); c.pump(40); c.fm1_buttons()
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 3)

    @staticmethod
    def project_reads(c, since):
        """Saved-project reads: the reference scan reads each project once,
        and the knob writer reads the song's own project (5) once more for
        the v3 record's project CRC."""
        return [r for r in c.card.reads[since:] if r[0] == 3]

    # -- red ----------------------------------------------------------------

    def test_one_safe_slot_for_two_first_time_files_writes_nothing(self):
        """Red: slot 100 is safe, slot 101 is missing but saved project
        "Other" refers to it. Parts and Knobs are both first-time, so both
        need a slot. The joined SAVE must refuse before any write, saying
        so, and leave the card as it was. (Before the joined preflight,
        Parts took 100 and Knobs took the referenced slot 101; with only
        the Knobs guard it became a half save.)"""
        c = self.joined_rig()
        self.fill(c, (100, 101), (101,))
        before, native = dict(c.card.samples), dict(c.card.projects)
        log = self.save(c)
        self.assertEqual(c.card.written, [], log)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.card.projects, native)
        self.assertNotIn(101, c.card.samples, "a native-referenced slot is never written")
        self.assertTrue(any("slot" in s.lower() for s in log), log)
        self.assertNotIn("Buddy parts + knobs saved", log)
        self.assertFalse(c.card.session)

    def test_referenced_slot_is_never_the_parts_slot(self):
        """The Parts writer's own guard (#1162) already holds on main: with
        only the referenced slot free, Parts refuses and nothing is written."""
        c = self.joined_rig()
        self.fill(c, (101,), (101,))
        before = dict(c.card.samples)
        log = self.save(c)
        self.assertEqual(c.card.written, [], log)
        self.assertEqual(c.card.samples, before)
        self.assertIn("No unreferenced slot: parts not saved", log)
        self.assertFalse(c.card.session)

    # -- positive -------------------------------------------------------------

    def test_two_safe_slots_save_both_with_one_reference_scan(self):
        """Two safe slots: Parts and Knobs land in them, the native files are
        untouched, every saved project is read once for references and the
        leased pages all come back."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        pages = c.fm1_value("jt_free_pages")
        before, native = dict(c.card.samples), dict(c.card.projects)
        reads = len(c.card.reads)
        log = self.save(c)
        self.assertEqual([slot for slot, _, ok in c.card.written if ok], [100, 101], log)
        self.assertIn("CB Parts 06-0001.wav", c.card.written[0][1])
        self.assertIn("CB Knobs 06-0001.wav", c.card.written[1][1])
        self.assertEqual(log[-1], "Buddy parts + knobs saved")
        self.assertTrue(all(c.card.samples[k] == v for k, v in before.items()))
        self.assertEqual(c.card.projects, native)
        # The knob file (version 3) names the Parts file written just before
        # it: flags (paired, project read), slot 100, generation 1, its size
        # and CRC-32, then the saved Rhythm project's CRC-32.
        parts, knob = c.card.samples[100][1], c.card.samples[101][1]
        self.assertEqual(knob[48], 3)
        self.assertEqual(knob[52:68], bytes([3, 100]) + struct.pack("<HII", 1, len(parts), zlib.crc32(parts))
                         + struct.pack("<I", zlib.crc32(c.card.projects[5][1])))
        scanned = self.project_reads(c, reads)
        self.assertEqual(sorted(scanned), [(3, 7, 5), (3, 7, 5), (3, 7, 9)], "one complete scan, not two")
        self.assertEqual(c.fm1_value("jt_free_pages"), pages, "snapshots and guard leases released")
        self.assertFalse(c.card.session)

    def test_second_save_adds_generation_two_with_one_scan(self):
        """With both files saved once, the next joined SAVE writes generation
        2 of each into new safe slots, keeps generation 1 of each as the
        backup, and still scans the saved projects only once."""
        c = self.joined_rig()
        self.fill(c, (100, 101, 102, 103))
        self.save(c)
        self.assertEqual([s for s, _, _ in c.card.written], [100, 101])
        first = dict(c.card.samples)
        self.reopen_detail(c)
        reads = len(c.card.reads)
        log = self.save(c)
        names = [n for _, n, _ in c.card.written[2:]]
        self.assertEqual([s for s, _, _ in c.card.written[2:]], [102, 103], log)
        self.assertIn("CB Parts 06-0002.wav", names[0])
        self.assertIn("CB Knobs 06-0002.wav", names[1])
        self.assertEqual(c.card.samples[100], first[100], "Parts generation 1 kept")
        self.assertEqual(c.card.samples[101], first[101], "Knobs generation 1 kept")
        self.assertEqual(log[-1], "Buddy parts + knobs saved")
        self.assertEqual(sorted(self.project_reads(c, reads)), [(3, 7, 5), (3, 7, 5), (3, 7, 9)],
                         "one complete scan for both new slots")

    def test_new_native_project_before_knobs_refuses(self):
        """Pacdot, #1014: a new native project that points at slot 101
        appears after Parts. The project directory changed, so Knobs must
        not take 101; Parts stays saved and nothing says both saved."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        done = self.hold_after_parts(c, lambda: c.card.projects.__setitem__(
            10, ("New native project", project("New native project", [101] * 8))))
        log = self.save(c)
        self.assertTrue(done)
        self.assertEqual([s for s, _, _ in c.card.written], [100], log)
        self.assertFalse(101 in c.card.samples, log)
        self.assertNotIn("Buddy parts + knobs saved", log)
        self.assertFalse(c.card.session)

    def test_asymmetric_capacity_refuses_before_parts_rotation(self):
        """Pacdot, #1014: Parts has two generations (it rotates, no new
        slot) but Knobs has one and the card is full. Refuse before Parts
        overwrites anything."""
        c = self.joined_rig()
        self.fill(c, (100, 101, 102, 103))
        self.save(c)
        self.reopen_detail(c)
        self.save(c)
        self.assertEqual([s for s, _, _ in c.card.written], [100, 101, 102, 103])
        c.card.samples[103] = ("103_Other.wav", wav([0] * 32, 48000))
        self.reopen_detail(c)
        before, start = dict(c.card.samples), len(c.card.written)
        log = self.save(c)
        self.assertEqual(c.card.written[start:], [], log)
        self.assertTrue(c.card.samples == before, log)
        self.assertIn("No unreferenced slot for knobs: nothing saved", log)
        self.assertFalse(c.card.session)

    def test_parts_rotation_with_room_for_knobs_saves_both(self):
        """Same as above with a safe slot left for Knobs: one scan, and
        Knobs takes the safe slot. Another file replaced Knobs 2 (103), so
        the only knob file left names Parts 1 (100): Parts keeps that last
        complete pair and overwrites Parts 2 (102), after checking the knob
        record on the card (#1014)."""
        c = self.joined_rig()
        self.fill(c, (100, 101, 102, 103, 104))
        self.save(c)
        self.reopen_detail(c)
        self.save(c)
        c.card.samples[103] = ("103_Other.wav", wav([0] * 32, 48000))
        self.reopen_detail(c)
        start, reads = len(c.card.written), len(c.card.reads)
        log = self.save(c)
        self.assertEqual(log[-1], "Buddy parts + knobs saved", log)
        self.assertEqual([s for s, _, _ in c.card.written[start:]], [102, 104], log)
        self.assertIn("Checking paired parts", log)
        self.assertEqual(sorted(self.project_reads(c, reads)), [(3, 7, 5), (3, 7, 5), (3, 7, 9)], "one scan")

    # -- negatives between the writers -----------------------------------------

    def hold_after_parts(self, c, act):
        """Run `act` once Parts is committed, before Knobs touches the card."""
        answer, done = c.card.answer, []

        def between(msg):
            # Parts is written and read back; the next session is Knobs'.
            if not done and (5, 7, 100) in c.card.reads and msg[:8] == FILES + [0x40]:
                done.append(True)
                act()
            return answer(msg)

        c.card.answer = between
        return done

    def test_new_occupancy_before_knobs_is_not_overwritten(self):
        """Another file takes slot 101 after Parts is written: Knobs must
        see it in a fresh listing and never overwrite it."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        other = ("101_Someone else.wav", wav([5] * 64, 48000))
        done = self.hold_after_parts(c, lambda: c.card.samples.__setitem__(101, other))
        log = self.save(c)
        self.assertTrue(done)
        self.assertEqual(c.card.samples[101], other, log)
        self.assertEqual([s for s, _, _ in c.card.written], [100], log)
        self.assertNotIn("Buddy parts + knobs saved", log)
        self.assertFalse(c.card.session)

    def test_project_change_before_knobs_is_partial_and_recoverable(self):
        """The applied project changes after Parts: Knobs is not written for
        the wrong project, the status says Parts only, and the new Parts
        generation reads back on a fresh host."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        done = self.hold_after_parts(c, lambda: (c.rhythm.apply_project(6), c._hub_in([0xcf, 6])))
        log = self.save(c)
        self.assertTrue(done)
        self.assertEqual([s for s, _, _ in c.card.written], [100], log)
        self.assertTrue(any(s.startswith("Parts saved; knobs") for s in log), log)
        self.assertNotIn("Buddy parts + knobs saved", log)
        self.assertFalse(c.card.session)

    def test_power_lost_during_knobs_write_keeps_parts_and_no_half_knobs(self):
        """Power goes during the knob file's stream: Parts is committed,
        nothing half-written is listed, and the FM-1 never says saved."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        answer, cut = c.card.answer, []

        def power_lost(msg):
            if cut or (c.card.written and msg[:8] == FILES + [0x02]):
                cut.append(msg); return []
            return answer(msg)

        c.card.answer = power_lost
        start = self.mark(c)
        c.fm1_tap("SAVE")
        for _ in range(600):
            c.pump(20)
            if cut: break
        c.pump(500)
        self.assertTrue(cut)
        self.assertEqual([s for s, _, _ in c.card.written], [100])
        self.assertNotIn(101, c.card.samples)
        self.assertNotIn("Buddy parts + knobs saved", self.statuses(c, start))


    def test_retry_after_two_interrupted_saves_keeps_last_complete_parts(self):
        """Pacdot, #1014 (comment 8079686209): A saves Parts 100 + Knobs 101.
        B writes Parts 102 then loses power on Knobs. Retry C must not rotate
        over Parts 100, which A's knob file names: it overwrites B's
        uncommitted Parts 102 instead, so A stays recoverable if C is cut too."""
        c = self.joined_rig()
        self.fill(c, (100, 101, 102, 103))
        self.save(c)
        self.assertEqual([s for s, _, _ in c.card.written], [100, 101])
        a_parts = c.card.samples[100]
        self.reopen_detail(c)
        answer, cut = c.card.answer, []

        def power_lost(msg):
            if cut or (len(c.card.written) == 3 and msg[:8] == FILES + [0x02]):
                cut.append(msg); return []
            return answer(msg)

        c.card.answer = power_lost
        c.fm1_tap("SAVE")
        for _ in range(900):
            c.pump(20)
            if cut: break
        c.pump(500)
        self.assertTrue(cut)
        self.assertEqual([s for s, _, _ in c.card.written], [100, 101, 102])
        c.card.answer = answer
        c.card.session = False
        c.pump(6000)   # the FM-1 times out the dead session
        self.reopen_detail(c)
        start = len(c.card.written)
        log = self.save(c)
        self.assertEqual([s for s, _, _ in c.card.written[start:]], [102, 103], log)
        self.assertEqual(c.card.samples[100], a_parts, "A's Parts survives the retry")
        self.assertEqual(log[-1], "Buddy parts + knobs saved", log)
        parts = c.card.samples[102][1]
        knob = c.card.samples[103][1]
        self.assertEqual(knob[52:64], bytes([3, 102]) + struct.pack("<HII", 3, len(parts), zlib.crc32(parts)))

    def test_stale_pin_after_card_change_reads_the_knob_record(self):
        """Pacdot, #1014 8080519937: Buddy Play saw no knob file, then the
        card changed underneath: A complete (Parts 100 + Knobs 101), B's
        Parts 102 without knobs. The FM-1's memory has no pin for A, so a
        joined SAVE must read the knob record from the card and keep Parts
        100, writing over B's uncommitted Parts 102."""
        from test_song_open_pairing import knobs as paired_knobs
        from test_hub_parts_format_compat import part_file
        c = self.joined_rig()
        self.fill(c, (100, 101, 102, 103))
        a_parts, b_parts = part_file(2, 1), part_file(2, 2)
        c.card.samples[100] = ("100_CB Parts 06-0001.wav", a_parts)
        c.card.samples[101] = ("101_CB Knobs 06-0001.wav",
                               paired_knobs(91, 1, parts=a_parts, slot=100, parts_gen=1, native=c.card.projects[5][1]))
        c.card.samples[102] = ("102_CB Parts 06-0002.wav", b_parts)
        start = len(c.card.written)
        log = self.save(c)
        self.assertEqual(c.card.samples[100][1], a_parts, log)
        self.assertEqual([s for s, _, _ in c.card.written[start:]], [102, 103], log)
        self.assertEqual(log[-1], "Buddy parts + knobs saved", log)

    def test_rhythm_project_saved_during_joined_save_refuses_the_knobs(self):
        """Pacdot, PR 1221: the Rhythm project in the same slot is saved
        after Parts are written, just before the knob SAVE reads it. The
        knobs were frozen against the inspected project, so they aren't
        committed under the new one: Parts only, and the status says why."""
        c = self.joined_rig()
        self.fill(c, (100, 101))
        answer, changed = c.card.answer, []

        def native_save(msg):
            body = list(msg[8:-1])
            if (not changed and c.card.written and msg[7] == 0x01 and len(body) >= 12
                    and not (len(body) >= 20 and body[11] == 1) and tuple(body[8:11]) == (3, 7, 5)):
                name, raw = c.card.projects[5]
                c.card.projects[5] = (name, raw[:-1] + bytes([raw[-1] ^ 1]))
                changed.append(True)
            return answer(msg)

        c.card.answer = native_save
        log = self.save(c)
        self.assertTrue(changed, log)
        self.assertEqual([s for s, _, _ in c.card.written], [100], log)
        self.assertNotIn(101, c.card.samples)
        self.assertEqual(log[-1], "Parts saved; Rhythm project changed", log)
        self.assertFalse(c.card.session)

# Inherited knob tests run from test_buddy_play_knob_hub.py, not here.
for _name in dir(knobs.BuddyPlayKnobHub):
    if _name.startswith("test_") and _name not in JoinedSavePreflight.__dict__:
        setattr(JoinedSavePreflight, _name, None)


if __name__ == "__main__":
    unittest.main()
