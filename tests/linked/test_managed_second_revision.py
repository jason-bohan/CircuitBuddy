"""#1231: append a second managed revision without touching the first."""
import os
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_parts_intent as intent
import test_song_native_save_handshake_hub as native_save
import test_song_revision_recovery as recovery
from chain import Chain, build_serve_host


def instrument_second(folder):
    def replace(name, old, new):
        intent.replace_file(folder, name, old, new)

    shutil.copy2(Path(__file__).with_name("song_revision_binding.h"), folder)
    replace("app.c", '#include "direct-rhythm.h"', """
struct hpf_state;struct song_native_deps;struct song_name_editor;
static unsigned ns_r_gen(void),ns_r_slot(void);
static int ns_r_history(void),ns_r_capture(struct song_native_deps *,const struct song_name_editor *);
static void ns_r_reset_list(void),ns_r_row(unsigned,const uint8_t *,unsigned),ns_r_refuse(const char *);
static int ns_r_list_done(struct hpf_state *,unsigned,unsigned),ns_r_enabled(void),ns_r_poll(void);
static int ns_r_reading(void),ns_r_part_parser(struct hpf_state *);
static int ns_r_byte(unsigned,uint8_t),ns_r_done(void),ns_r_native_done(void),ns_r_after_native(uint32_t);
#include "direct-rhythm.h" """)
    original = Path(native_save.__file__).with_name("native_save_handshake_hub.h").read_text()
    header = original

    def edit(old, new, count=1):
        nonlocal header
        assert header.count(old) == count, old
        header = header.replace(old, new)

    edit("bp_ks.newgen!=1", "bp_ks.newgen!=ns_r_gen()")
    edit("ns_name.text,ns_name.length,1);", "ns_name.text,ns_name.length,ns_r_gen());")
    edit("sc.file[0].gen==1", "sc.file[0].gen==ns_r_gen()")
    # Replace first-only history guards in probe, frozen title capture and
    # publication. The prior structural proof is still mandatory.
    edit("sb_title_ctx.history.count || sb_title_ctx.history.bad", "!ns_r_history()")
    edit("sb_title_ctx.history.count ||\n       sb_title_ctx.history.bad", "!ns_r_history()", count=2)
    edit("e.intent!=SONG_NAME_SAVE || !song_name_valid(e.text,e.length,1)",
         "!song_name_valid(e.text,e.length,1) || !ns_r_capture(d,&e)")
    edit("static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len){",
         "static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len){\n    ns_r_row(id,name,len);")
    edit("    if(safe<3 || !f || f->listed || bs_knob_files || ns_pf_prior){",
         "    if(ns_r_enabled())return ns_r_list_done(f,safe,final);\n"
         "    if(safe<3 || !f || f->listed || bs_knob_files || ns_pf_prior){")
    edit("static int ns_pf_poll(void){", "static int ns_pf_poll(void){\n    if(ns_r_poll())return 1;")
    edit("    bs_native.crc=r.crc;", "    if(!ns_r_after_native(r.crc))return 1;\n    bs_native.crc=r.crc;")
    helper = Path(__file__).with_name("managed_second_revision.h").read_text()
    replace("app.c", original, header + "\n" + helper +
            "\nstatic int ns_r_enabled(void){return ns_r.enabled;}\n")
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"ns_prior_pre"))*got=ns_r.pre_ok;'
            '\n    else if(!strcmp(what,"ns_prior_post"))*got=ns_r.post_ok;')
    f = "hub-parts-file.h"
    replace(f, "static void hpf_list_reset(void){", "static void hpf_list_reset(void){\n    ns_r_reset_list();")
    replace(f, "static unsigned hpf_read_slot(void){",
            "static unsigned hpf_read_slot(void){\n    if(ns_r_reading())return ns_r_slot();")
    replace(f, "static void hpf_read_byte(unsigned pos,uint8_t b){",
            "static void hpf_read_byte(unsigned pos,uint8_t b){\n    if(ns_r_byte(pos,b))return;")
    replace(f, "static int hpf_read_done(void){",
            "static int hpf_read_done(void){\n    if(ns_r_done())return 1;")
    replace(f, "static void hpf_failed(void){",
            "static void hpf_failed(void){\n    if(ns_r_reading()){ns_r_refuse(\"Prior archive unreadable\");return;}")
    replace(f, "if(b!=1 && b!=2)f->rd_bad=1;",
            "if(b!=1 && b!=2 && (b!=3 || !ns_r_part_parser(f)))f->rd_bad=1;")
    replace("hub-song-browser.h", "static int sb_native_done(void){",
            "static int sb_native_done(void){\n    if(ns_r_native_done())return 1;")


