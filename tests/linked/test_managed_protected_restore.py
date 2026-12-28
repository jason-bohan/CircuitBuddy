"""#1231: explicit historical restore to a fresh native pad, test-only."""
import shutil
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import chain
import test_managed_cold_protected_native as cold_src
import test_managed_retained_previous_open as historical
from test_hub_song_open import text_hash


def instrument_restore(folder):
    replace = historical.intent.replace_file
    shutil.copy2(Path(__file__).with_name("managed_protected_restore.h"), folder)
    f = "managed_retained_previous_open.h"
    declarations = """
enum { RR_TARGET_SLOT_STATE=14 };
static void rr_begin(void),rr_abort(void);
static int rr_directory(const uint8_t *,unsigned),rr_native_byte(unsigned,uint8_t),rr_native_done(void),rr_poll(void);
static int rr_input(struct sb_state *,struct sb_manual_guide *,uint32_t);
"""
    replace(folder, f, '#include "retained_native_locator.h"', '#include "retained_native_locator.h"\n' + declarations)
    replace(folder, f, 'rh_queue(RH_LIST);direct_status("Checking retained native project");',
            'rr_begin();direct_status("Checking protected native source");')
    replace(folder, f, "static void rh_context_closed(void){",
            "static void rh_context_closed(void){\n    rr_abort();")
    replace(folder, f, "static int rh_directory(const uint8_t *h,unsigned n){",
            "static int rh_directory(const uint8_t *h,unsigned n){\n    if(rr_directory(h,n))return 1;")
    replace(folder, f, "static int rh_byte(unsigned pos,uint8_t b){",
            "static int rh_byte(unsigned pos,uint8_t b){\n    if(rr_native_byte(pos,b))return 1;")
    replace(folder, f, "static int rh_native_done(void){",
            "static int rh_native_done(void){\n    if(rr_native_done())return 1;")
    replace(folder, f, "static int rh_poll(void){",
            "static int rh_poll(void){\n    if(rh.stage>=6)return rr_poll();")
    replace(folder, f, "static int rh_input(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,uint32_t push){",
            "static int rh_input(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,uint32_t push){\n"
            "    if(rr_input(s,g,push))return 1;")
    replace(folder, f, "rh.stage==RH_READ || rh.stage==RH_CONFIRM?rh.target:fallback;",
            "rh.stage==RH_READ || rh.stage==RH_CONFIRM || rh.stage==RR_TARGET_SLOT_STATE?rh.target:fallback;")
    path = folder / f
    path.write_text(path.read_text() + '\n#include "managed_protected_restore.h"\n')
    f = "hub-song-browser.h"
    replace(folder, f, "static unsigned sb_slot(void){",
            "static unsigned rr_pcm_slot(unsigned);\nstatic unsigned sb_slot(void){\n"
            "    if(direct.job==DR_SONG_PCM_READ && rr_pcm_slot(255)!=255)return rr_pcm_slot(255);")
    replace(folder, f, "static void sb_pcm_read_byte(unsigned pos,uint8_t b){",
            "static int rr_pcm_byte(unsigned,uint8_t);\nstatic void sb_pcm_read_byte(unsigned pos,uint8_t b){\n    if(rr_pcm_byte(pos,b))return;")
    replace(folder, f, "static int sb_pcm_read_done(void){",
            "static int rr_pcm_done(void);\nstatic int sb_pcm_read_done(void){\n    if(rr_pcm_done())return 1;")
    replace(folder, "hub-parts-file.h", "static void hpf_reply(const uint8_t *h,unsigned n){",
            "static int rr_reply(const uint8_t *,unsigned);\nstatic void hpf_reply(const uint8_t *h,unsigned n){\n    if(rr_reply(h,n))return;")
    replace(folder, "app.c", 'else if(!strcmp(what,"rh_stage"))*got=rh.stage;',
            'else if(!strcmp(what,"rh_stage"))*got=rh.stage;\n'
            '    else if(!strcmp(what,"rr_complete"))*got=rr.complete;\n'
            '    else if(!strcmp(what,"rr_failed_stage"))*got=rr.failed_stage;\n'
            '    else if(!strcmp(what,"rr_failed_n"))*got=rr.failed_n;\n'
            '    else if(!strcmp(what,"rr_failed_bad"))*got=rr.failed_bad;\n'
            '    else if(!strcmp(what,"rr_failed_line"))*got=rr.failed_line;\n'
            '    else if(!strcmp(what,"rr_failed_job"))*got=rr.failed_job;\n'
            '    else if(!strcmp(what,"rr_failed_phase"))*got=rr.failed_phase;\n'
            '    else if(!strcmp(what,"rr_failed_pos"))*got=rr.failed_pos;')


