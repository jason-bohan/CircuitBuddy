"""#1231: managed archives cannot bypass the explicit cold Open gate."""
import shutil
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_song_cold_open as cold
import test_song_native_save_handshake_hub as native_save
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project
from rhythm_standin import RhythmStandin
from test_hub_song_browser import title_hash
from test_hub_song_open import text_hash


def instrument_auto(folder):
    def replace(name, old, new):
        path = folder / name
        source = path.read_text()
        assert source.count(old) == 1, old
        path.write_text(source.replace(old, new))

    shutil.copy2(Path(__file__).with_name("managed_auto_recall.h"), folder)
    replace("app.c", '#include "direct-rhythm.h"', """
struct hpf_state;
static void ns_a_project(void),ns_a_reset(void),ns_a_cancel(void);
static void ns_a_list(struct hpf_state *f);
static void ns_a_name(struct hpf_state *f,unsigned id,const uint8_t *s,unsigned len);
static int ns_a_begin(struct hpf_state *f),ns_a_done(struct hpf_state *f),ns_a_failed(struct hpf_state *f);
static int ns_a_reading(void),ns_a_byte(unsigned pos,uint8_t b);
static unsigned ns_a_slot(void);
static int ns_a_block_buddy(void),ns_a_needs_probe(void),ns_a_parked(void);
#include "direct-rhythm.h" """)
    app_anchor = '#include "hub-song-browser.h"'
    replace("app.c", app_anchor, app_anchor + '\n#include "managed_auto_recall.h"')
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"ns_auto"))*got=ns_a.state;')
    f = "hub-parts-file.h"
    replace(f, "static void hpf_project(void){", "static void hpf_project(void){\n    ns_a_project();")
    replace(f, "static void hpf_reset(void){", "static void hpf_reset(void){ns_a_reset();")
    for name in ("hpf_job_cut", "hpf_cancel_deferred_recall"):
        replace(f, f"static void {name}(void){{", f"static void {name}(void){{\n    ns_a_cancel();")
    replace(f, "static void hpf_pause_recall(struct hpf_state *f){",
            "static void hpf_pause_recall(struct hpf_state *f){\n    ns_a_cancel();")
    replace(f, "if(!f || !direct.known_project || id>=128)return;",
            "if(!f || !direct.known_project || id>=128)return;\n    ns_a_name(f,id,s,len);")
    replace(f, "if(f->phase==HPF_ROTATE_LIST)return;   /* keep the verified slots */",
            "ns_a_list(f);\n        if(f->phase==HPF_ROTATE_LIST)return;   /* keep the verified slots */")
    replace(f, "static unsigned hpf_read_slot(void){",
            "static unsigned hpf_read_slot(void){\n    if(ns_a_reading())return ns_a_slot();")
    replace(f, "static void hpf_read_byte(unsigned pos,uint8_t b){",
            "static void hpf_read_byte(unsigned pos,uint8_t b){\n    if(ns_a_byte(pos,b))return;")
    replace(f, "static int hpf_read_done(void){",
            "static int hpf_read_done(void){\n    if(ns_a_done(hpf(0)))return 1;")
    replace(f, "static void hpf_failed(void){",
            "static void hpf_failed(void){\n    if(ns_a_failed(hpf(0)))return;")
    replace(f, "if(lib_playing()){hpf_pause_recall(f);return;}\n        direct.quiet=plat_ms()+250;",
            "if(lib_playing()){hpf_pause_recall(f);return;}\n"
            "        if(ns_a_begin(f))return;\n        direct.quiet=plat_ms()+250;")
    replace(f, "if(!f->load_pending || ns_o_block_auto() || sb_guide_active()",
            "if(!f->load_pending || ns_a_parked() || ns_o_block_auto() || sb_guide_active()")
    replace(f, "(!so_open_wants_recall() && (hub_focus<1",
            "(!so_open_wants_recall() && !ns_a_needs_probe() && (hub_focus<1")
    replace("buddy-play-direct.h", "if((preset || find) && !ns_o_block_auto() && live",
            "if((preset || find) && !ns_a_block_buddy() && !ns_o_block_auto() && live")


