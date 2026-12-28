"""#1231: authoritative A must survive a writable native audition project."""
import shutil
import struct
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_managed_retained_locator as locator
import test_song_native_save_handshake_hub as native_save


def container_bytes(raw, title, pack=7, source=5, gen=1):
    record = (b"CBNR" + bytes([1, pack, source, gen])
              + struct.pack("<III", len(raw), zlib.crc32(raw), zlib.crc32(title[44:120])) + raw)
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
    body = (b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"cbnt" + struct.pack("<I", len(record))
            + record + (b"\0" if len(record) & 1 else b"") + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(body)) + body


def instrument_protected(folder):
    shutil.copy2(Path(__file__).with_name("managed_protected_native_container.h"), folder)
    replace = locator.post.retention.intent.replace_file

    def edit(old, new):
        replace(folder, "app.c", old, new)

    edit('#include "direct-rhythm.h"', """
static void rnp_reset(void),rnp_row(unsigned,const uint8_t *,unsigned);
static int rnp_reserve(unsigned),rnp_start(void),rnp_poll(void),rnp_post_start(uint32_t),rnp_post_ready(void);
static int rnp_directory(const uint8_t *,unsigned),rnp_reply(const uint8_t *,unsigned);
static int rnp_read_byte(unsigned,uint8_t),rnp_read_done(void);
static unsigned rnp_slot(unsigned);
#include "direct-rhythm.h" """)
    edit("static void ns_r_reset_list(void){", "static void ns_r_reset_list(void){\n"
         "    if(ns_r.enabled && ns_pf_phase==NSP_PRE_LIST)rnp_reset();")
    edit("static void ns_r_row(unsigned id,const uint8_t *name,unsigned len){",
         "static void ns_r_row(unsigned id,const uint8_t *name,unsigned len){\n"
         "    if(ns_r.enabled && ns_pf_phase==NSP_PRE_LIST)rnp_row(id,name,len);")
    edit("static int ns_r_list_done(struct hpf_state *f,unsigned safe,unsigned final){",
         "static int ns_r_list_done(struct hpf_state *f,unsigned safe,unsigned final){\n"
         '    if(!final && ns_pf_phase==NSP_PRE_LIST && !rnp_reserve(safe)){ns_r_refuse("Need 4 safe slots; native backup not saved");return 1;}')
    edit("ns_b.verified=1;ns_b.active=0;ns_r.pre_ok=1;ns_r_end_prior();\n    return 1;",
         "ns_b.verified=1;ns_b.active=0;ns_r.pre_ok=1;return rnp_start();")
    edit("if(ns_b_poll())return 1;", "if(rnp_poll())return 1;\n    if(ns_b_poll())return 1;")
    edit("bs_native.crc=ns_b.result_crc;bs_native.valid=1;ns_pf_start(1);return 1;",
         "rnp_post_start(ns_b.result_crc);return 1;")
    edit("if(!ns_r.enabled || (ns_r.pre_ok && crc==ns_r.native))return 1;",
         "if(!ns_r.enabled)return 1;\n    if(ns_r.pre_ok && crc==ns_r.native){rnp_post_start(crc);return 0;}")
    edit("(ns_test_gate.crc!=ns_r.native && !ns_b_post_ready()))",
         "(ns_test_gate.crc!=ns_r.native && !ns_b_post_ready()) || !rnp_post_ready())")
    path = folder / "app.c"
    source = path.read_text()
    start = source.index("static int ns_b_poll(void){")
    end = source.index("\n}", start) + 2
    edit(source[start:end], source[start:end] + '\n#include "managed_protected_native_container.h"\n')
    for old, new in (
        ("static void sb_directory(const uint8_t *h,unsigned n){",
         "static void sb_directory(const uint8_t *h,unsigned n){\n    if(rnp_directory(h,n))return;"),
        ("static void sb_pcm_read_byte(unsigned pos,uint8_t b){",
         "static void sb_pcm_read_byte(unsigned pos,uint8_t b){\n    if(rnp_read_byte(pos,b))return;"),
        ("static int sb_pcm_read_done(void){",
         "static int sb_pcm_read_done(void){\n    if(rnp_read_done())return 1;"),
        ("static unsigned sb_slot(void){",
         "static unsigned sb_slot(void){\n    if(direct.job==DR_SONG_PCM_READ && rnp_slot(255)!=255)return rnp_slot(255);"),
    ):
        replace(folder, "hub-song-browser.h", old, new)
    replace(folder, "hub-parts-file.h", "static void hpf_reply(const uint8_t *h,unsigned n){",
            "static void hpf_reply(const uint8_t *h,unsigned n){\n    if(rnp_reply(h,n))return;")
    edit('else if(!strcmp(what,"ns_retained"))*got=ns_b.verified;',
         'else if(!strcmp(what,"ns_retained"))*got=ns_b.verified;\n'
         '    else if(!strcmp(what,"rnp_verified"))*got=rnp.verified;\n'
         '    else if(!strcmp(what,"rnp_post_verified"))*got=rnp.post_verified;\n'
         '    else if(!strcmp(what,"rnp_stage"))*got=rnp.stage;')


