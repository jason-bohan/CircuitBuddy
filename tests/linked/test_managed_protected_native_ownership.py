"""#1231: protected PCM must remain unreferenced across native SAVE."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_managed_protected_native_container as protected
import test_managed_protected_save_spool as writer_spool
from rhythm_project_format import SAMPLE_SLOTS_AT


def instrument_ownership(folder):
    replace = protected.locator.post.retention.intent.replace_file

    def edit(old, new):
        replace(folder, "app.c", old, new)

    edit("static void nw_drop(void);", "static void nw_drop(void);\n"
         "static int nw_reference_poll(void),nw_target_safe(void);\n"
         "static unsigned nw_reference_active;")
    edit("static void nw_drop(void){nas_release(&ns_b.spool);ns_b.active=0;}",
         "static void nw_drop(void){nas_release(&ns_b.spool);ns_b.active=0;nw_reference_active=0;}")
    edit("memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);\n    ns_r.active=ns_r.native_read=0;",
         "memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);\n"
         "    memcpy(ns_b.prior,g->projects,8);memcpy(ns_b.prior_crc,g->dir_crc,4);ns_b.count=g->total;\n"
         "    ns_r.active=ns_r.native_read=0;")
    edit("    ns_b.active=0;ns_r_end_prior();return 1;",
         """    ns_b.active=0;direct_end();
    if(!prg_start(PRG_PARTS,ns_pf_target.pack)){ns_b_fail("Protected source references unverified");return 1;}
    nw_reference_active=1;return 1;""")
    edit("static int ns_pf_poll(void){", "static int ns_pf_poll(void){\n    if(nw_reference_poll())return 1;")
    edit("static int ns_r_list_done(struct hpf_state *f,unsigned safe,unsigned final){",
         """static int ns_r_list_done(struct hpf_state *f,unsigned safe,unsigned final){
    if((final || ns_pf_phase==NSP_POST_LIST) && !nw_target_safe()){
        if(final && f){direct_end();f->phase=HPF_IDLE;f->load_pending=0;hpf_release();bp_store_drop_snapshot();}
        ns_r_refuse("Protected native source referenced or unverified");return 1;
    }""")
    path = folder / "app.c"
    anchor = '#include "managed_protected_native_container.h"'
    edit(anchor, anchor + """
static int nw_target_safe(void){
    return rnp.verified && prg_available(PRG_PARTS,rnp.target);
}
static int nw_reference_poll(void){
    if(!nw_reference_active)return 0;
    if(!ns_pf_match() || prg_owner()!=PRG_PARTS){ns_r_refuse("Protected source references changed");return 1;}
    int state=prg_tick();
    if(state<0){ns_r_refuse("Protected source references unverified");return 1;}
    if(!state && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending){
        struct pack_ref_guard *g=prg();
        if(!nw_target_safe() || g->total!=ns_b.count || memcmp(g->projects,ns_b.prior,8) ||
           memcmp(g->dir_crc,ns_b.prior_crc,4)){
            ns_r_refuse("Protected native source referenced or directory changed");return 1;
        }
        nw_reference_active=0;ns_r_end_prior();
    }
    return 1;
}
""")
    assert path.exists()
    edit('else if(!strcmp(what,"nw_pages"))*got=ns_b.spool.pages;',
         'else if(!strcmp(what,"nw_pages"))*got=ns_b.spool.pages;\n'
         '    else if(!strcmp(what,"nw_reference_active"))*got=nw_reference_active;')


class ManagedProtectedNativeOwnership(writer_spool.ManagedProtectedSaveSpool):
    @classmethod
    def setUpClass(cls):
        instrument = writer_spool.instrument_writer_pool

        def writer(folder):
            instrument(folder)
            instrument_ownership(folder)

        with patch.object(writer_spool, "instrument_writer_pool", side_effect=writer):
            super().setUpClass()

    @staticmethod
    def assign_container(c, project):
        title, raw = c.card.projects[project]
        changed = bytearray(raw)
        changed[SAMPLE_SLOTS_AT] = 5
        c.card.projects[project] = title, bytes(changed)

    def test_unreferenced_control_publishes(self):
        super().test_save_retains_authoritative_source_without_consuming_native_pad()

    def test_other_project_references_container_during_precommit_rescan(self):
        c = self.prepare_b(rename=False)
        answer, changed = c.card.answer, []
        files = protected.locator.post.retention.knobs.FILES

        def peer(msg):
            if (not changed and msg[:8] == files + [1] and msg[16:20] == [3, 7, 0, 2]
                    and c.fm1_value("nw_reference_active")):
                self.assign_container(c, 0)
                changed.append(True)
            return answer(msg)

        c.card.answer = peer
        _, dispatched = self.execute_protected(c)
        self.assertTrue(changed)
        self.assertFalse(dispatched)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertTrue(c.card.samples[5] == self.container)
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertFalse(c.card.native_writes)

    def test_new_native_or_other_project_references_container_after_result(self):
        for project in (5, 0):
            with self.subTest(project=project):
                c = self.prepare_b(rename=False)

                def mutate(guest, project=project):
                    self.assign_container(guest, project)

                _, dispatched = self.execute_protected(c, mutate=mutate)
                self.assertEqual(len(dispatched), 1)
                self.assertEqual(c.fm1_value("ns_refused"), 1)
                self.assertEqual(c.fm1_value("nw_pages"), 0)
                self.assertTrue(c.card.samples[5] == self.container)
                self.assertEqual([w[0] for w in c.card.written], [5])
                self.assertFalse(c.card.native_writes)
                c.close()

    def test_raw_pack_copy_keeps_protected_source_independently_recoverable(self):
        c = self.prepare_b(rename=False)
        _, dispatched = self.execute_protected(c)
        self.assertEqual(len(dispatched), 1)
        files, projects = dict(c.card.samples), dict(c.card.projects)
        self.assertEqual(self.cold_container(files), "VERIFIED 5")
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "original"
            copied = Path(folder) / "copied"
            (original / "PCM").mkdir(parents=True)
            (original / "Sessions").mkdir()
            def caption(slot, name, suffix):
                prefix = f"{slot:02d}_"
                if not name.startswith(prefix):
                    name = prefix + name
                return name if name.lower().endswith(suffix) else name + suffix
            pcm_paths = {slot: caption(slot, name, ".wav") for slot, (name, _) in files.items()}
            native_paths = {slot: caption(slot, name, ".ncs") for slot, (name, _) in projects.items()}
            for slot, (_, raw) in files.items():
                (original / "PCM" / pcm_paths[slot]).write_bytes(raw)
            for slot, (_, raw) in projects.items():
                (original / "Sessions" / native_paths[slot]).write_bytes(raw)
            shutil.copytree(original, copied)
            archived = {slot: (name, (copied / "PCM" / pcm_paths[slot]).read_bytes())
                        for slot, (name, _) in files.items()}
            self.assertTrue(archived == files)
            self.assertTrue(all((copied / "Sessions" / native_paths[slot]).read_bytes() == raw
                                for slot, (_, raw) in projects.items()))
            # The copy must be independently recoverable, not a link to
            # the original. Do not treat a normal WAV re-encode as portable.
            (original / "PCM" / pcm_paths[5]).unlink()
            self.assertEqual(self.cold_container(archived), "VERIFIED 5")
            stripped = dict(archived)
            name, raw = stripped[5]
            stripped[5] = name, raw[:4] + (4836).to_bytes(4, "little") + raw[8:36] + raw[-4808:]
            self.assertEqual(self.cold_container(stripped), "REFUSED")


for _name in dir(writer_spool.ManagedProtectedSaveSpool):
    if _name.startswith("test_") and _name not in ManagedProtectedNativeOwnership.__dict__:
        setattr(ManagedProtectedNativeOwnership, _name, None)


if __name__ == "__main__":
    unittest.main()
