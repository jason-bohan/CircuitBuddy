"""#1231: the successor checks actual A's original v5 native PCM receipt."""
import unittest
from pathlib import Path
from unittest.mock import patch

import test_managed_original_pcm_identity as original
import test_managed_protected_native_container as protection
import test_managed_protected_native_ownership as ownership
import test_managed_protected_save_spool as spool
import test_song_native_save_handshake_hub as native
from test_protected_native_playable_filter import instrument_candidate_filter


def instrument_prior(folder):
    replace = protection.locator.post.retention.intent.replace_file
    instrument_candidate_filter(folder)
    original.instrument_candidate_pcm(folder)
    f = "app.c"
    replace(folder, f, '#include "direct-rhythm.h"',
            'static unsigned pp_read_slot(unsigned);\n'
            'static int pp_byte(unsigned,uint8_t),pp_done(void),pp_bad(void);\n'
            '#include "direct-rhythm.h"')
    replace(folder, f, "static void nw_drop(void);",
            "static void nw_drop(void);\n"
            "static int pp_poll(void),pp_start(unsigned),pp_byte(unsigned,uint8_t),pp_done(void),pp_bad(void);\n"
            "static unsigned pp_read_slot(unsigned),pp_active,pp_pre_ok,pp_post_ok;\n"
            "static uint8_t pp_rows[16];")
    # Definitions share the existing prior archive and native spool; no new
    # large buffer. Same receipt bytes are verified in the prior archive read.
    path = folder / f
    anchor = "static int ns_r_knobs(void){"
    replace(folder, f, "ns_r.n<76 || ns_r.n>8192 || memcmp(b+44,\"CBK1\",4) || b[48]!=4",
            'ns_r.n<1120 || ns_r.n>8192 || memcmp(b+44,"CBK1",4) || b[48]!=5')
    replace(folder, f, 'ns_r_wave("cbks",32u+KS_ROW*b[49])',
            'ns_r_wave("cbks",1076u+KS_ROW*b[49])')
    replace(folder, f, "b+76u+KS_ROW*i,b+76u+KS_ROW*j", "b+1120u+KS_ROW*i,b+1120u+KS_ROW*j")
    replace(folder, f, "    memcpy(ns_r.pair,b+52,SRB_PAIR4);",
            "    uint32_t crc=~0u;for(unsigned i=52;i<1116;i++)crc=cb_crc32_byte(crc,b[i]);\n"
            "    if(~crc!=ks_le32(b+1116))return 0;\n"
            "    memcpy(ns_r.pair,b+52,SRB_PAIR4);")
    assert anchor in path.read_text()
    replace(folder, f, "static void ns_r_reset_list(void){",
            "static void ns_r_reset_list(void){\n"
            "    if(ns_pf_phase==NSP_PRE_LIST || ns_pf_phase==NSP_POST_LIST)memset(pp_rows,0,16);")
    replace(folder, f, "static void ns_r_row(unsigned id,const uint8_t *name,unsigned len){",
            "static void ns_r_row(unsigned id,const uint8_t *name,unsigned len){\n"
            "    if(id<128 && !lib_state_name(name,len))pp_rows[id/8]|=(uint8_t)(1u<<(id%8));")
    replace(folder, f, "    return rnp_start();\n}", "    return pp_start(0);\n}")
    replace(folder, f, "ns_r.post_ok=1;ns_r_end_prior();return 1;", "return pp_start(1);")
    replace(folder, f, "static int ns_pf_poll(void){", "static int ns_pf_poll(void){\n    if(pp_poll())return 1;")
    replace(folder, f, "ns_b.active=0;nw_reference_active=0;", "ns_b.active=0;nw_reference_active=0;pp_active=0;")
    replace(folder, f, '#include "managed_protected_native_container.h"',
            '#include "managed_protected_native_container.h"\n'
            + Path(__file__).with_name("protected_prior_pcm_hub.h").read_text())
    f = "hub-song-browser.h"
    replace(folder, f, "static unsigned sb_slot(void){",
            "static unsigned sb_slot(void){\n"
            "    if(direct.job==DR_SONG_PCM_READ && pp_read_slot(255)!=255)return pp_read_slot(255);")
    replace(folder, f, "static void sb_pcm_read_byte(unsigned pos,uint8_t b){",
            "static void sb_pcm_read_byte(unsigned pos,uint8_t b){\n    if(pp_byte(pos,b))return;")
    replace(folder, f, "static int sb_pcm_read_done(void){",
            "static int sb_pcm_read_done(void){\n    if(pp_done())return 1;")
    replace(folder, f, "static void sb_direct_fail(void){",
            "static void sb_direct_fail(void){\n    if(pp_bad())return;")
    replace(folder, "app.c", 'else if(!strcmp(what,"nw_reference_active"))*got=nw_reference_active;',
            'else if(!strcmp(what,"nw_reference_active"))*got=nw_reference_active;\n'
            '    else if(!strcmp(what,"pp_pre_ok"))*got=pp_pre_ok;\n'
            '    else if(!strcmp(what,"pp_post_ok"))*got=pp_post_ok;')


