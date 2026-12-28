"""#1231: reuse one exact editable audition after cold restart, never overwrite edits."""
import unittest
from unittest.mock import patch

import test_managed_protected_restore_ownership as ownership
from test_hub_song_open import text_hash
from test_managed_retained_locator import name as retained_name


def instrument_audition(folder):
    replace = ownership.pool.restore.historical.intent.replace_file
    f = "managed_protected_restore.h"
    replace(folder, f, "RR_VERIFY_PCM,RR_FINAL_PCM,RR_REFS };",
            "RR_VERIFY_PCM,RR_FINAL_PCM,RR_REFS,RR_CANDIDATE };")
    replace(folder, f, "    uint32_t crc;\n    uint8_t prior[8],map[8]",
            "    uint32_t crc;\n    unsigned free_target,candidate,exact_target,exact_count,candidate_bad,reused;\n"
            "    uint8_t candidates[8],blocked[8];\n    uint8_t prior[8],map[8]")
    replace(folder, f, "static int rr_directory(const uint8_t *h,unsigned n){", """
static unsigned rr_audition_name(char *out,unsigned target){
    unsigned n=rnl_name(out,rh.pack,rh.source,rh.gen,target,rh.native,rh.title);
    if(n)out[3]='A';
    return n;
}
static int rr_candidate_match(unsigned slot,const uint8_t *name,unsigned len){
    char expected[RNL_NAME+1];unsigned n=rr_audition_name(expected,slot);
    return n && n==len && !memcmp(name,expected,n);
}
static unsigned rr_orphan_project(const uint8_t *s,unsigned n){
    unsigned p=sc_archive_project(s,n,1);
    if(p)return p;
    unsigned i=0;while(i<n && sc_digit(s[i]))i++;
    if(i && i<n && s[i]=='_'){s+=i+1;n-=i+1;}
    if(n>=12 && sc_ci(s,"CB Native ",10) && sc_digit(s[10]) && sc_digit(s[11])){
        p=(s[10]-'0')*10u+s[11]-'0';return p<=64?p:0;
    }
    return 0;
}
static int rr_audition_choice(void){
    if(rr.exact_count>1){rr_fail();return 1;}
    if(rr.exact_count==1){
        rh.target=rr.exact_target;rr.reused=1;rr_queue(RR_FINAL_PCM);return 1;
    }
    if(rr.free_target>=64){rr_fail();return 1;}
    rh.target=rr.free_target;
    rr.name_len=rr_audition_name(rr.name,rh.target);
    if(!rr.name_len){rr_fail();return 1;}
    struct sb_state *s=sb();struct sb_manual_guide *g=sb_guide(sb_deps(s));
    sb_end_read();rh.stage=RR_APPROVE;g->stage=SG_PROJECT;g->queued=g->busy=0;s->phase=SB_READY;
    direct_status("SEL: recover to empty pad");app_redraw();return 1;
}
static int rr_candidate_next(void){
    while(rr.candidate<64 && !prg_has(rr.candidates,rr.candidate))rr.candidate++;
    if(rr.candidate==64)return rr_audition_choice();
    rh.target=rr.candidate++;rr.candidate_bad=0;rr_queue(RR_CANDIDATE);return 1;
}
static int rr_directory(const uint8_t *h,unsigned n){""")
    path = folder / f
    text = path.read_text()
    a = text.index("    if(stage==RR_PROJECTS){")
    b = text.index("\n    }", a) + len("\n    }")
    replace(folder, f, text[a:b], """
    if(stage==RR_PROJECTS){
        if(!prg_has(rr.map,rh.source)){rr_fail();return 1;}
        unsigned i=0;while(i<64 && (prg_has(rr.map,i)||prg_has(rr.blocked,i)))i++;
        rr.free_target=i;rr.count=rh.rows;memcpy(rr.prior,rr.map,8);memcpy(rr.prior_crc,rr.dir_crc,4);
        rr.candidate=rr.exact_count=0;rr.exact_target=255;return rr_candidate_next();
    }""")
    replace(folder, f, "rr.map[slot/8]|=(uint8_t)(1u<<(slot%8));",
            "rr.map[slot/8]|=(uint8_t)(1u<<(slot%8));\n"
            "            if(stage==RR_PROJECTS && !prg_has(rr.blocked,slot) && rr_candidate_match(slot,h+11,end-11))"
            "rr.candidates[slot/8]|=(uint8_t)(1u<<(slot%8));")
    replace(folder, f, "if(stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM)rh.matches=0;",
            "if(stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM){rh.matches=0;memset(rr.blocked,0,8);}")
    replace(folder, f, "if(pcm){\n            char name[32];",
            "if(pcm){\n            unsigned orphan=rr_orphan_project(h+11,end-11);\n"
            "            if(orphan)rr.blocked[(orphan-1)/8]|=(uint8_t)(1u<<((orphan-1)%8));\n"
            "            char name[32];")
    replace(folder, f, "if(rh.matches!=1){rr_fail();return 1;}\n        rr_queue(stage==RR_PCM?",
            "if(rh.matches!=1 || (stage!=RR_PCM && prg_has(rr.blocked,rh.target))){rr_fail();return 1;}\n"
            "        rr_queue(stage==RR_PCM?")
    replace(folder, f, "stage==RR_RECHECK || stage==RR_WRITE || stage==RR_TARGET || stage==RR_POST)",
            "stage==RR_RECHECK || stage==RR_WRITE || stage==RR_TARGET || stage==RR_POST || stage==RR_CANDIDATE)")
    replace(folder, f, "static int rr_native_byte(unsigned pos,uint8_t b){",
            """static int rr_native_byte(unsigned pos,uint8_t b){
    if(rh.stage==RR_CANDIDATE){
        uint8_t expected=0;
        if(pos!=rh.n || pos>=CB_RUSE_PROJECT_SIZE || !nas_read(&rh.spool,&expected))rh.bad=1;
        else if(expected!=b)rr.candidate_bad=1;
        rh.n++;return 1;
    }""")
    replace(folder, f, "static int rr_native_done(void){",
            """static int rr_native_done(void){
    if(rh.stage==RR_CANDIDATE){
        if(!rr_context() || rh.bad || rh.n!=CB_RUSE_PROJECT_SIZE || direct.declared!=CB_RUSE_PROJECT_SIZE ||
           direct_slot()!=rh.target || !nas_end(&rh.spool)){rr_fail();return 1;}
        if(!rr.candidate_bad && ~direct.crc==rh.native){rr.exact_count++;rr.exact_target=rh.target;}
        return rr_candidate_next();
    }""")
    replace(folder, f, "rh.stage==RR_TARGET?DR_SONG_PROJECT:DR_SONG_PROJECTS;",
            "(rh.stage==RR_TARGET || rh.stage==RR_CANDIDATE)?DR_SONG_PROJECT:DR_SONG_PROJECTS;")
    f = "managed_retained_previous_open.h"
    replace(folder, f, "rh.stage==RR_TARGET_SLOT_STATE?rh.target:fallback;",
            "rh.stage==RR_TARGET_SLOT_STATE || rh.stage==19?rh.target:fallback;")
    replace(folder, "app.c", 'else if(!strcmp(what,"rr_refs_next"))*got=rr_refs_next;',
            'else if(!strcmp(what,"rr_refs_next"))*got=rr_refs_next;\n'
            '    else if(!strcmp(what,"rr_reused"))*got=rr.reused;')


