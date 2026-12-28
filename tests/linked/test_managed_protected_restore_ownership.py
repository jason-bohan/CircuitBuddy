"""#1231: prove protected PCM ownership before and after historical restore."""
import unittest
from unittest.mock import patch

import test_managed_native_pool_spool as pool
import test_managed_protected_native_container as protected
from rhythm_project_format import SAMPLE_SLOTS_AT


def instrument_restore_refs(folder):
    replace = pool.restore.historical.intent.replace_file
    f = "managed_protected_restore.h"
    replace(folder, f, "RR_TARGET,RR_POST,RR_VERIFY_PCM,RR_FINAL_PCM };",
            "RR_TARGET,RR_POST,RR_VERIFY_PCM,RR_FINAL_PCM,RR_REFS };")
    replace(folder, f, "static void rr_failure(unsigned line){",
            "static unsigned rr_refs_next;\n"
            "static int rr_ref_start(unsigned),rr_ref_poll(void);\n"
            "static void rr_failure(unsigned line){if(rh.stage==RR_REFS)prg_release(PRG_PARTS);")
    replace(folder, f, "static void rr_abort(void){",
            "static void rr_abort(void){\n    if(rh.stage==RR_REFS)prg_release(PRG_PARTS);")
    path = folder / f
    source = path.read_text()
    a = source.index("static int rr_pcm_done(void){")
    b = source.index("\n}", a) + 2
    old = source[a:b]
    start = old.index("    if(stage==RR_READ){rr_queue(RR_PROJECTS);return 1;}")
    new = old[:start].replace("struct sb_manual_guide *g=sb_guide(d);", "") + """
    if(stage==RR_READ)return rr_ref_start(RR_PROJECTS);
    if(stage==RR_RECHECK)return rr_ref_start(RR_FRESH);
    return rr_ref_start(0);
}
"""
    guide = old[old.index("    rr.complete=1;"):].replace("ns_o.native_file=native;", "ns_o.native_file=(struct srb_file){CB_RUSE_PROJECT_SIZE,rh.native,1};")
    helper = """
static int rr_finish_guide(void){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);struct sb_manual_guide *g=sb_guide(d);
    if(!rr_context()){rr_fail();return 1;}
""" + guide + """
static int rr_ref_start(unsigned next){
    if(!rr_context() || !prg_start(PRG_PARTS,rh.pack)){rr_fail();return 1;}
    rr_refs_next=next;rh.stage=RR_REFS;return 1;
}
static int rr_ref_poll(void){
    if(rh.stage!=RR_REFS)return 0;
    if(!rr_context() || prg_owner()!=PRG_PARTS){rr_fail();return 1;}
    int state=prg_tick();
    if(state<0){rr_fail();return 1;}
    if(!state && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending){
        if(!prg_available(PRG_PARTS,rr.pcm)){rr_fail();return 1;}
        prg_release(PRG_PARTS);
        if(rr_refs_next)rr_queue(rr_refs_next);else rr_finish_guide();
    }
    return 1;
}
"""
    replace(folder, f, old, new + helper)
    replace(folder, f, "if(rh.stage<RR_PCM)return 0;",
            "if(rh.stage==RR_REFS)return rr_ref_poll();\n    if(rh.stage<RR_PCM)return 0;")
    replace(folder, "hub-parts-file.h", "static void hpf_poll(void){",
            "static int rr_ref_poll(void);\nstatic void hpf_poll(void){\n    if(rr_ref_poll())return;")
    replace(folder, "app.c", 'else if(!strcmp(what,"nas_pages"))*got=rh.spool.pages;',
            'else if(!strcmp(what,"nas_pages"))*got=rh.spool.pages;\n'
            '    else if(!strcmp(what,"rr_refs_next"))*got=rr_refs_next;')


class ManagedProtectedRestoreOwnership(pool.ManagedNativePoolSpool):
    @classmethod
    def setUpClass(cls):
        instrument = pool.instrument_pool

        def reader(folder):
            instrument(folder)
            instrument_restore_refs(folder)

        with patch.object(pool, "instrument_pool", side_effect=reader):
            super().setUpClass()

    @staticmethod
    def assign_reserved(c):
        name, raw = c.card.projects[0]
        changed = bytearray(raw)
        changed[SAMPLE_SLOTS_AT] = 5
        c.card.projects[0] = name, bytes(changed)

    def test_unreferenced_control_reopens_previous(self):
        super().test_restore_uses_bounded_spool_and_releases_on_apply()

    def test_reserved_source_referenced_before_restore_refuses(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        self.assign_reserved(c)
        before = dict(c.card.projects)
        self.initiate_previous(c)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.projects == before)
        self.assertTrue(c.card.samples == files)

    def test_reference_changed_after_confirm_or_restore_refuses_buddy_apply(self):
        projects, files = self.media()
        for after in (False, True):
            with self.subTest(after=after):
                c = self.open_current_guide(projects, files)
                start = self.initiate_previous(c)
                self.assertEqual(c.fm1_value("rh_stage"), 9)
                answer, changed = c.card.answer, []
                prefix = protected.locator.post.retention.knobs.FILES

                def peer(msg, changed=changed, prefix=prefix, c=c, after=after, answer=answer):
                    if (not changed and msg[:8] == prefix + [1] and msg[16:20] == [3, 7, 0, 2]
                            and c.fm1_value("rh_stage") == 18
                            and c.fm1_value("rr_refs_next") == (0 if after else 11)):
                        self.assign_reserved(c)
                        changed.append(True)
                    return answer(msg)

                c.card.answer = peer
                c.fm1_tap("SEL")
                c.pump(80000)
                self.assertTrue(changed)
                self.assertEqual(c.fm1_value("ns_open"), 6)
                self.assertEqual(c.fm1_value("nas_pages"), 0)
                self.assertEqual(c.card.native_writes, [2] if after else [])
                self.assertEqual(c.fm1_value("ns_notes"), 0)
                self.assertIsNone(self.last_cutoff(start))
                self.assertTrue(c.card.samples == files)
                c.close()


for _name in dir(pool.ManagedNativePoolSpool):
    if _name.startswith("test_") and _name not in ManagedProtectedRestoreOwnership.__dict__:
        setattr(ManagedProtectedRestoreOwnership, _name, None)


if __name__ == "__main__":
    unittest.main()
