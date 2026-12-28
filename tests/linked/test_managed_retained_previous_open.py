"""#1231: explicit Previous on a physically distinct retained native slot."""
import shutil
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_managed_parts_intent as intent
import test_managed_previous_open as previous
import test_managed_retained_locator as locator
from test_hub_song_open import text_hash


def instrument_historical(folder):
    def replace(file, old, new):
        intent.replace_file(folder, file, old, new)

    for header in ("managed_retained_previous_open.h", "retained_native_locator.h"):
        shutil.copy2(Path(__file__).with_name(header), folder)
    replace("app.c", '#include "direct-rhythm.h"', """
static unsigned rh_archive_project(unsigned);
static int rh_save_block(void);
#include "direct-rhythm.h" """)
    f = "managed_song_cold_open.h"
    replace(f, "NSO_NATIVE };", "NSO_NATIVE, NSO_HIST };")
    replace(f, "static int ns_o_open_active(void);", """
static int ns_o_open_active(void);
static int rh_block_auto(void),rh_poll(void);
static int rh_begin(struct sb_state *,struct song_native_deps *,struct sb_manual_guide *);
""")
    replace(f, "static int ns_o_block_auto(void){", "static int ns_o_block_auto(void){\n    if(rh_block_auto())return 1;")
    replace(f, "        if(!st_finish(&ns_o_title,ns_o.bytes,d->pack,d->project,d->native_crc,ns_o.gen)){",
            "        uint8_t old_crc[4];\n"
            "        for(unsigned i=0;i<4;i++)old_crc[i]=ns_o.gen==1?ns_o.pair[12+i]:d->native_crc[i];\n"
            "        if(!st_finish(&ns_o_title,ns_o.bytes,d->pack,d->project,old_crc,ns_o.gen)){")
    replace(f, "        ns_o.title=(struct srb_file){ns_o.bytes,st_crc(&ns_o_title.record),1};",
            "        ns_o.title=(struct srb_file){ns_o.bytes,st_crc(&ns_o_title.record),1};\n"
            "        if(rh_begin(s,d,g))return 1;")
    replace(f, "static int ns_o_poll(void){", "static int ns_o_poll(void){\n    if(rh_poll())return 1;")
    f = "hub-song-browser.h"
    replace(f, "static void sb_context_changed(void){",
            "static void rh_context_closed(void);\nstatic void sb_context_changed(void){\n    rh_context_closed();")
    replace(f, '#include "managed_song_cold_open.h"',
            '#include "managed_song_cold_open.h"\n#include "managed_retained_previous_open.h"')
    replace(f, "static unsigned sb_slot(void){", "static unsigned rh_native_slot(unsigned);\nstatic unsigned sb_slot(void){")
    replace(f, "d->check_slot):d->project):255;", "d->check_slot):rh_native_slot(d->project)):255;")
    replace(f, "static void sb_native_byte(unsigned pos,uint8_t b){",
            "static int rh_byte(unsigned,uint8_t);\nstatic void sb_native_byte(unsigned pos,uint8_t b){\n"
            "    if(rh_byte(pos,b))return;")
    replace(f, "static int sb_native_done(void){",
            "static int rh_native_done(void);\nstatic int sb_native_done(void){\n    if(rh_native_done())return 1;")
    replace(f, "static void sb_directory(const uint8_t *h,unsigned n){",
            "static void sb_directory(const uint8_t *h,unsigned n){\n    if(rh_directory(h,n))return;")
    replace(f, "    if(k3<0){sb_context_changed();return;}\n    if((push&(1u<<B_SEL)) && so_open_from_guide(s,d,g))return;",
            "    if(k3<0){sb_context_changed();return;}\n    if(rh_input(s,d,g,push))return;\n"
            "    if((push&(1u<<B_SEL)) && so_open_from_guide(s,d,g))return;")
    f = "hub-parts-file.h"
    replace(f, "    if(num[0]!=direct.project+1u || !num[1])return;",
            "    if(num[0]!=rh_archive_project(direct.project)+1u || !num[1])return;")
    replace(f, "if(f->phase==HPF_LOAD_LIST && ks_name_gen(s,len,f->project+1u))hpf_knobs_listed=1;",
            "if(f->phase==HPF_LOAD_LIST && ks_name_gen(s,len,rh_archive_project(f->project)+1u))hpf_knobs_listed=1;")
    replace(f, "static int hpf_save_request(int rhythm){",
            'static int hpf_save_request(int rhythm){\n    if(rh_save_block()){direct_status("Previous version read only");return 1;}')
    replace(f, "static void hpf_join_save(unsigned pack,unsigned project){",
            'static void hpf_join_save(unsigned pack,unsigned project){\n'
            '    if(rh_save_block()){bs_join_status(BS_REFUSED,"Previous version read only");return;}')
    f = "buddy-play-knob-file.h"
    replace(f, "unsigned num[2]={0,ks_name_gen(s,len,direct.project+1u)};",
            "unsigned num[2]={0,ks_name_gen(s,len,rh_archive_project(direct.project)+1u)};")
    replace(f, "static void bp_store_save(void){",
            'static void bp_store_save(void){\n    if(rh_save_block()){direct_status("Previous version read only");return;}')
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"rh_stage"))*got=rh.stage;'
            '\n    else if(!strcmp(what,"rh_source"))*got=rh.source;'
            '\n    else if(!strcmp(what,"rh_target"))*got=rh.target;')


