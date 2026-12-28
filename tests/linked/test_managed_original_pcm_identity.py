"""#1231: bind original-publication native PCM identities to managed Knobs.

Candidate version 5 in a temporary compiled host only. Old v4 revisions do
not gain historical sample evidence retroactively at the following SAVE.
"""
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_song_native_save_handshake_hub as native
from test_managed_parts_intent import mark_writer
from test_protected_native_playable_filter import instrument_candidate_filter

RECEIPT_BYTES = 16 + 128 * 8
RECEIPT_TRAILER = 4


def instrument_candidate_pcm(folder):
    path = Path(folder) / "song-pcm-check.h"
    text = path.read_text()
    old = '!memcmp(w->header,"cbSQ",4)||!memcmp(w->header,"cbnm",4))'
    assert text.count(old) == 1
    path.write_text(text.replace(old, old[:-1] + '||!memcmp(w->header,"cbnt",4))'))


def instrument(folder, original):
    root = Path(folder)
    shutil.copy2(Path(__file__).with_name("native_pcm_receipt.h"), root)
    original(root, preflight=True, managed=True)
    mark_writer(root)
    instrument_candidate_filter(root)
    instrument_candidate_pcm(root)

    def replace(f, a, b):
        path = root / f
        src = path.read_text()
        assert src.count(a) == 1, (f, a)
        path.write_text(src.replace(a, b))

    # The callback implementation is inserted after the real Songs code,
    # which provides RUSE parsing, PCM observation and the page allocator.
    replace("app.c", '#include "hub-song-browser.h"',
            '#include "hub-song-browser.h"\n#include "native_pcm_receipt.h"\n'
            'static struct npr_receipt ns_pcm;\n'
            'static struct song_pcm_check ns_pcm_check;\n'
            'static unsigned ns_pcm_active,ns_pcm_slot,ns_pcm_verify,ns_pcm_verified;\n'
            'static uint8_t ns_pcm_listed[16];\n'
            'static uint32_t ns_pcm_binding;\n'
            'static int ns_pcm_poll(void),ns_pcm_done(void),ns_pcm_start(unsigned);\n'
            'static void ns_pcm_failure(void);')
    replace("app.c", "static struct sns_gate ns_test_gate;",
            "static struct sns_gate ns_test_gate;\n"
            "static unsigned ns_pcm_read_slot(unsigned);\n"
            "static int ns_pcm_byte(unsigned,uint8_t),ns_pcm_done(void),ns_pcm_bad(void);\n"
            "static uint8_t ns_pcm_wire(unsigned);")
    replace("hub-song-browser.h", "static unsigned sb_slot(void){",
            "static unsigned sb_slot(void){\n"
            "    if(direct.job==DR_SONG_PCM_READ && ns_pcm_read_slot(255)!=255)return ns_pcm_read_slot(255);")
    replace("hub-song-browser.h", "static void sb_pcm_read_byte(unsigned pos,uint8_t b){",
            "static void sb_pcm_read_byte(unsigned pos,uint8_t b){\n    if(ns_pcm_byte(pos,b))return;")
    replace("hub-song-browser.h", "static int sb_pcm_read_done(void){",
            "static int sb_pcm_read_done(void){\n    if(ns_pcm_done())return 1;")
    replace("hub-song-browser.h", "static void sb_direct_fail(void){",
            "static void sb_direct_fail(void){\n    if(ns_pcm_bad())return;")
    replace("app.c", "static void ns_test_drop(void){",
            "static void ns_test_drop(void){\n    ns_pcm_active=0;npr_release(&ns_pcm);")
    replace("app.c", "static void ns_m_fail(void){",
            "static void ns_m_fail(void){\n    ns_pcm_active=0;npr_release(&ns_pcm);")
    replace("app.c", "ns_m_version=4;ns_m_state=NSM_PENDING;return 1;",
            "if(!npr_complete(&ns_pcm)){ns_m_state=NSM_PARTIAL;return 0;}\n"
            "    uint32_t crc=~0u;for(unsigned i=0;i<24;i++)crc=cb_crc32_byte(crc,ks_pr.wpair[i]);\n"
            "    for(unsigned i=0;i<NPR_BYTES;i++)crc=cb_crc32_byte(crc,npr_byte(&ns_pcm,i));\n"
            "    ns_pcm_binding=~crc;ns_m_version=5;ns_m_state=NSM_PENDING;return 1;")
    replace("app.c", "ks_pr.pver==4 && !memcmp", "ks_pr.pver==5 && !memcmp")
    replace("app.c", "sc.dest==ns_test_gate.target.slot && ks_pr.version==4 &&",
            "sc.dest==ns_test_gate.target.slot && ks_pr.version==5 && ns_pcm_verified &&")
    replace("app.c", "ks_commit_from(ks_pr.rpair,4);",
            "ks_commit_from(ks_pr.rpair,5);npr_release(&ns_pcm);")
    replace("app.c", 'ns_m_state=NSM_PARTIAL;*stage=SC_PARTIAL;*msg="Managed SAVE incomplete";',
            'npr_release(&ns_pcm);ns_m_state=NSM_PARTIAL;*stage=SC_PARTIAL;*msg="Managed SAVE incomplete";')
    replace("app.c", "ns_pf_phase=post?NSP_POST_SCAN:NSP_PRE_SCAN;ns_pf_prior=0;",
            "ns_pf_phase=post?NSP_POST_SCAN:NSP_PRE_SCAN;ns_pf_prior=0;\n"
            "    if(post)memset(ns_pcm_listed,0,16);")
    replace("app.c", "static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len){",
            "static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len){\n"
            "    if(ns_pf_phase==NSP_POST_LIST && id<128 && !lib_state_name(name,len))\n"
            "        ns_pcm_listed[id/8]|=(uint8_t)(1u<<(id%8));")
    replace("app.c", "ns_pf_phase=NSP_IDLE;ns_pf_final=1;direct_begin(DR_PART_SETTINGS);",
            "ns_pf_phase=NSP_IDLE;ns_pcm_start(0);")
    replace("app.c", "ks_pr.version!=4", "ks_pr.version!=5")
    replace("app.c", "    s->joined=0;\n    for(unsigned i=0;i<4;i++)d->native_crc",
            "    if(!ns_pcm_verified){ns_pcm_start(1);return;}\n"
            "    s->joined=0;\n    for(unsigned i=0;i<4;i++)d->native_crc")
    replace("app.c", "    if(ns_pf_poll())return 1;",
            "    if(ns_pcm_poll())return 1;\n    if(ns_pf_poll())return 1;")
    # Candidate v5 inserts a fixed-width receipt into the same cbks chunk;
    # it is compared byte-for-byte by the existing Knobs verify reader.
    # Even the maximum 81 knob rows keep the candidate WAV within 8 KiB.
    f = "buddy-play-knob-file.h"
    replace(f, "return version==4?32u:", f"return version==5?{32+RECEIPT_BYTES+RECEIPT_TRAILER}u:version==4?32u:")
    replace(f, "b>4 || (b==4 && bp_ks.verify!=KS_CONFIRM)",
            "b>5 || (b>=4 && bp_ks.verify!=KS_CONFIRM)")
    replace(f, "if(p<hd){ks_pr.prec[p-8]=b;return;}",
            "if(p<hd){\n"
            "        if(ks_pr.pver==5 && p>=32){if(b!=ns_pcm_wire(p-32))bp_ks.bad=1;}\n"
            "        else ks_pr.prec[p-8]=b;return;}")
    replace(f, "if(q<hd)return ks_pr.wpair[q-8];",
            "if(q<hd)return ns_m_version==5 && q>=32?ns_pcm_wire(q-32):ks_pr.wpair[q-8];")
    replace(f, "ks_pr.state=ns_m_version==4?0:2;", "ks_pr.state=ns_m_version>=4?0:2;")
    replace("app.c", 'else if(!strcmp(what,"ns_committed"))*got=ks_commit.valid;',
            'else if(!strcmp(what,"ns_committed"))*got=ks_commit.valid;\n'
            '    else if(!strcmp(what,"ns_pcm_pages"))*got=ns_pcm.count;\n'
            '    else if(!strcmp(what,"ns_pcm_verified"))*got=ns_pcm_verified;')

    path = root / "app.c"
    src = path.read_text()
    end = src.index("\n}", src.index("static int ns_test_read_done(void){")) + 2
    path.write_text(src[:end] + Path(__file__).with_name("native_pcm_receipt_hub.h").read_text() + src[end:])


