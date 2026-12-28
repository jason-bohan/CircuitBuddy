"""Lease native historical restore bytes from real FM-1 pages, not host RAM."""
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import test_managed_protected_restore as restore


def instrument_pool(folder):
    replace = restore.historical.intent.replace_file
    shutil.copy2(Path(__file__).with_name("native_archive_spool.h"), folder)
    f = "managed_retained_previous_open.h"
    replace(folder, f, '#include "retained_native_locator.h"',
            '#include "retained_native_locator.h"\n#include "native_archive_spool.h"')
    replace(folder, f, "uint8_t raw[CB_RUSE_PROJECT_SIZE]; /* temporary host only */",
            "struct nas_spool spool;")
    replace(folder, f, "static void rh_refuse(void){rh.stage",
            "static void rh_refuse(void){nas_release(&rh.spool);rh.stage")
    replace(folder, f, "    rr_abort();", "    rr_abort();nas_release(&rh.spool);")
    replace(folder, f, "memset(&rh,0,sizeof rh);rh.pack",
            "nas_release(&rh.spool);memset(&rh,0,sizeof rh);nas_init(&rh.spool);rh.pack")
    replace(folder, f, "if(pos!=rh.n || pos>=sizeof rh.raw){rh.bad=1;return 1;}\n"
            "    if(rh.stage==RH_READ){rh.raw[pos]=b;snd_byte(&rh.deps,pos,b);}\n"
            "    else if(rh.raw[pos]!=b)rh.bad=1;",
            "if(pos!=rh.n || pos>=CB_RUSE_PROJECT_SIZE){rh.bad=1;return 1;}\n"
            "    if(rh.stage==RH_READ){if(!nas_append(&rh.spool,b))rh.bad=1;snd_byte(&rh.deps,pos,b);}\n"
            "    else {uint8_t v;if(!nas_read(&rh.spool,&v) || v!=b)rh.bad=1;}")
    replace(folder, f, "if(rh.stage==RH_READ){\n        struct srb_file native",
            "if(rh.stage==RH_READ){\n        if(!nas_seal(&rh.spool,rh.native)){rh_refuse();return 1;}\n"
            "        struct srb_file native")
    replace(folder, f, "if(!ns_o_bound(d,g) || g->stage!=SG_NATIVE){rh_refuse();return 1;}\n    sb_end_read();",
            "if(!ns_o_bound(d,g) || g->stage!=SG_NATIVE || !nas_end(&rh.spool)){rh_refuse();return 1;}\n"
            "    nas_release(&rh.spool);sb_end_read();")
    replace(folder, f, "rh.stage=RH_CONFIRM;rh.n=rh.bad=0;",
            "rh.stage=RH_CONFIRM;nas_rewind(&rh.spool);rh.n=rh.bad=0;")
    replace(folder, f, "if(!s || !d || !g){rh.stage=RH_IDLE;",
            "if(!s || !d || !g){nas_release(&rh.spool);rh.stage=RH_IDLE;")
    f = "managed_protected_restore.h"
    replace(folder, f, "if(stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM)rh.matches=0;",
            "if(stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM)rh.matches=0;\n"
            "    if(stage==RR_RECHECK || stage==RR_WRITE || stage==RR_TARGET || stage==RR_POST)nas_rewind(&rh.spool);")
    replace(folder, f, "if(pos<RR_DATA)return rh.raw[pos-64];",
            "if(pos<RR_DATA){uint8_t b=0;if(!nas_read(&rh.spool,&b))rh.bad=1;return b;}")
    replace(folder, f, "rh.raw[pos-64]=b;snd_byte(&rh.deps,pos-64,b);",
            "if(!rh.bad && !nas_append(&rh.spool,b))rh.bad=1;\n        snd_byte(&rh.deps,pos-64,b);")
    replace(folder, f, "uint32_t crc=~0u;for(unsigned i=0;i<sizeof rh.raw;i++)crc=cb_crc32_byte(crc,rh.raw[i]);",
            "if(stage==RR_READ){if(!nas_seal(&rh.spool,rh.native)){rr_fail();return 1;}}\n"
            "    else if(!nas_end(&rh.spool)){rr_fail();return 1;}\n"
            "    uint32_t crc=rh.spool.crc;")
    replace(folder, f, "if(pos!=rh.n || pos>=sizeof rh.raw || b!=rh.raw[pos])rh.bad=1;",
            "uint8_t actual=0;\n    if(pos!=rh.n || pos>=CB_RUSE_PROJECT_SIZE || !nas_read(&rh.spool,&actual) || b!=actual)rh.bad=1;")
    replace(folder, f, "rh.n!=sizeof rh.raw || direct.declared!=sizeof rh.raw ||",
            "rh.n!=CB_RUSE_PROJECT_SIZE || direct.declared!=CB_RUSE_PROJECT_SIZE || !nas_end(&rh.spool) ||")
    replace(folder, f, "uint8_t b=rh.raw[rr.pos++];rr.grp[j]=b;",
            "uint8_t b=0;if(!nas_read(&rh.spool,&b))rh.bad=1;rr.pos++;rr.grp[j]=b;")
    replace(folder, f, "if(~rr.crc!=rh.native || !hpf_send(b,sizeof b))",
            "if(rh.bad || !nas_end(&rh.spool) || ~rr.crc!=rh.native || !hpf_send(b,sizeof b))")
    replace(folder, f, "plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);",
            "if(rh.bad){rr_fail();return 1;}\n            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);")
    path = folder / f
    path.write_text(path.read_text() + """
/* Test-only occupancy injection after guide validation: simulate live take
   pages without altering any preexisting occupied page. Verify every byte
   and allocation mark before releasing the synthetic occupancy. */
static uint8_t nas_fake[(TRACK_POOL+7)/8];
static unsigned nas_fill(void){
    unsigned free=0,count=0;
    for(unsigned i=0;i<TRACK_POOL;i++)free+=!track_used[i];
    for(unsigned i=0;i<TRACK_POOL && free>4;i++)if(!track_used[i]){
        track_used[i]=1;nas_fake[i/8]|=(uint8_t)(1u<<(i%8));
        for(unsigned j=0;j<TRACK_BLOCK;j++)track_pcm[i][j]=(int16_t)(0xa500u|(i&255u));
        free--;count++;
    }
    return count;
}
static unsigned nas_unfill(void){
    unsigned count=0,bad=0;
    for(unsigned i=0;i<TRACK_POOL;i++)if(nas_fake[i/8]&(1u<<(i%8))){
        if(track_used[i]!=1)bad=1;
        for(unsigned j=0;j<TRACK_BLOCK;j++)if((uint16_t)track_pcm[i][j]!=(0xa500u|(i&255u)))bad=1;
        track_used[i]=0;count++;
    }
    memset(nas_fake,0,sizeof nas_fake);return bad?0xffffffffu:count;
}
""")
    replace(folder, "app.c", 'else if(!strcmp(what,"rr_complete"))*got=rr.complete;',
            'else if(!strcmp(what,"rr_complete"))*got=rr.complete;\n'
            '    else if(!strcmp(what,"nas_pages"))*got=rh.spool.pages;\n'
            '    else if(!strcmp(what,"nas_size"))*got=rh.spool.encoded_count;\n'
            '    else if(!strcmp(what,"nas_fill"))*got=nas_fill();\n'
            '    else if(!strcmp(what,"nas_unfill"))*got=nas_unfill();')


