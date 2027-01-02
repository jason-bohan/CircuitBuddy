"""Cold Previous consumes A's actual original PCM receipt before writes/apply."""
import shutil
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import chain
import test_buddy_play_knob_hub as knobs
import test_hub_song_open as song_open
import test_managed_auto_recall as auto
import test_managed_current_open as current
import test_managed_native_audition_reuse as audition
import test_managed_native_pool_spool as pool
import test_managed_original_pcm_identity as original
import test_managed_parts_intent as intent
import test_managed_previous_open as previous
import test_managed_protected_restore as restore
import test_managed_protected_restore_ownership as ownership
import test_managed_retained_previous_open as historical
import test_managed_song_cold_open as cold
import test_protected_prior_pcm_identity as prior
from test_managed_native_retention_gate import RetentionCard
from test_protected_native_playable_filter import instrument_candidate_filter
from test_song_native_save_handshake_hub import FIRMWARE


def instrument_previous_pcm(folder):
    replace = intent.replace_file
    instrument_candidate_filter(folder)
    original.instrument_candidate_pcm(folder)
    f = "managed_song_cold_open.h"
    # Power can fail after B overwrites the native slot but before B Parts.
    # Admit exactly the A-only directory for explicit Previous. A must lead
    # through the protected restore path, never the same-native shortcut.
    replace(folder, f, "ns_o.dir_bad || ns_o.mask[0]!=3 ||",
            "ns_o.dir_bad || (ns_o.mask[0]!=3 && !(ns_o.gen==1 && ns_o.mask[0]==1 && "
            "ns_o.mask[1]==1 && ns_o.mask[2]==1)) ||")
    replace(folder, f, "        if(rh_begin(s,d,g))return 1;",
            "        if(rh_begin(s,d,g))return 1;\n"
            "        if(ns_o.mask[0]==1){ns_o_refuse();return 1;}")
    # The usual older-of-two Parts lookup cannot select the sole A row.
    replace(folder, "app.c", '#include "direct-rhythm.h"',
            'struct hpf_state;static int rp_only_parts(struct hpf_state *);\n#include "direct-rhythm.h"')
    replace(folder, f, "static int ns_o_part_target(struct hpf_state *f){", """
static int rp_only_parts(struct hpf_state *f){
    return ns_o.state==NSO_APPLY && ns_o_open_active() && ns_o.gen==1 && ns_o.mask[0]==1 &&
           f->listed==1 && f->gen[0]==1 && f->slot[0]==ns_o.slot[0];
}
static int ns_o_part_target(struct hpf_state *f){""")
    replace(folder, "hub-parts-file.h", "        if(so_open_wants_previous()){   /* Songs Open previous: the older generation, never the newest */",
            "        if(so_open_wants_previous()){\n"
            "            if(rp_only_parts(f)){f->tried=0;f->load_pending=2;return;}")
    p = folder / f
    s = p.read_text()
    a = s.index("static int ns_o_knobs(void){")
    b = s.index("\n}", a) + 2
    replace(folder, f, s[a:b], """
static int ns_o_knobs(void){
    const uint8_t *b=ns_o.raw;
    if(ns_o.bytes<76 || memcmp(b+44,"CBK1",4) || b[49]>BP_NAMES ||
       b[50]!=ns_o.gen || b[51])return 0;
    unsigned extended=ns_o.gen==1,head=extended?1076u:32u;
    if(b[48]!=(extended?5:4) || !ns_o_wave("cbks",head+KS_ROW*b[49]))return 0;
    if(extended){
        uint32_t crc=~0u;for(unsigned i=52;i<1116;i++)crc=cb_crc32_byte(crc,b[i]);
        if(~crc!=ks_le32(b+1116))return 0;
    }
    for(unsigned i=0;i<b[49];i++)for(unsigned j=0;j<i;j++)
        if(!memcmp(b+44+head+KS_ROW*i,b+44+head+KS_ROW*j,2))return 0;
    memcpy(ns_o.pair,b+52,SRB_PAIR4);
    return ns_o.pair[1]==ns_o.slot[0] && ns_o.pair[2]==ns_o.gen && !ns_o.pair[3];
}""")
    replace(folder, f, "ks_pr.state==2 && ks_pr.version==4",
            "ks_pr.state==2 && ks_pr.version==ns_o.knob_bytes[48]")
    f = "buddy-play-knob-file.h"
    replace(folder, f, "return version==4?32u:", "return version==5?1076u:version==4?32u:")
    replace(folder, f, "b>4 || (b==4 && !ns_o_allow_knobs())",
            "b>5 || (b>=4 && !ns_o_allow_knobs())")
    replace(folder, f, "if(p<hd){ks_pr.prec[p-8]=b;return;}",
            "if(p<hd){if(p<32)ks_pr.prec[p-8]=b;return;}")
    replace(folder, "song-open.h", "ks_pr.pver==4 && !memcmp(ks_pr.prec,ns_o.pair,SRB_PAIR4)",
            "ks_pr.pver==ns_o.knob_bytes[48] && !memcmp(ks_pr.prec,ns_o.pair,SRB_PAIR4)")
    f = "managed_retained_previous_open.h"
    replace(folder, f, "static void rr_begin(void),rr_abort(void);",
            "static void rr_begin(void),rr_abort(void);\nstatic int rp_start(unsigned);"
            "\nstatic unsigned rp_passes;")
    replace(folder, f, "    nas_release(&rh.spool);sb_end_read();rh.stage=RH_APPLY;"
            "ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return 1;",
            "    return rp_start(255);")
    f = "managed_protected_restore.h"
    replace(folder, f, "RR_REFS,RR_CANDIDATE };", "RR_REFS,RR_CANDIDATE,RR_AUDIO };")
    replace(folder, f, "static unsigned rr_refs_next;",
            "static unsigned rr_refs_next,rp_slot;\nstatic uint8_t rp_rows[16];\n"
            "static struct song_pcm_check rp_check;\nstatic int rp_poll(void),rp_done(void);")
    replace(folder, f, "static void rr_begin(void){memset(&rr,0,sizeof rr);",
            "static void rr_begin(void){rp_passes=0;memset(&rr,0,sizeof rr);")
    replace(folder, f, "rh.matches=0;memset(rr.blocked,0,8);",
            "rh.matches=0;memset(rr.blocked,0,8);memset(rp_rows,0,16);")
    replace(folder, f, "return rh.stage==RR_READ || rh.stage==RR_RECHECK || rh.stage==RR_POST?rr.pcm:fallback;",
            "return rh.stage==RR_AUDIO?rp_slot:rh.stage==RR_READ || rh.stage==RR_RECHECK || rh.stage==RR_POST?rr.pcm:fallback;")
    replace(folder, f, "if(pcm){\n            unsigned orphan=", "if(pcm){\n"
            "            if(!lib_state_name(h+11,end-11))rp_rows[slot/8]|=(uint8_t)(1u<<(slot%8));\n"
            "            unsigned orphan=")
    replace(folder, f, "static int rr_pcm_byte(unsigned pos,uint8_t b){",
            "static int rr_pcm_byte(unsigned pos,uint8_t b){\n"
            "    if(rh.stage==RR_AUDIO){spc_byte(&rp_check,pos,direct.declared,b);return 1;}")
    replace(folder, f, "static int rr_pcm_done(void){",
            "static int rr_pcm_done(void){\n    if(rh.stage==RR_AUDIO)return rp_done();")
    # Previous has its own original exact PCM plan. It need not match B's
    # currently assigned native slots, which may legitimately be different.
    replace(folder, f, "memcmp(d->base,rh.deps.base,8) || memcmp(d->flips,rh.deps.flips,16) ||",
            "ns_o.knob_bytes[48]!=5 ||")
    replace(folder, f, "if(stage==RR_READ)return rr_ref_start(RR_PROJECTS);\n"
            "    if(stage==RR_RECHECK)return rr_ref_start(RR_FRESH);\n    return rr_ref_start(0);",
            "if(stage==RR_READ)return rp_start(RR_PROJECTS);\n"
            "    if(stage==RR_RECHECK)return rp_start(RR_FRESH);\n    return rp_start(0);")
    replace(folder, f, "static int rr_poll(void){\n    if(rh.stage==RR_REFS)",
            "static int rr_poll(void){\n    if(rh.stage==RR_AUDIO)return rp_poll();\n    if(rh.stage==RR_REFS)")
    path = folder / f
    path.write_text(path.read_text() + Path(__file__).with_name("protected_previous_pcm_hub.h").read_text())
    replace(folder, "hub-song-browser.h", "static void sb_direct_fail(void){",
            "static int rp_transport_failed(void);\nstatic void sb_direct_fail(void){\n"
            "    if(rp_transport_failed())return;")
    path.write_text(path.read_text() + "\nstatic int rp_transport_failed(void){"
                    "if(rh.stage!=RR_AUDIO)return 0;rr_fail();return 1;}\n")
    replace(folder, "app.c", 'else if(!strcmp(what,"rr_reused"))*got=rr.reused;',
            'else if(!strcmp(what,"rr_reused"))*got=rr.reused;\n'
            '    else if(!strcmp(what,"rp_passes"))*got=rp_passes;')