class ManagedProtectedNativeContainer(locator.ManagedRetainedLocator):
    @classmethod
    def setUpClass(cls):
        instrument = locator.instrument_locator

        def writer(folder):
            instrument(folder)
            instrument_protected(folder)

        with patch.object(locator, "instrument_locator", side_effect=writer):
            super().setUpClass()

    def setUp(self):
        host = self.host
        try:
            self.host = self.writer_host
            a, requests, _ = native_save.ManagedTitleSaveHub.attempt(self, set(range(2, 9)))
            self.assertEqual(len(requests), 1)
            self.assertEqual(a.fm1_value("ns_managed"), 2)
            self.saved, self.projects = dict(a.card.samples), dict(a.card.projects)
            self.cutoff = a.join_cutoff
            a.close()
        finally:
            self.host = host
        self.container = ("05_CB Native 06-0001.wav", container_bytes(self.projects[5][1], self.saved[4][1]))

    def execute_protected(self, c, mutate=None):
        answer, requests = c.card.answer, []

        def peer(msg):
            if msg[:8] != native_save.PREFIX:
                return answer(msg)
            requests.append(msg)
            if msg[8] == 0:
                return [native_save.PREFIX + [1] + msg[9:]]
            return []

        c.card.answer = peer
        c.fm1_tap("SAVE")
        c.pump(100)
        for _ in range(1600):
            c.pump(100)
            if c.fm1_value("ns_refused") or any(m[8] == 2 for m in requests):
                break
        dispatched = [m for m in requests if m[8] == 2]
        if dispatched:
            self.assertTrue(c.card.samples.get(5) == self.container,
                             "native request sent before authoritative retained PCM container")
            self.assertEqual([w[0] for w in c.card.written], [5])
            self.change_native(c)
            if mutate:
                mutate(c)
            crc = zlib.crc32(c.card.projects[5][1])
            result = native_save.PREFIX + [3] + dispatched[0][9:16] + [0] + [
                (crc >> i) & 127 for i in (28, 21, 14, 7, 0)
            ] + [247]
            c._hub_in(result)
            c.pump(50000)
        return requests, dispatched

    def test_native_request_waits_for_protected_container(self):
        c = self.prepare_b(rename=False)
        requests, dispatched = self.execute_protected(c)
        self.assertEqual([m[8] for m in requests], [0, 2])
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual([w[0] for w in c.card.written], [5, 6, 7, 8])
        self.assertTrue(c.card.samples[5] == self.container)
        self.assertEqual(c.fm1_value("rnp_post_verified"), 1)
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))
        self.assertTrue(c.card.projects[1][1] == self.projects[5][1])

    def test_only_three_free_slots_refuses_before_any_write(self):
        c = self.prepare_b(rename=False)
        c.card.samples[8] = ("08_Occupied.wav", b"preserve")
        before = dict(c.card.samples)
        _, dispatched = self.execute_protected(c)
        self.assertFalse(dispatched)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.native_writes)
        self.assertTrue(c.card.samples == before)

    def test_late_occupied_container_slot_refuses(self):
        c = self.prepare_b(rename=False)
        answer = c.card.answer
        occupied = []

        def peer(msg):
            if (msg == locator.post.retention.knobs.FILES + [11, 5, 7, 2, 247]
                    and c.fm1_value("rnp_stage") == 1 and not occupied):
                c.card.samples[5] = ("05_New.wav", b"preserve")
                occupied.append(True)
            return answer(msg)

        c.card.answer = peer
        _, dispatched = self.execute_protected(c)
        self.assertTrue(occupied)
        self.assertFalse(dispatched)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.written)
        self.assertEqual(c.card.samples[5], ("05_New.wav", b"preserve"))
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))

    def test_modified_container_after_native_refuses_buddy_commit(self):
        c = self.prepare_b(rename=False)

        def mutate(guest):
            name, data = guest.card.samples[5]
            raw = bytearray(data)
            raw[164] ^= 1
            guest.card.samples[5] = name, bytes(raw)

        _, dispatched = self.execute_protected(c, mutate=mutate)
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.fm1_value("rnp_post_verified"))
        self.assertEqual([w[0] for w in c.card.written], [5])
        self.assertTrue(all(c.card.samples[k] == v for k, v in self.saved.items()))


for _name in dir(locator.ManagedRetainedLocator):
    if _name.startswith("test_") and _name not in ManagedProtectedNativeContainer.__dict__:
        setattr(ManagedProtectedNativeContainer, _name, None)


if __name__ == "__main__":
    unittest.main()