class ManagedProtectedRestore(cold_src.ManagedColdProtectedNative):
    @classmethod
    def setUpClass(cls):
        instrument = historical.previous.instrument_previous

        def reader(folder):
            instrument(folder)
            historical.instrument_historical(folder)
            instrument_restore(folder)

        with patch.object(historical.previous, "instrument_previous", side_effect=reader):
            super().setUpClass()

    def media(self):
        writer = self.prepare_b(rename=False)
        _, dispatched = self.execute_protected(writer)
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        files, projects = dict(writer.card.samples), dict(writer.card.projects)
        writer.close()
        name, raw = projects[1]
        changed = bytearray(raw)
        changed[0x28D30] ^= 1
        projects[1] = name, bytes(changed)
        return projects, files

    def open_current_guide(self, projects, files):
        base = self.projects
        try:
            self.projects = projects
            card = cold_src.protection.locator.post.retention.RetentionCard
            with patch.object(chain, "SyntheticCard", card):
                c = self.cold(files)
            c.card.accept_writes = True
            return c
        finally:
            self.projects = base

    initiate_previous = historical.ManagedRetainedPreviousOpen.initiate_previous

    def test_explicit_restore_then_select_fresh_native_pad(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        before = dict(c.card.projects)
        start = self.initiate_previous(c)
        self.assertEqual(c.fm1_value("rh_stage"), 9, tuple(c.fm1_value(k) for k in ("rr_failed_stage","rr_failed_n","rr_failed_bad","rr_failed_line","rr_failed_job","rr_failed_phase","rr_failed_pos","ns_open","songs_test_guide_stage")))
        self.assertEqual(c.fm1_value("rh_target"), 2)
        self.assertFalse(c.card.native_writes)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.fm1_tap("SEL")
        c.pump(40000)
        if c.fm1_value("rh_stage")!=3:
            print("RESTORE LOG",[(way,m[:22],len(m)) for _,way,m in c.hub_log[start:] if m[:1]==[240]][-25:],c.card.native_writes,flush=True)
        self.assertEqual(c.fm1_value("rh_stage"), 3, tuple(c.fm1_value(k) for k in ("rr_failed_stage","rr_failed_n","rr_failed_bad","rr_failed_line","rr_failed_job","rr_failed_phase","rr_failed_pos","ns_open","songs_test_guide_stage")))
        self.assertEqual(c.fm1_value("rr_complete"), 1)
        self.assertEqual(c.card.native_writes, [2])
        self.assertEqual(c.card.projects[2][1], self.projects[5][1])
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.to_bridge("rhythm", [0xCF, 1])   # stale edited native pad
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(1000)
        self.assertEqual(c.fm1_value("rh_stage"), 3, tuple(c.fm1_value(k) for k in ("rr_failed_stage","rr_failed_n","rr_failed_bad","rr_failed_line","rr_failed_job","rr_failed_phase","rr_failed_pos","ns_open","songs_test_guide_stage")))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.to_bridge("rhythm", [0xCF, 2])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 1)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[2][1]))
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertTrue(all(c.card.projects[k] == v for k, v in before.items()))
        self.assertTrue(c.card.samples == files)
        self.assertFalse(c.card.written)
        self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                             for _, way, m in c.hub_log[start:]))

    def test_restore_cancel_or_changed_inventory_never_writes(self):
        projects, files = self.media()
        for mode in ("cancel", "occupied", "rename", "corrupt"):
            with self.subTest(mode=mode):
                c = self.open_current_guide(projects, files)
                self.initiate_previous(c)
                self.assertEqual(c.fm1_value("rh_stage"), 9)
                self.assertFalse(c.card.native_writes)
                expected_files = dict(files)
                if mode == "cancel":
                    c.fm1_tap("HOME")
                    c.pump(1500)
                    self.assertEqual(c.fm1_value("rh_stage"), 0)
                else:
                    if mode == "occupied":
                        c.card.projects[2] = ("02_Occupied.ncs", projects[5][1])
                    elif mode == "rename":
                        _, raw = c.card.samples[5]
                        expected_files[5] = ("05_Renamed.wav", raw)
                        c.card.samples[5] = expected_files[5]
                    else:
                        name, raw = c.card.samples[5]
                        data = bytearray(raw)
                        data[164] ^= 1
                        expected_files[5] = (name, bytes(data))
                        c.card.samples[5] = expected_files[5]
                    c.fm1_tap("SEL")
                    c.pump(30000)
                    self.assertEqual(c.fm1_value("ns_open"), 6)
                    if mode == "occupied":
                        self.assertEqual(c.card.projects[2], ("02_Occupied.ncs", projects[5][1]))
                self.assertFalse(c.card.native_writes)
                self.assertTrue(c.card.samples == expected_files)
                self.assertEqual(c.fm1_value("ns_notes"), 0)
                c.close()

    def test_transport_start_during_header_never_commits_native(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        before = dict(c.card.projects)
        self.initiate_previous(c)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        answer, starts = c.card.answer, []
        prefix = cold_src.protection.locator.post.retention.knobs.FILES

        def peer(msg):
            replies = answer(msg)
            if msg[:8] == prefix + [1] and msg[16:20] == [3, 7, 2, 1] and not starts:
                starts.append(True)
                c._hub_in([0xFA])
            return replies

        c.card.answer = peer
        c.fm1_tap("SEL")
        c.pump(30000)
        self.assertTrue(starts)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.projects == before)
        self.assertTrue(c.card.samples == files)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.fm1_value("rr_complete"))

    def test_stripped_source_refuses_previous_but_current_still_opens(self):
        projects, files = self.media()
        stripped = dict(files)
        name, data = stripped[5]
        # A legal silent PCM re-encode with the same filename, but its
        # private native chunk is missing; it cannot be a historical source.
        stripped[5] = name, data[:4] + (4836).to_bytes(4, "little") + data[8:36] + data[-4808:]
        c = self.open_current_guide(projects, stripped)
        self.initiate_previous(c)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.samples == stripped)
        c.close()
        current = self.open_current_guide(projects, stripped)
        start = len(current.hub_log)
        current.fm1_tap("SEL")
        current.pump(20000)
        self.assertEqual(current.fm1_value("ns_open"), 7)
        self.assertEqual(current.fm1_value("ns_applied_gen"), 2)
        self.assertNotEqual(self.last_cutoff(start), self.cutoff)
        self.assertFalse(current.card.native_writes)


for _name in dir(cold_src.ManagedColdProtectedNative):
    if _name.startswith("test_") and _name not in ManagedProtectedRestore.__dict__:
        setattr(ManagedProtectedRestore, _name, None)

if __name__ == "__main__":
    unittest.main()