class ManagedRetainedPreviousOpen(locator.ManagedRetainedLocator):
    @classmethod
    def setUpClass(cls):
        instrument = previous.instrument_previous

        def reader(folder):
            instrument(folder)
            instrument_historical(folder)

        with patch.object(previous, "instrument_previous", side_effect=reader):
            super().setUpClass()

    def media(self):
        writer = self.prepare_b(rename=False)
        self.assertEqual(len(self.execute_b(writer, post_change=self.change_native,
                                            probe=False, allow_retention=True)), 1)
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertNotEqual(writer.card.projects[5][1], writer.card.projects[1][1])
        projects, files = dict(writer.card.projects), dict(writer.card.samples)
        writer.close()
        return projects, files

    def open_current_guide(self, projects, files):
        base = self.projects
        try:
            self.projects = projects
            return self.cold(files, expected_title="AA")
        finally:
            self.projects = base

    def initiate_previous(self, c):
        start = len(c.hub_log)
        c.fm1_tap("EDIT")
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.fm1_tap("SEL")
        c.pump(20000)
        return start

    def start_previous(self, c):
        start = self.initiate_previous(c)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2,
                         "retained native project must be guided before older Buddy data applies")
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.fm1_value("rh_source"), 5)
        self.assertEqual(c.fm1_value("rh_target"), 1)
        self.assertFalse(c.card.writes)
        self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                             for _, way, m in c.hub_log[start:]))
        return start

    def test_previous_selects_retained_native_then_restores_logical_archives(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        resident_projects = dict(c.card.projects)
        start = self.start_previous(c)
        # A wrong project, even when explicitly confirmed, never applies A.
        c.to_bridge("rhythm", [0xCF, 0])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(1000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.card.writes)
        # Owner chooses the retained project, not the original B slot.
        c.to_bridge("rhythm", [0xCF, 1])
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertEqual(c.fm1_value("ns_applied_gen"), 1)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[2][1]))
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertEqual(c.card.projects, resident_projects)
        self.assertEqual(c.card.samples, files)
        self.assertFalse(c.card.writes)
        self.assertGreaterEqual(c.card.reads.count((3, 7, 1)), 2)
        self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                             for _, way, m in c.hub_log[start:]))
        c.fm1_tap("SAVE")
        c.pump(1000)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)
        self.assertEqual(c.card.projects, resident_projects)
        # Verify B again on a new host, not by applying A to the original slot.
        c.close()
        current = self.open_current_guide(projects, files)
        start = len(current.hub_log)
        current.fm1_tap("SEL")
        current.pump(15000)
        self.assertEqual(current.fm1_value("ns_open"), 7)
        self.assertEqual(current.fm1_value("ns_applied_gen"), 2)
        self.assertEqual(current.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[5][1]))
        self.assertNotEqual(self.last_cutoff(start), self.cutoff)
        self.assertTrue(all(current.card.projects[k] == v for k, v in projects.items() if k != 0))
        self.assertFalse(current.card.writes)

    def test_cancel_previous_keeps_current_media_and_no_buddy_apply(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        resident_projects = dict(c.card.projects)
        start = self.start_previous(c)
        c.fm1_tap("HOME")
        c.pump(1500)
        self.assertEqual(c.fm1_value("rh_stage"), 0)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)
        self.assertEqual(c.card.projects, resident_projects)

    def test_duplicate_or_missing_locator_refuses_before_any_selection(self):
        projects, files = self.media()
        name, data = projects[1]
        other = next(i for i in range(2, 64) if i not in projects)
        duplicate = {**projects, other: (f"{other:02}" + name[2:], data)}
        missing = {i: entry for i, entry in projects.items() if i != 1}
        for bad in (duplicate, missing):
            with self.subTest(projects=sorted(bad)):
                c = self.open_current_guide(bad, files)
                start = self.initiate_previous(c)
                self.assertEqual(c.fm1_value("ns_open"), 6)
                self.assertEqual(c.fm1_value("ns_notes"), 0)
                self.assertIsNone(self.last_cutoff(start))
                self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                                     for _, way, m in c.hub_log[start:]))
                self.assertFalse(c.card.writes)
                self.assertEqual(c.card.samples, files)
                c.close()

    def test_retained_bytes_changed_after_guide_refuses_older_buddy(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        start = self.start_previous(c)
        name, data = c.card.projects[1]
        changed = bytearray(data)
        changed[0x28D30] ^= 1
        c.card.projects[1] = name, bytes(changed)
        c.to_bridge("rhythm", [0xCF, 1])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)
        self.assertEqual(c.card.projects[5], projects[5])


for _name in dir(locator.ManagedRetainedLocator):
    if _name.startswith("test_") and _name not in ManagedRetainedPreviousOpen.__dict__:
        setattr(ManagedRetainedPreviousOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
