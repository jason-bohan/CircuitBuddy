"""#1231: bounded protected source on SAVE, no premature native audition copy."""
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import test_managed_cold_protected_native as cold_src
import test_managed_protected_native_container as protected
from test_song_native_save_handshake_hub import PREFIX


def instrument_writer_pool(folder):
    replace = protected.locator.post.retention.intent.replace_file
    shutil.copy2(Path(__file__).with_name("native_archive_spool.h"), folder)
    f = "app.c"

    def edit(old, new):
        replace(folder, f, old, new)

    edit("enum { NSB_NONE, NSB_LIST,", '#include "native_archive_spool.h"\nenum { NSB_NONE, NSB_LIST,')
    edit("    uint8_t raw[CB_RUSE_PROJECT_SIZE];", "    struct nas_spool spool;")
    edit("static void ns_test_drop(void){",
         "static void nw_drop(void);\nstatic void ns_test_drop(void){\n    nw_drop();")
    edit("static int ns_b_active(void){return ns_b.active;}",
         "static void nw_drop(void){nas_release(&ns_b.spool);ns_b.active=0;}\n"
         "static int ns_b_active(void){return ns_b.active;}")
    edit("if(!pos)ns_b.n=ns_b.bad=0;\n        if(pos!=ns_b.n || pos>=sizeof ns_b.raw)ns_b.bad=1;\n"
         "        else{ns_b.raw[pos]=b;ns_b.n++;}",
         "if(!pos){ns_b.n=ns_b.bad=0;nas_release(&ns_b.spool);nas_init(&ns_b.spool);}\n"
         "        if(pos!=ns_b.n || pos>=CB_RUSE_PROJECT_SIZE)ns_b.bad=1;\n"
         "        else{if(!ns_b.bad && !nas_append(&ns_b.spool,b))ns_b.bad=1;ns_b.n++;}")
    edit("if(pos!=ns_b.n || pos>=sizeof ns_b.raw ||\n"
         "       (!(ns_b.post && ns_b.stage==NSB_SOURCE) && b!=ns_b.raw[pos]))ns_b.bad=1;",
         "if(pos!=ns_b.n || pos>=CB_RUSE_PROJECT_SIZE)ns_b.bad=1;\n"
         "    else if(!(ns_b.post && ns_b.stage==NSB_SOURCE)){\n"
         "        uint8_t v;if(!nas_read(&ns_b.spool,&v) || b!=v)ns_b.bad=1;\n    }")
    edit("ns_b.stage=stage;ns_b.queued=1;ns_b.expected=255;",
         "ns_b.stage=stage;ns_b.queued=1;ns_b.expected=255;\n"
         "    if(stage==NSB_SOURCE || stage==NSB_TARGET || stage==NSB_WRITE)nas_rewind(&ns_b.spool);")
    path = folder / f
    source = path.read_text()
    start = source.index("static int ns_b_start(void){")
    end = source.index("\n}", start) + 2
    edit(source[start:end], """
static int ns_b_start(void){
    struct pack_ref_guard *g=prg();
    if(!g || g->stage!=PRG_SEALED || g->owner!=PRG_PARTS ||
       ns_b.bad || ns_b.n!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=ns_r.native ||
       !prg_has(g->projects,ns_pf_target.slot) || !nas_seal(&ns_b.spool,ns_r.native)){
        ns_b_fail("Native source does not fit safe leased memory");return 1;
    }
    memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);
    ns_r.active=ns_r.native_read=0;direct_end();prg_release(PRG_PARTS);
    ns_b.active=ns_b.post=ns_b.post_verified=0;ns_b.verified=1;ns_r.pre_ok=1;
    return rnp_start();
}
""")
    edit("uint8_t b=ns_b.raw[ns_b.pos++];ns_b.grp[j]=b;",
         "uint8_t b=0;if(!nas_read(&ns_b.spool,&b))ns_b.bad=1;ns_b.pos++;ns_b.grp[j]=b;")
    source = path.read_text()
    start = source.index("static int ns_b_read_done(void){")
    end = source.index("\n}", start) + 2
    edit(source[start:end], """
static int ns_b_read_done(void){
    if(!ns_b.active || ns_b.stage!=NSB_SOURCE)return 0;
    uint32_t expected=ns_b.post?ns_b.result_crc:ns_r.native;
    if(!ns_pf_match() || ns_b.bad || ns_b.n!=CB_RUSE_PROJECT_SIZE ||
       direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=expected ||
       (!ns_b.post && !nas_end(&ns_b.spool))){
        ns_b_fail("Native source changed during protected SAVE");return 1;
    }
    if(ns_b.post){ns_b_queue(NSB_POST_DRAIN);return 1;}
    ns_b.active=0;ns_r_end_prior();return 1;
}
""")
    edit("    if(ns_r.pre_ok && crc==ns_r.native){rnp_post_start(crc);return 0;}\n", "")
    edit("ns_b_queue(NSB_AFTER);return 0;", "ns_b_queue(NSB_SOURCE);return 0;")
    f = "managed_protected_native_container.h"
    replace(folder, f, "if(pos<RNP_DATA)return ns_b.raw[pos-64];",
            "if(pos<RNP_DATA){uint8_t b=0;if(!nas_read(&ns_b.spool,&b))rnp.bad=1;return b;}")
    replace(folder, f, "rnp.rows=rnp.last=rnp.n=rnp.bad=0;memset(rnp.map,0,16);",
            "rnp.rows=rnp.last=rnp.n=rnp.bad=0;\n"
            "    if(stage==RNP_READ || stage==RNP_WRITE)nas_rewind(&ns_b.spool);\n"
            "    memset(rnp.map,0,16);")
    replace(folder, f, "rnp_named();uint32_t crc=~0u;",
            "rnp_named();nas_rewind(&ns_b.spool);uint32_t crc=~0u;")
    replace(folder, f, "rnp.expected_crc=~crc;rnp.active=1;",
            'if(rnp.bad || !nas_end(&ns_b.spool)){rnp_fail("Protected source decode failed");return 1;}\n'
            "    rnp.expected_crc=~crc;rnp.active=1;")
    replace(folder, f, "if(~rnp.crc!=rnp.expected_crc || !rnp_send_crc())",
            "if(rnp.bad || !nas_end(&ns_b.spool) || ~rnp.crc!=rnp.expected_crc || !rnp_send_crc())")
    replace(folder, f, "if(!ns_pf_match() || rnp.bad || rnp.n!=RNP_SIZE",
            "if(!ns_pf_match() || rnp.bad || !nas_end(&ns_b.spool) || rnp.n!=RNP_SIZE")
    replace(folder, f, "if(rnp.post){rnp.post_verified=1;",
            "if(rnp.post){nas_release(&ns_b.spool);rnp.post_verified=1;")
    replace(folder, f, "else{rnp.verified=1;ns_r_end_prior();}",
            "else{rnp.verified=1;ns_b.active=1;ns_b.post=0;ns_b_queue(NSB_SOURCE);}")
    replace(folder, f, "plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);",
            'if(rnp.bad){rnp_fail("Protected source decode failed");return 1;}\n'
            "            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);")
    replace(folder, "app.c", 'else if(!strcmp(what,"rnp_verified"))*got=rnp.verified;',
            'else if(!strcmp(what,"rnp_verified"))*got=rnp.verified;\n'
            '    else if(!strcmp(what,"nw_pages"))*got=ns_b.spool.pages;\n'
            '    else if(!strcmp(what,"nw_size"))*got=ns_b.spool.encoded_count;')