class ManagedNativeAuditionReuse(ownership.ManagedProtectedRestoreOwnership):
    @classmethod
    def setUpClass(cls):
        instrument = ownership.instrument_restore_refs

        def reader(folder):
            instrument(folder)
            instrument_audition(folder)

        with patch.object(ownership, "instrument_restore_refs", side_effect=reader):
            super().setUpClass()

    def restore_first(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        self.initiate_previous(c)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        c.fm1_tap("SEL")
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.card.native_writes, [2])
        label, raw = c.card.projects[2]
        self.assertEqual(len(label), 27)
        self.assertEqual(label[3:5], "A1")
        self.assertTrue(raw == self.projects[5][1])
        result = dict(c.card.projects), dict(c.card.samples)
        c.close()
        return result

    def test_cold_reuse_exact_audition_needs_no_further_native_write(self):
        projects, files = self.restore_first()
        c = self.open_current_guide(projects, files)
        start = self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.fm1_value("rr_reused"), 1)
        self.assertEqual(c.fm1_value("rh_target"), 2)
        self.assertFalse(c.card.native_writes)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.to_bridge("rhythm", [0xCF, 2])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 1)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.samples == files)

    def test_edited_audition_is_never_overwritten_and_duplicate_exact_refuses(self):
        projects, files = self.restore_first()
        edited = dict(projects)
        name, raw = edited[2]
        changed = bytearray(raw)
        changed[0x28D30] ^= 1
        edited[2] = name, bytes(changed)
        c = self.open_current_guide(edited, files)
        self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        self.assertEqual(c.fm1_value("rh_target"), 3)
        self.assertFalse(c.card.native_writes)
        c.fm1_tap("SEL")
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.card.native_writes, [3])
        self.assertTrue(c.card.projects[2] == edited[2])
        self.assertTrue(c.card.projects[3][1] == raw)
        c.close()

        dup = dict(projects)
        # A valid physical locator for the same exact previous A, not a
        # malformed name: two exact candidates are ambiguous.
        import zlib
        label = retained_name(7, 5, 1, 3, zlib.crc32(raw), zlib.crc32(files[4][1][44:120]))
        dup[3] = label[:3] + "A" + label[4:], raw
        c = self.open_current_guide(dup, files)
        self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertFalse(c.card.native_writes)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertTrue(c.card.samples == files)

    def test_orphan_archive_blocks_empty_pad_and_late_orphan_refuses(self):
        projects, files = self.media()
        existing = dict(files)
        # Known archive family with malformed suffix still owns logical pad 2.
        existing[9] = ("09_CB Parts 03-malformed.wav", b"keep orphan")
        c = self.open_current_guide(projects, existing)
        self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        self.assertEqual(c.fm1_value("rh_target"), 3)
        self.assertFalse(c.card.native_writes)
        c.card.samples[10] = ("10_CB Native 04-orphan.wav", b"keep late orphan")
        c.fm1_tap("SEL")
        c.pump(80000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertFalse(c.card.native_writes)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertEqual(c.card.samples[9], existing[9])
        self.assertEqual(c.card.samples[10], ("10_CB Native 04-orphan.wav", b"keep late orphan"))


for _name in dir(ownership.ManagedProtectedRestoreOwnership):
    if _name.startswith("test_") and _name not in ManagedNativeAuditionReuse.__dict__:
        setattr(ManagedNativeAuditionReuse, _name, None)

if __name__ == "__main__":
    unittest.main()