class ManagedOriginalPCM(native.ManagedTitleSaveHub):
    @classmethod
    def setUpClass(cls):
        original = native.instrument
        with patch.object(native, "instrument", side_effect=lambda folder, *_args: instrument(folder, original)):
            super().setUpClass()
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.cold = Path(directory.name) / "pcm-receipt-peer"
        root = Path(__file__).resolve().parents[2]
        subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-I", str(root / "firmware"),
                        str(root / "tests/linked/native_pcm_receipt_peer.c"), "-o", str(cls.cold)], check=True)

    def cold_read(self, project, samples, native_slots):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            args = [str(self.cold), "7", "5"]
            for i, raw in enumerate([project, *[samples[k][1] for k in (2, 3, 4)]]):
                path = folder / f"record{i}"
                path.write_bytes(raw)
                args.append(str(path))
            for slot in native_slots:
                if slot not in samples:
                    continue
                path = folder / f"sample{slot}"
                path.write_bytes(samples[slot][1])
                args.extend((str(slot), str(path)))
            return subprocess.check_output(args, text=True).strip()

    def joined_rig(self, *args, **kwargs):
        c = super().joined_rig(*args, **kwargs)
        if getattr(self, "add_flip", False):
            name, raw = c.card.projects[5]
            data = bytearray(raw)
            data[0x2e4+2] = 1
            data[0x2e4+5] = 9
            c.card.projects[5] = name, bytes(data)
            caption = "09_CB Native 06-0001.wav" if getattr(self, "reserved_flip", False) else "09_Flip.wav"
            c.card.samples[9] = caption, c.card.samples[1][1]
        if getattr(self, "change_second_read", False):
            original = c.card.answer

            def peer(msg):
                if (msg[:8] == native.knobs.FILES + [1] and len(msg) >= 20
                        and msg[16:20] == [5, 7, 0, 2]
                        and c.fm1_value("ns_managed") == 1 and len(c.card.written) == 2):
                    name, raw = c.card.samples[0]
                    c.card.samples[0] = name, raw[:-1] + bytes([raw[-1] ^ 1])
                    try:
                        return original(msg)
                    finally:
                        c.card.samples[0] = name, raw
                return original(msg)

            c.card.answer = peer
        return c

    def test_original_save_records_two_exact_native_wav_identities(self):
        c, dispatch, events = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2, c.hub_log_text(30))
        self.assertIn(("pending-title", 4), events)
        raw = c.card.samples[3][1]
        self.assertEqual(raw[48], 5)
        receipt = raw[76:76+RECEIPT_BYTES]
        self.assertEqual(receipt[:16], bytes([3]) + bytes(15))
        for slot in (0, 1):
            audio = c.card.samples[slot][1]
            offset = 16 + slot*8
            self.assertEqual(int.from_bytes(receipt[offset:offset+4], "little"), len(audio))
            self.assertEqual(int.from_bytes(receipt[offset+4:offset+8], "little"), zlib.crc32(audio))
        self.assertEqual(receipt[32:], bytes(RECEIPT_BYTES-32))
        self.assertEqual(c.fm1_value("ns_pcm_verified"), 1)
        self.assertEqual(c.fm1_value("ns_pcm_pages"), 0)
        self.assertEqual(c.fm1_value("ns_committed"), 1)
        self.assertEqual(int.from_bytes(raw[76+RECEIPT_BYTES:80+RECEIPT_BYTES], "little"),
                         zlib.crc32(raw[52:76] + receipt))
        frozen = dict(c.card.samples)
        project = c.card.projects[5][1]
        self.assertEqual(self.cold_read(project, frozen, (0, 1)), "VERIFIED")
        changed = dict(frozen)
        name, audio = changed[0]
        changed[0] = name, audio[:-1] + bytes([audio[-1] ^ 1])
        self.assertEqual(self.cold_read(project, changed, (0, 1)), "REFUSED")
        self.assertEqual(self.cold_read(project, frozen, (0,)), "REFUSED")
        changed = dict(frozen)
        name, data = changed[3]
        changed[3] = name, data[:96] + bytes([data[96] ^ 1]) + data[97:]
        self.assertEqual(self.cold_read(project, changed, (0, 1)), "REFUSED")

    def test_native_flip_is_bound_at_original_publication(self):
        self.add_flip = True
        c, dispatch, _ = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2, c.hub_log_text(30))
        frozen = dict(c.card.samples)
        project = c.card.projects[5][1]
        self.assertEqual(self.cold_read(project, frozen, (0, 1, 9)), "VERIFIED")
        name, audio = frozen[9]
        frozen[9] = name, audio[:-1] + bytes([audio[-1] ^ 1])
        self.assertEqual(self.cold_read(project, frozen, (0, 1, 9)), "REFUSED")

    def test_reserved_candidate_cannot_be_certified_as_flip_audio(self):
        self.add_flip = self.reserved_flip = True
        c, dispatch, _ = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.written)
        self.assertEqual(c.fm1_value("ns_pcm_pages"), 0)

    def test_rejected_knob_readback_releases_receipt(self):
        c, dispatch, events = self.attempt({2, 3, 4}, substitute="Knobs")
        self.assertEqual(len(dispatch), 1)
        self.assertIn(("substitute", 3), events)
        self.assertEqual([w[0] for w in c.card.written], [2, 3])
        self.assertEqual(c.fm1_value("ns_managed"), 3)
        self.assertEqual(c.fm1_value("ns_pcm_pages"), 0)
        self.assertEqual(c.fm1_value("ns_committed"), 0)

    def test_drift_before_title_publication_refuses_instead_of_committing(self):
        self.change_second_read = True
        c, dispatch, events = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertNotIn(("pending-title", 4), events)
        self.assertEqual([w[0] for w in c.card.written], [2, 3])
        self.assertEqual(c.fm1_value("ns_managed"), 3)
        self.assertEqual(c.fm1_value("ns_pcm_pages"), 0)
        self.assertEqual(c.fm1_value("ns_committed"), 0)


for _name in dir(native.ManagedTitleSaveHub):
    if _name.startswith("test_") and _name not in ManagedOriginalPCM.__dict__:
        setattr(ManagedOriginalPCM, _name, None)

if __name__ == "__main__":
    unittest.main()