class ProtectedPriorPCM(ownership.ManagedProtectedNativeOwnership):
    @classmethod
    def setUpClass(cls):
        instrument = spool.instrument_writer_pool

        def writer(folder):
            instrument(folder)
            ownership.instrument_ownership(folder)
            instrument_prior(folder)

        # Avoid adding the ownership layer twice; compile the same base
        # writer used by the prior protected source suite with our guard.
        with patch.object(spool, "instrument_writer_pool", side_effect=writer):
            super(ownership.ManagedProtectedNativeOwnership, cls).setUpClass()
        original.ManagedOriginalPCM.setUpClass()
        cls.addClassCleanup(original.ManagedOriginalPCM.doClassCleanups)

    def setUp(self):
        case = original.ManagedOriginalPCM("test_original_save_records_two_exact_native_wav_identities")
        try:
            a, requests, _ = native.ManagedTitleSaveHub.attempt(case, set(range(2, 9)))
            self.assertEqual(len(requests), 1)
            self.assertEqual(a.fm1_value("ns_managed"), 2)
            self.saved, self.projects = dict(a.card.samples), dict(a.card.projects)
            self.cutoff = a.join_cutoff
            a.close()
        finally:
            case.doCleanups()
        self.container = ("05_CB Native 06-0001.wav",
                          protection.container_bytes(self.projects[5][1], self.saved[4][1]))

    @staticmethod
    def change_original_pcm(c):
        name, raw = c.card.samples[0]
        c.card.samples[0] = name, raw[:-1] + bytes([raw[-1] ^ 1])

    def test_successor_protects_actual_original_pcm_before_and_after(self):
        c = self.prepare_b(rename=False)
        _, sent = self.execute_protected(c)
        self.assertEqual(len(sent), 1)
        self.assertEqual(c.fm1_value("pp_pre_ok"), 1)
        self.assertEqual(c.fm1_value("pp_post_ok"), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual([w[0] for w in c.card.written], [5, 6, 7, 8])
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))

    def test_same_slot_replacement_before_native_save_refuses_without_writes(self):
        c = self.prepare_b(rename=False)
        self.change_original_pcm(c)
        before = dict(c.card.samples)
        _, sent = self.execute_protected(c)
        self.assertFalse(sent)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertFalse(c.card.written)
        self.assertTrue(c.card.samples == before)

    def test_same_slot_replacement_after_native_save_refuses_new_commit(self):
        c = self.prepare_b(rename=False)
        _, sent = self.execute_protected(c, mutate=self.change_original_pcm)
        self.assertEqual(len(sent), 1)
        self.assertEqual(c.fm1_value("pp_pre_ok"), 1)
        self.assertEqual(c.fm1_value("pp_post_ok"), 0)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("nw_pages"), 0)
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertTrue(all(c.card.samples[k] == self.saved[k] for k in (2, 3, 4)))


for _name in dir(ownership.ManagedProtectedNativeOwnership):
    if _name.startswith("test_") and _name not in ProtectedPriorPCM.__dict__:
        setattr(ProtectedPriorPCM, _name, None)

if __name__ == "__main__":
    unittest.main()