class ManagedNativePoolSpool(restore.ManagedProtectedRestore):
    @classmethod
    def setUpClass(cls):
        instrument = restore.instrument_restore

        def reader(folder):
            instrument(folder)
            instrument_pool(folder)

        with patch.object(restore, "instrument_restore", side_effect=reader):
            super().setUpClass()

    def initiate_previous(self, c):
        start = super().initiate_previous(c)
        if c.fm1_value("rh_stage") == 9:
            pages, size = c.fm1_value("nas_pages"), c.fm1_value("nas_size")
            self.assertGreater(pages, 0)
            self.assertLessEqual(pages, 383)
            self.assertGreater(size, 0)
            self.assertLess(size, 98048)
            print("actual native archive compressed:", size, "bytes in", pages, "pages", flush=True)
        return start

    def test_restore_uses_bounded_spool_and_releases_on_apply(self):
        super().test_explicit_restore_then_select_fresh_native_pad()
        self.assertEqual(self.c.fm1_value("nas_pages"), 0)

    def test_restore_cancel_and_transport_release_pool(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        self.initiate_previous(c)
        self.assertGreater(c.fm1_value("nas_pages"), 0)
        c.fm1_tap("HOME")
        c.pump(1500)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertFalse(c.card.native_writes)
        c.close()
        super().test_transport_start_during_header_never_commits_native()
        self.assertEqual(self.c.fm1_value("nas_pages"), 0)

    def test_insufficient_free_pages_refuse_without_touching_existing_takes(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        before = dict(c.card.projects)
        answer, filled = c.card.answer, []
        def peer(msg):
            if c.fm1_value("rh_stage") == 7 and msg[16:20] == [5, 7, 5, 2] and not filled:
                filled.append(c.fm1_value("nas_fill"))
            return answer(msg)

        c.card.answer = peer
        self.initiate_previous(c)
        self.assertTrue(filled and filled[0] > 0)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertEqual(c.fm1_value("nas_unfill"), filled[0])
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.projects == before)
        self.assertTrue(c.card.samples == files)


for _name in dir(restore.ManagedProtectedRestore):
    if _name.startswith("test_") and _name not in ManagedNativePoolSpool.__dict__:
        setattr(ManagedNativePoolSpool, _name, None)


if __name__ == "__main__":
    unittest.main()