class ManagedProtectedSaveSpool(cold_src.ManagedColdProtectedNative):
    @classmethod
    def setUpClass(cls):
        instrument = protected.instrument_protected

        def writer(folder):
            instrument(folder)
            instrument_writer_pool(folder)

        with patch.object(protected, "instrument_protected", side_effect=writer):
            super().setUpClass()

    def change_native(self, c):
        self.assertFalse(c.card.native_writes)
        self.assertNotIn(1, c.card.projects)
        pages, size = c.fm1_value("nw_pages"), c.fm1_value("nw_size")
        self.assertGreater(pages, 0)
        self.assertLess(size, 98048)
        print("SAVE native spool:", pages, size, flush=True)
        return super().change_native(c)

    def test_save_retains_authoritative_source_without_consuming_native_pad(self):
        c = self.prepare_b(rename=False)
        _, dispatched = self.execute_protected(c)
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(c.fm1_value("rnp_post_verified"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertNotIn(1, c.card.projects)
        self.assertTrue(c.card.samples[5] == self.container)
        self.assertEqual(self.cold_container(c.card.samples), "VERIFIED 5")
        self.assertEqual([w[0] for w in c.card.written], [5, 6, 7, 8])
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))

    def test_post_result_corruption_releases_spool_and_refuses(self):
        c = self.prepare_b(rename=False)

        def mutate(guest):
            name, data = guest.card.samples[5]
            raw = bytearray(data)
            raw[164] ^= 1
            guest.card.samples[5] = name, bytes(raw)

        _, dispatched = self.execute_protected(c, mutate=mutate)
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertFalse(c.fm1_value("rnp_post_verified"))
        self.assertFalse(c.card.native_writes)
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))

    def test_source_changes_after_protected_copy_refuses_before_native(self):
        c = self.prepare_b(rename=False)
        answer, changed = c.card.answer, []
        files = protected.locator.post.retention.knobs.FILES

        def peer(msg):
            if (msg[:8] == files + [1] and msg[16:20] == [3, 7, 5, 2]
                    and c.fm1_value("ns_retention_stage") == 4 and not changed):
                name, raw = c.card.projects[5]
                data = bytearray(raw)
                data[0x28D30] ^= 1
                c.card.projects[5] = name, bytes(data)
                changed.append(True)
            return answer(msg)

        c.card.answer = peer
        _, dispatched = self.execute_protected(c)
        self.assertTrue(changed)
        self.assertFalse(dispatched)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertTrue(c.card.samples[5] == self.container)

    def test_missing_ready_releases_spool_and_retains_verified_A(self):
        c = self.prepare_b(rename=False)
        answer, requests = c.card.answer, []

        def peer(msg):
            if msg[:8] == PREFIX:
                requests.append(msg)
                return []
            return answer(msg)

        c.card.answer = peer
        c.fm1_tap("SAVE")
        for _ in range(1600):
            c.pump(100)
            if c.fm1_value("ns_refused"):
                break
        self.assertEqual([m[8] for m in requests], [0])
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.samples[5] == self.container)
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertTrue(c.card.projects == self.projects)


for _name in dir(cold_src.ManagedColdProtectedNative):
    if _name.startswith("test_") and _name not in ManagedProtectedSaveSpool.__dict__:
        setattr(ManagedProtectedSaveSpool, _name, None)

if __name__ == "__main__":
    unittest.main()
