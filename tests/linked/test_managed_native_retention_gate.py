"""#1231: a verified native retention copy before dispatching managed SAVE."""
import unittest
from pathlib import Path
from unittest.mock import patch

import chain
import test_buddy_play_knob_hub as knobs
import test_managed_keep_name as keep
import test_managed_parts_intent as intent
from rhythm_card import SyntheticCard, reply


def instrument_retention(folder):
    def replace(name, old, new):
        intent.replace_file(folder, name, old, new)

    replace("app.c", '#include "direct-rhythm.h"', """
static int ns_b_active(void),ns_b_poll(void),ns_b_start(void);
static int ns_b_reply(const uint8_t *,unsigned),ns_b_directory(const uint8_t *,unsigned);
static int ns_b_byte(unsigned,uint8_t),ns_b_read_done(void);
static unsigned ns_b_read_slot(unsigned);
#include "direct-rhythm.h" """)
    replace("app.c", "static int ns_r_enabled(void){return ns_r.enabled;}",
            "static int ns_r_enabled(void){return ns_r.enabled;}\n" +
            Path(__file__).with_name("managed_native_retention_gate.h").read_text())
    replace("app.c", "if(ns_r_poll())return 1;", "if(ns_b_poll())return 1;\n    if(ns_r_poll())return 1;")
    replace("app.c", "memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);ns_r.pre_ok=1;ns_r_end_prior();return 1;",
            "return ns_b_start();")
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"ns_retained"))*got=ns_b.verified;'
            '\n    else if(!strcmp(what,"ns_retention_stage"))*got=ns_b.stage;')
    replace("direct-rhythm.h", "static unsigned direct_slot(void){return",
            "static unsigned direct_slot(void){if(ns_b_active() && direct.job==DR_SONG_PROJECT)"
            "return ns_b_read_slot(direct.project);return")
    replace("hub-song-browser.h", "static void sb_native_byte(unsigned pos,uint8_t b){",
            "static void sb_native_byte(unsigned pos,uint8_t b){\n    if(ns_b_byte(pos,b))return;")
    replace("hub-song-browser.h", "static void sb_directory(const uint8_t *h,unsigned n){",
            "static void sb_directory(const uint8_t *h,unsigned n){\n    if(ns_b_directory(h,n))return;")
    replace("hub-song-browser.h", "static int sb_native_done(void){",
            "static int sb_native_done(void){\n    if(ns_b_read_done())return 1;")
    replace("hub-parts-file.h", "static void hpf_reply(const uint8_t *h,unsigned n){",
            "static void hpf_reply(const uint8_t *h,unsigned n){\n    if(ns_b_reply(h,n))return;")