class ManagedAutoRecall(cold.ManagedColdOpen):
    @classmethod
    def setUpClass(cls):
        original = cold.instrument_reader

        def both(folder):
            original(folder)
            instrument_auto(folder)

        with patch.object(cold, "instrument_reader", side_effect=both):
            super().setUpClass()

    def direct_rig(self, files):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples = dict(files)
        c.card.projects = {**self.projects, 0: ("Control", project("Control", [0] * 8))}
        c.pump(1800)
        c._hub_in([0xFC])
        c.pump(100)
        c._hub_in([0xCF, 0])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.pump(2200)
        self.assertEqual(c.fm1_value("direct_project"), 1)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        return c

    def select_target(self, c):
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.pump(6000)
        self.assertEqual(c.fm1_value("direct_project"), 6)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertFalse(c.card.writes)

    def test_missing_title_normal_rhythm_selection_never_loads_parts(self):
        files = dict(self.saved)
        del files[4]
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_notes"), 0,
                         "normal native project selection applied unverified managed Parts")
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertIn((5, 7, 3), c.card.reads)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song - Open in Songs"))
        self.try_buddy(c)

    def try_buddy(self, c):
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        start = len(c.hub_log)
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3500)
        self.assertIsNone(self.last_cutoff(start))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.card.writes)

    def test_complete_managed_parks_then_verified_open_works(self):
        c = self.direct_rig(self.saved)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.try_buddy(c)
        self.open_songs()
        c.fm1_turn("K2", 1); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("AA"))
        self.assertEqual(c.fm1_value("songs_project"), 5)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(7)
        c._hub_in([0xCF, 5]); c.pump(1800)
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        start = len(c.hub_log)
        c.fm1_tap("SEL"); c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 7, c.hub_log_text(40))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertFalse(c.card.writes)

    def test_buddy_play_first_selection_cannot_bypass_probe(self):
        files = dict(self.saved)
        del files[4]
        c = self.direct_rig(files)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3500)
        start = len(c.hub_log)
        c._hub_in([0xCF, 5])
        c.pump(7000)
        self.assertEqual(c.fm1_value("direct_project"), 6)
        self.assertEqual(c.fm1_value("ns_auto"), 4, c.hub_log_text(35))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertFalse(c.card.writes)

    def test_open_anyway_on_changed_native_does_not_override_managed_gate(self):
        c = self.direct_rig(self.saved)
        self.select_target(c)
        self.try_buddy(c)
        self.open_songs()
        c.fm1_turn("K2", 1); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("AA"))
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(3000)
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(7)
        name, data = c.card.projects[5]
        changed = bytearray(data)
        changed[0x28D30] ^= 1
        c.card.projects[5] = name, bytes(changed)
        c._hub_in([0xCF, 5]); c.pump(1800)
        c.fm1_tap("SEL"); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 6)
        start = len(c.hub_log)
        for _ in range(2):
            c.fm1_tap("SEL"); c.pump(1000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)

    def test_same_checksum_different_title_parks(self):
        files = dict(self.saved)
        name, data = files[4]
        changed = bytearray(data)
        changed[56] = ord("B")
        changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(data), zlib.crc32(changed))
        files[4] = name, bytes(changed)
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertNotIn((5, 7, 2), c.card.reads)

    def test_unreadable_knob_archive_does_not_assume_legacy(self):
        c = self.direct_rig(self.saved)
        c.card.bad_crc.add((5, 7, 3))
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertNotIn((5, 7, 2), c.card.reads)

    def test_malformed_knob_locator_does_not_assume_legacy(self):
        files = dict(self.saved)
        files[3] = ("03_CB Knobs 06-BAD.wav", files[3][1])
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertNotIn((5, 7, 2), c.card.reads)

    def test_valid_legacy_writer_media_still_recalls(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        copytree = shutil.copytree

        def legacy_writer(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == native_save.FIRMWARE:
                native_save.instrument(Path(dst), preflight=True)
            return result

        with patch("shutil.copytree", side_effect=legacy_writer):
            host = build_serve_host(folder.name, hub=True)
        previous = self.host
        try:
            self.host = host
            self.managed = False
            writer, dispatch, _ = native_save.PreflightNativeSaveHub.attempt(self, {2, 3, 4})
            self.assertEqual(len(dispatch), 1)
            self.assertEqual(writer.card.samples[3][1][48], 3)
            files = dict(writer.card.samples)
            self.projects = dict(writer.card.projects)
            cutoff = writer.join_cutoff
            writer.close()
        finally:
            self.host = previous
            self.managed = True
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 3, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertTrue(c.fm1_value("ns_parts_applied"))
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        start = len(c.hub_log)
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3500)
        self.assertEqual(self.last_cutoff(start), cutoff)
        self.assertFalse(c.card.writes)

    def interrupt_probe(self, c, event):
        answer = c.card.answer
        interrupted = []

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:19] == [5, 7, 3] and not interrupted):
                interrupted.append(True)
                c._hub_in(event)
            return answer(msg)

        c.card.answer = peer
        c._hub_in([0xCF, 5]); c.pump(100)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(4000)
        self.assertTrue(interrupted)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertFalse(c.card.writes)

    def test_project_edge_during_probe_requires_fresh_classification(self):
        c = self.direct_rig(self.saved)
        self.interrupt_probe(c, [0xCF, 0])
        self.assertEqual(c.fm1_value("direct_project"), 1)
        self.select_target(c)
        self.assertGreaterEqual(c.card.reads.count((5, 7, 3)), 2)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)

    def test_start_during_probe_waits_for_stop_then_reclassifies(self):
        c = self.direct_rig(self.saved)
        self.interrupt_probe(c, [0xFA])
        self.assertEqual(c.fm1_value("direct_project"), 6)
        c._hub_in([0xFC])
        c.pump(6000)
        self.assertGreaterEqual(c.card.reads.count((5, 7, 3)), 2)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.card.writes)


for _name in dir(cold.ManagedColdOpen):
    if _name.startswith("test_") and _name not in ManagedAutoRecall.__dict__:
        setattr(ManagedAutoRecall, _name, None)


if __name__ == "__main__":
    unittest.main()