class ProtectedPreviousPCM(prior.ProtectedPriorPCM):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        copytree = shutil.copytree

        def reader(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == FIRMWARE:
                p = Path(dst)
                cold.instrument_reader(p)
                auto.instrument_auto(p)
                intent.mark_reader(p)
                current.instrument_current(p)
                previous.instrument_previous(p)
                historical.instrument_historical(p)
                restore.instrument_restore(p)
                pool.instrument_pool(p)
                ownership.instrument_restore_refs(p)
                audition.instrument_audition(p)
                instrument_previous_pcm(p)
            return result

        with patch("shutil.copytree", side_effect=reader):
            song_open.HubSongOpen.setUpClass.__func__(cls)

    open_current_guide = restore.ManagedProtectedRestore.open_current_guide
    initiate_previous = historical.ManagedRetainedPreviousOpen.initiate_previous

    def media(self, cuts=None):
        writer = self.prepare_b(rename=False)
        if cuts is not None:
            answer = writer.card.answer

            def snapshot(msg):
                # Freeze committed media before the next sidecar upload begins.
                if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                        and msg[16:18] == [5, 7] and msg[18] in (6, 7, 8) and msg[19] == 1):
                    cuts.setdefault(msg[18], (dict(writer.card.projects), dict(writer.card.samples)))
                return answer(msg)

            writer.card.answer = snapshot
        _, sent = self.execute_protected(writer)
        self.assertEqual(len(sent), 1)
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertEqual(writer.fm1_value("pp_post_ok"), 1)
        projects, files = dict(writer.card.projects), dict(writer.card.samples)
        writer.close()
        return projects, files

    def test_previous_recovers_original_with_current_sample_identity(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        self.assert_previous_a(c, files)

    def test_previous_recovers_protected_a_after_interrupted_b(self):
        cuts = {}
        projects, complete = self.media(cuts)
        self.assertEqual(set(cuts), {6, 7, 8})
        self.assertTrue(projects[5][1] != self.projects[5][1])
        for slot, after, missing in ((6, "native", False), (7, "Parts", False),
                                     (8, "Knobs", False), (6, "native", True)):
            with self.subTest(after=after, missing_container=missing):
                frozen, files = cuts[slot]
                self.assertTrue(frozen == projects)
                self.assertTrue(files == {k: v for k, v in complete.items() if not slot <= k <= 8})
                if missing:
                    files = dict(files)
                    del files[5]
                self.assert_incomplete_b(frozen, files, protected=not missing)

    def test_cold_recovery_with_torn_files(self):
        cuts = {}
        projects, complete = self.media(cuts)
        # All B directory entries survived. Give the peer the damaged bytes
        # so transport CRCs are correct and the content checks must catch it.
        for slot, kind in ((6, "Parts"), (7, "Knobs"), (8, "Title")):
            with self.subTest(torn=kind):
                name, raw = complete[slot]
                # Short final write, or B title header with A's stale native
                # CRC, text and checksum still in the first sector.
                torn = raw[:-1] if slot != 8 else raw[:52] + complete[4][1][52:]
                self.assertTrue(torn != raw)
                self.assert_incomplete_b(projects, {**complete, slot: (name, torn)}, damaged=slot)

        # No B sidecars yet. A's protected native source keeps its name and
        # declared size, but part of the first sector never reached storage.
        frozen, files = cuts[6]
        name, raw = files[5]
        torn = raw[:256] + b"\xff" * 256 + raw[512:]
        self.assertTrue(torn != raw)
        self.assert_incomplete_b(frozen, {**files, 5: (name, torn)}, protected=False)

    def assert_incomplete_b(self, frozen, files, *, protected=True, damaged=None):
        with patch.object(self, "projects", frozen), patch.object(chain, "SyntheticCard", RetentionCard):
            c = self.cold(files, named=False)
        c.card.accept_writes = True
        start = len(c.hub_log)
        before = len(c.card.reads)
        c.fm1_tap("SEL")
        c.pump(18000)
        if damaged is not None:
            self.assertIn((5, 7, damaged), c.card.reads[before:])
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.native_writes)
        self.assertFalse(c.card.writes)
        if not protected:
            self.initiate_previous(c)
            c.pump(80000)
            self.assertEqual(c.fm1_value("ns_open"), 6)
            self.assertEqual(c.fm1_value("ns_notes"), 0)
            self.assertIsNone(self.last_cutoff(start))
            self.assertFalse(c.card.native_writes)
            self.assertFalse(c.card.writes)
        else:
            self.assert_previous_a(c, files)
        self.assertTrue(c.card.projects[5] == frozen[5])
        self.assertFalse(any(way == "F->R" and msg and 0xc0 <= msg[0] <= 0xcf
                             for _, way, msg in c.hub_log[start:]))
        c.close()

    def assert_previous_a(self, c, files):
        start = self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        self.assertEqual(c.fm1_value("rh_target"), 1)
        self.assertFalse(c.card.native_writes)
        c.fm1_tap("SEL")
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        self.assertEqual(c.card.native_writes, [1])
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertTrue(c.card.projects[1][1] == self.projects[5][1])
        c.to_bridge("rhythm", [0xCF, 1])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 1)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xFFFFFFFF, zlib.crc32(files[2][1]))
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertEqual(c.fm1_value("rp_passes"), 4)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertTrue(c.card.samples == files)

    def test_replaced_pcm_before_restoration_refuses_without_write(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        self.change_original_pcm(c)
        start = self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertFalse(c.card.native_writes)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))

    def test_replaced_pcm_after_explicit_selection_refuses_before_apply(self):
        projects, files = self.media()
        c = self.open_current_guide(projects, files)
        start = self.initiate_previous(c)
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 9)
        c.fm1_tap("SEL")
        c.pump(80000)
        self.assertEqual(c.fm1_value("rh_stage"), 3)
        c.to_bridge("rhythm", [0xCF, 1])
        c.pump(1800)
        self.change_original_pcm(c)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("nas_pages"), 0)
        self.assertEqual(c.card.native_writes, [1])
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))


for _name in dir(prior.ProtectedPriorPCM):
    if _name.startswith("test_") and _name not in ProtectedPreviousPCM.__dict__:
        setattr(ProtectedPreviousPCM, _name, None)

if __name__ == "__main__":
    unittest.main()