class ManagedSecondRevision(intent.ManagedPartsIntent):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        copytree = shutil.copytree

        def second_writer(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == native_save.FIRMWARE:
                native_save.instrument(Path(dst), preflight=True, managed=True)
                intent.mark_writer(Path(dst))
                instrument_second(Path(dst))
            return result

        with patch("shutil.copytree", side_effect=second_writer):
            cls.second_host = build_serve_host(folder.name, hub=True)
        root = Path(__file__).resolve().parents[2]
        cls.peer = Path(folder.name) / "song-revision-binding"
        subprocess.run(
            [os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-function", "-I", str(root / "firmware"),
             "-I", str(root / "tests/linked"),
             str(root / "tests/linked/song_revision_binding_peer.c"), "-o", str(cls.peer)],
            check=True,
        )

    def setUp(self):
        host = self.host
        try:
            self.host = self.writer_host
            writer, dispatch, _ = native_save.ManagedTitleSaveHub.attempt(
                self, {2, 3, 4, 5, 6, 7}
            )
            self.assertEqual(len(dispatch), 1)
            self.assertEqual(writer.fm1_value("ns_managed"), 2)
            self.saved = dict(writer.card.samples)
            self.projects = dict(writer.card.projects)
            self.cutoff = writer.join_cutoff
            writer.close()
        finally:
            self.host = host

    def prepare_b(self, rename=True):
        host = self.host
        turn, pad = Chain.fm1_turn, Chain.rhythm_pad

        def changed_turn(c, key, n):
            return turn(c, key, -24 if key == "K1" and n == -12 else n)

        def changed_pad(c, idx, *args, **kwargs):
            return pad(c, 8 if idx == 4 else idx, *args, **kwargs)

        try:
            self.host = self.second_host
            with (patch.object(Chain, "fm1_turn", changed_turn),
                  patch.object(Chain, "rhythm_pad", changed_pad)):
                c = knobs.BuddyPlayKnobHub.joined_rig(self)
        finally:
            self.host = host
        self.assertNotEqual(c.join_cutoff, self.cutoff)
        # Preserve a real A archive and a distinct live B draft on the
        # same disposable target. Native bytes are unchanged for this proof.
        c.card.samples = dict(self.saved)
        c.card.projects = dict(self.projects)
        c.fm1_tap("EDIT")
        c.pump(4000)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        if rename:
            c.fm1_turn("K4", -1)
            c.pump(100)
            self.assertEqual(c.fm1_value("ns_editor"), 1)
            c.fm1_tap("SEL")  # append A to the existing AA title
        else:
            self.assertEqual(c.fm1_value("ns_editor"), 0)
        return c

    def execute_b(self, c, post_change=None, late_fill=False, probe=True, allow_retention=False):
        requests = self.b_requests = []
        answer = c.card.answer
        self.cut_b_parts = self.cut_b_knobs = None
        filled = []

        def peer(msg):
            if (late_fill and msg == knobs.FILES + [11, 5, 7, 2, 247]
                    and c.fm1_value("ns_prior_post") and not filled):
                c.card.samples[7] = ("07_NewlyOccupied.wav", b"retain")
                filled.append(True)
            if (msg[:8] == knobs.FILES + [1] and len(msg[8:-1]) >= 20
                    and msg[16:20] in ([5, 7, 6, 1], [5, 7, 7, 1])):
                if msg[18] == 6 and self.cut_b_parts is None:
                    self.cut_b_parts = dict(c.card.samples)
                    self.assertEqual([x[0] for x in c.card.written], [5])
                    self.assertIn((5, 7, 5), c.card.reads)
                elif msg[18] == 7 and self.cut_b_knobs is None:
                    self.cut_b_knobs = dict(c.card.samples)
                    self.assertEqual([x[0] for x in c.card.written], [5, 6])
                    self.assertIn((5, 7, 6), c.card.reads)
            if msg[:8] != native_save.PREFIX:
                return answer(msg)
            requests.append(msg)
            if msg[8] == 0:
                return [native_save.PREFIX + [1] + msg[9:]]
            return []

        c.card.answer = peer
        if probe:
            self.assertEqual(c.fm1_value("ns_probe"), 1, "existing revision must be eligible")
            c.pump(100)
        c.fm1_tap("SAVE")
        c.pump(100)
        for _ in range(1200 if allow_retention else 300):
            c.pump(100)
            if c.fm1_value("ns_refused") or any(m[8] == 2 for m in requests):
                break
        dispatch = [m for m in requests if m[8] == 2]
        if dispatch:
            self.assertEqual(c.fm1_value("ns_prior_pre"), 1)
            self.assertFalse(c.card.written if allow_retention else c.card.writes)
            for slot in (2, 3, 4):
                self.assertIn((5, 7, slot), c.card.reads)
            if post_change:
                post_change(c)
            crc = zlib.crc32(c.card.projects[5][1])
            result = native_save.PREFIX + [3] + dispatch[0][9:16] + [0] + [
                (crc >> i) & 127 for i in (28, 21, 14, 7, 0)
            ] + [247]
            c._hub_in(result)
            c.pump(35000)
        if late_fill:
            self.assertTrue(filled)
        return dispatch

    def test_second_save_preserves_actual_first_revision(self):
        c = self.prepare_b()
        dispatch = self.execute_b(c)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(len(c.card.written), 3)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(c.fm1_value("ns_prior_post"), 1)
        for slot in (2, 3, 4):
            self.assertGreaterEqual(c.card.reads.count((5, 7, slot)), 2)
        self.assertEqual(c.card.projects, self.projects)
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in self.saved.items()))
        self.assertEqual([x[0] for x in c.card.written], [5, 6, 7])
        parts, knob, title = [c.card.samples[i][1] for i in (5, 6, 7)]
        self.assertEqual(parts[48], 3)
        self.assertEqual(parts[50:52], b"\x02\x00")
        self.assertNotEqual(parts[52:], self.saved[2][1][52:],
                            "B must differ beyond its header/generation")
        self.assertEqual(knob[48], 4)
        self.assertEqual(knob[50:52], b"\x02\x00")
        self.assertEqual(knob[53], 5)
        self.assertEqual(int.from_bytes(knob[60:64], "little"), zlib.crc32(parts))
        self.assertEqual(knob[knobs.CUTOFF_AT + 8] & 127, c.join_cutoff)
        self.assertEqual(title[44:48], b"CBN2")
        self.assertEqual(title[56:59], b"AAA")
        self.assertEqual(int.from_bytes(knob[72:76], "little"), zlib.crc32(title[44:120]))
        for cut in (self.cut_b_parts, self.cut_b_knobs):
            self.assertTrue(all(cut.get(k) == v for k, v in self.saved.items()))
            self.assertNotIn(7, cut)
        self.assertNotIn(6, self.cut_b_parts)
        self.assertEqual(self.cut_b_parts[5][1], parts)
        self.assertEqual(self.cut_b_knobs[6][1], knob)
        # Run the existing independent compiled candidate verifier on the
        # real A/B files, not bytes fabricated to emulate a managed writer.
        # Actual Previous selection with two histories remains separate.
        native = self.projects[5][1]
        prior = tuple(self.saved[i][1] for i in (2, 3, 4))
        self.assertEqual(recovery.SongRevisionRecovery.verdict(
            self, native, (parts, prior[1], prior[2]), prior), (0, 2, 3))
        self.assertEqual(recovery.SongRevisionRecovery.verdict(
            self, native, (parts, knob, prior[2]), prior), (0, 2, 3))
        self.assertEqual(recovery.SongRevisionRecovery.verdict(
            self, native, (parts, knob, title), prior), (2, 2, 2))
        c.close()
        # A cold actual reader can reopen the original cohort isolated from
        # the new generation. This is not multi-revision Previous Open.
        old = self.cold(self.saved)
        start = len(old.hub_log)
        old.fm1_tap("SEL")
        old.pump(12000)
        self.assertEqual(old.fm1_value("ns_open"), 7)
        self.assertEqual(old.fm1_value("ns_notes"), 2)
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertFalse(old.card.writes)

    def refuse_b(self, c, post_change=None):
        before = dict(c.card.samples)
        dispatch = self.execute_b(c, post_change)
        self.assertEqual(len(dispatch), int(post_change is not None))
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.fm1_value("ns_held"))
        # Test-injected external changes are not attributed to the writer.
        if post_change is None:
            self.assertEqual(c.card.samples, before)

    def test_prior_knobs_corruption_refuses_before_native(self):
        c = self.prepare_b()
        name, data = c.card.samples[3]
        changed = bytearray(data)
        changed[60] ^= 1
        c.card.samples[3] = name, bytes(changed)
        self.refuse_b(c)

    def test_prior_equal_checksum_wrong_title_refuses_before_native(self):
        c = self.prepare_b()
        name, data = c.card.samples[4]
        changed = bytearray(data)
        changed[56] = ord("B")
        changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(data), zlib.crc32(changed))
        c.card.samples[4] = name, bytes(changed)
        self.refuse_b(c)

    def test_two_new_slots_refuse_before_native(self):
        c = self.prepare_b()
        c.card.samples[7] = ("07_Occupied.wav", b"retain")
        self.refuse_b(c)

    @staticmethod
    def change_native(c):
        name, data = c.card.projects[5]
        changed = bytearray(data)
        changed[0x28D30] ^= 1
        c.card.projects[5] = name, bytes(changed)

    def test_native_changed_before_dispatch_refuses(self):
        c = self.prepare_b()
        self.change_native(c)
        self.refuse_b(c)

    def test_native_changed_after_dispatch_refuses_buddy_writes(self):
        c = self.prepare_b()
        self.refuse_b(c, post_change=self.change_native)
        self.assertEqual(c.card.samples, self.saved)

    def test_late_space_loss_refuses_without_rotating_prior(self):
        c = self.prepare_b()
        dispatch = self.execute_b(c, late_fill=True)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_prior_post"), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.writes)
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in self.saved.items()))
        self.assertEqual(c.card.samples[7], ("07_NewlyOccupied.wav", b"retain"))
        self.assertFalse(c.fm1_value("ns_held"))

    def test_prior_file_changed_after_native_refuses_buddy_writes(self):
        c = self.prepare_b()

        def corrupt(c):
            name, data = c.card.samples[2]
            changed = bytearray(data)
            changed[-1] ^= 1
            c.card.samples[2] = name, bytes(changed)

        self.refuse_b(c, post_change=corrupt)
        self.assertEqual(c.card.samples[3], self.saved[3])
        self.assertEqual(c.card.samples[4], self.saved[4])


for _name in dir(intent.ManagedPartsIntent):
    if _name.startswith("test_") and _name not in ManagedSecondRevision.__dict__:
        setattr(ManagedSecondRevision, _name, None)


if __name__ == "__main__":
    unittest.main()