class RetentionCard(SyntheticCard):
    """Opt-in type-3 test peer; never present this as stock guest evidence."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.native_writes = []
        self.deny_native = False

    def _write(self, cmd, body):
        if cmd == 1 and body[8:9] == [3] and (self.deny_native or body[10] in self.projects):
            return [reply(5, [0] * 11 + [9])]
        up = self._upload
        if up and cmd == 7 and body[:3] == up["ident"] and up["ident"][0] == 3:
            kind, pack, slot = up["ident"]
            self._upload = None
            if kind != 3 or pack != self.pack or slot in self.projects or not self._valid_upload(up):
                return [reply(5, [0] * 11 + [9])]
            name = bytes(body[3:]).decode()
            self.projects[slot] = (name, bytes(up["data"]))
            self.native_writes.append(slot)
            return [reply(4, [])]
        return super()._write(cmd, body)


class ManagedNativeRetentionGate(keep.ManagedKeepName):
    @classmethod
    def setUpClass(cls):
        instrument = keep.instrument_keep_name

        def writer(folder):
            instrument(folder)
            instrument_retention(folder)

        with patch.object(keep, "instrument_keep_name", side_effect=writer):
            super().setUpClass()

    def prepare_b(self, rename=False):
        with patch.object(chain, "SyntheticCard", RetentionCard):
            return super().prepare_b(rename=rename)

    def test_copy_must_be_verified_before_native_request(self):
        writer = self.prepare_b(rename=False)
        prior = self.projects[5][1]

        start = len(writer.hub_log)

        def before_native_result(c):
            self.assertIn(1, list(c.card.projects), "native SAVE sent before retaining previous project")
            self.assertEqual(c.card.projects[1][0], "01_CB Retained 06-0001.ncs")
            self.assertTrue(c.card.projects[1][1] == prior)
            self.assertTrue(c.card.projects[5][1] == prior)
            self.assertIn((3, 7, 1), c.card.reads)
            self.assertFalse(c.card.written)

        dispatch = self.execute_b(writer, post_change=before_native_result, probe=False, allow_retention=True)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual([m[8] for m in self.b_requests], [0, 2])
        self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                             for _, way, m in writer.hub_log[start:]))
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertEqual(writer.fm1_value("ns_retained"), 1)
        self.assertEqual(writer.card.native_writes, [1])
        self.assertTrue(writer.card.projects[1][1] == prior)

    def refuse_without_dispatch(self, c, *, native_copy=False):
        dispatch = self.execute_b(c, probe=False, allow_retention=True)
        self.assertEqual(dispatch, [])
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.fm1_value("ns_retained"))
        self.assertFalse(c.fm1_value("ns_held"))
        self.assertFalse(c.card.written)
        self.assertEqual(c.card.native_writes, [1] if native_copy else [])
        self.assertTrue(c.card.samples == self.saved)

    def test_new_occupied_project_in_fresh_listing_is_preserved(self):
        c = self.prepare_b(rename=False)
        answer = c.card.answer
        occupied = []

        def peer(msg):
            if (msg == knobs.FILES + [11, 3, 7, 2, 247]
                    and c.fm1_value("ns_retention_stage") == 1 and not occupied):
                c.card.projects[1] = ("Occupied.ncs", self.projects[0][1])
                occupied.append(True)
            return answer(msg)

        c.card.answer = peer
        self.refuse_without_dispatch(c)
        self.assertTrue(occupied)
        self.assertEqual(c.card.projects[1][0], "Occupied.ncs")
        self.assertTrue(c.card.projects[5] == self.projects[5])
        self.assertFalse(c.card.writes)

    def test_no_vacant_project_slot_refuses_without_any_write(self):
        c = self.prepare_b(rename=False)
        for slot in range(64):
            c.card.projects.setdefault(slot, (f"{slot:02}_Filled.ncs", self.projects[5][1]))
        before = dict(c.card.projects)
        self.refuse_without_dispatch(c)
        self.assertFalse(c.card.writes)
        self.assertTrue(c.card.projects == before)

    def test_refused_copy_header_does_not_dispatch(self):
        c = self.prepare_b(rename=False)
        c.card.deny_native = True
        self.refuse_without_dispatch(c)
        self.assertTrue(c.card.projects == self.projects)

    def test_source_or_target_replacement_after_copy_refuses(self):
        for slot, stage in ((5, 4), (1, 5)):
            with self.subTest(slot=slot):
                c = self.prepare_b(rename=False)
                answer = c.card.answer
                changed = []

                def peer(msg, c=c, answer=answer, slot=slot, stage=stage, changed=changed):
                    if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                            and msg[16:20] == [3, 7, slot, 2]
                            and c.fm1_value("ns_retention_stage") == stage and not changed):
                        name, data = c.card.projects[slot]
                        raw = bytearray(data)
                        raw[0x28D30] ^= 1
                        c.card.projects[slot] = name, bytes(raw)
                        changed.append(True)
                    return answer(msg)

                c.card.answer = peer
                self.refuse_without_dispatch(c, native_copy=True)
                self.assertTrue(changed)
                self.assertTrue(c.card.projects[1 if slot == 5 else 5][1] == self.projects[5][1])
                c.close()

    def test_changed_native_result_still_refuses_new_buddy_commit(self):
        c = self.prepare_b(rename=False)
        self.assertEqual(len(self.execute_b(c, post_change=self.change_native, probe=False,
                                            allow_retention=True)), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("ns_retained"), 1)
        self.assertEqual(c.card.native_writes, [1])
        self.assertTrue(c.card.projects[1][1] == self.projects[5][1])
        self.assertNotEqual(c.card.projects[5][1][0x28D30], self.projects[5][1][0x28D30])
        self.assertFalse(c.card.written)
        self.assertTrue(c.card.samples == self.saved)


for _name in dir(keep.ManagedKeepName):
    if _name.startswith("test_") and _name not in ManagedNativeRetentionGate.__dict__:
        setattr(ManagedNativeRetentionGate, _name, None)


if __name__ == "__main__":
    unittest.main()
