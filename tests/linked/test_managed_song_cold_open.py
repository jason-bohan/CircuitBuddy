"""Cold Open of actual first-revision managed writer bytes (#1231).

The opt-in temporary host is not a production v4 decoder or a native guest.
"""
import shutil
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_buddy_play_song_open as bp_open
import test_song_native_save_handshake_hub as native_save
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project
from rhythm_standin import RhythmStandin
from test_hub_song_browser import title_hash
from test_hub_song_open import text_hash


def instrument_reader(folder):
    def replace(name, old, new):
        path = folder / name
        source = path.read_text()
        assert source.count(old) == 1, old
        path.write_text(source.replace(old, new))

    # Temporary host only. Keep the staged guide alive until all three actual
    # archive reads return. Allow candidate Knobs only for the approved Open.
    for header in ("managed_song_cold_open.h", "song_revision_binding.h"):
        shutil.copy2(Path(__file__).with_name(header), folder / header)
    replace("app.c", '#include "direct-rhythm.h"',
            'static int ns_o_allow_knobs(void);\n'
            'static int ns_o_block_auto(void);\n'
            'static int ns_o_knob_byte(unsigned pos,uint8_t b);\n'
            'static int ns_o_knob_replay(void);\n'
            'struct hpf_state;\nstatic int ns_o_part_byte(struct hpf_state *,unsigned,uint8_t);\n'
            'static int ns_o_part_replay(struct hpf_state *);\n#include "direct-rhythm.h"')
    f = "buddy-play-knob-file.h"
    replace(f, "rpair[KS_PAIR3],prec[KS_PAIR3],wpair[KS_PAIR3]",
            "rpair[24],prec[24],wpair[24]")
    replace(f, "return version==3?8u+KS_PAIR3:", "return version==4?32u:version==3?8u+KS_PAIR3:")
    replace(f, "if(b<1 || b>3)bp_ks.bad=1;ks_pr.pver=b;memset(ks_pr.prec,0,KS_PAIR3);",
            "if(b<1 || b>4 || (b==4 && !ns_o_allow_knobs()))bp_ks.bad=1;"
            "ks_pr.pver=b;memset(ks_pr.prec,0,sizeof ks_pr.prec);")
    replace(f, "memcpy(ks_pr.rpair,ks_pr.prec,KS_PAIR3);ks_pr.state=2;",
            "memcpy(ks_pr.rpair,ks_pr.prec,sizeof ks_pr.rpair);ks_pr.state=2;")
    replace(f, "static void bp_store_read_byte(unsigned pos,uint8_t b){",
            "static void bp_store_read_byte(unsigned pos,uint8_t b){\n    if(ns_o_knob_byte(pos,b))return;")
    replace(f, "static int bp_store_read_done(void){",
            "static int bp_store_read_done(void){\n    if(!ns_o_knob_replay())return 0;")
    f = "hub-parts-file.h"
    replace(f, "else hpf_parse_byte(f,pos,b);", "else if(!ns_o_part_byte(f,pos,b))hpf_parse_byte(f,pos,b);")
    replace(f, "    struct hp_dir *d=hp_table(0);\n    if(!f || !hpf_same_project(f) || direct.parts_parked || !hpf_archive_valid",
            "    if(!ns_o_part_replay(f))return 0;\n    struct hp_dir *d=hp_table(0);\n"
            "    if(!f || !hpf_same_project(f) || direct.parts_parked || !hpf_archive_valid")
    replace(f, "if(!f->load_pending || sb_guide_active() || direct.job!=DR_IDLE",
            "if(!f->load_pending || ns_o_block_auto() || sb_guide_active() || direct.job!=DR_IDLE")
    replace("buddy-play-direct.h", "if((preset || find) && live && visible && direct.job==DR_IDLE",
            "if((preset || find) && !ns_o_block_auto() && live && visible && direct.job==DR_IDLE")
    f = "hub-song-browser.h"
    replace(f, '#include "song-open.h"   /* SEL Open on a clean guide result (#1016) */',
            '#include "managed_song_cold_open.h"\n#include "song-open.h"\n'
            'static int ns_o_open_active(void){return so_open.pending && so_open.pack==ns_o.pack && '
            'so_open.project==ns_o.project;}')
    # The early poll function precedes the injected gate's definitions.
    replace(f, "static void sb_poll(void){",
            "static int ns_o_poll(void);\nstatic int ns_o_native_done(void);\n"
            "static void ns_o_directory(struct song_native_deps *d);\n"
            "static void sb_poll(void){\n    if(ns_o_poll())return;")
    replace(f, "static int sb_native_done(void){",
            "static int sb_native_done(void){\n    if(ns_o_native_done())return 1;")
    replace(f, "static void sb_pcm_read_byte(unsigned pos,uint8_t b){",
            "static void sb_pcm_read_byte(unsigned pos,uint8_t b){\n    if(ns_o_read_byte(pos,b))return;")
    replace(f, "static int sb_pcm_read_done(void){",
            "static int sb_pcm_read_done(void){\n    if(ns_o_read_done())return 1;")
    replace(f, "d->pcm_count=(uint8_t)count;",
            "d->pcm_count=(uint8_t)count;if(g)ns_o_directory(d);")
    replace(f, "static void sb_guide_begin(struct song_native_deps *d){",
            "static void sb_guide_begin(struct song_native_deps *d){\n    ns_o_directory(d);")
    replace(f, "unsigned ref=sb_native_ref(d,slot),archive=sb_project_archive(d,h+11,end-11);",
            "unsigned ref=sb_native_ref(d,slot),archive=sb_project_archive(d,h+11,end-11);"
            "\n        if(g)ns_o_row(d,slot,h+11,end-11);")
    replace("song-open.h",
            "    so_open.differs=0;so_open.knobs=0;\n}",
            "    ns_o_finish(so_open.parts,missing);\n    so_open.differs=0;so_open.knobs=0;\n}")
    replace("song-open.h",
            "static int so_open_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){",
            "static int so_open_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){"
            "\n    if(ns_o_gate(s,d,g))return 1;")
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"ns_open"))*got=ns_o.state;'
            '\n    else if(!strcmp(what,"ns_parts_applied"))*got=ks_parts_id.valid && ks_parts_id.project==5;'
            '\n    else if(!strcmp(what,"ns_notes")){struct hp_dir *d=hp_table(0);*got=0;'
            'if(d)for(unsigned i=0;i<HP_PARTS;i++)*got+=d->parts[i].count;}')


class ManagedColdOpen(bp_open.BuddyPlaySongOpen):
    managed = True
    joined_rig = knobs.BuddyPlayKnobHub.joined_rig

    @classmethod
    def setUpClass(cls):
        copytree = shutil.copytree

        def with_reader(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == native_save.FIRMWARE:
                instrument_reader(Path(dst))
            return result

        with patch("shutil.copytree", side_effect=with_reader):
            super().setUpClass()
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        copytree = shutil.copytree

        def with_writer(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == native_save.FIRMWARE:
                native_save.instrument(Path(dst), preflight=True, managed=True)
            return result

        with patch("shutil.copytree", side_effect=with_writer):
            cls.writer_host = build_serve_host(folder.name, hub=True)

    def setUp(self):
        host = self.host
        try:
            self.host = self.writer_host
            writer, dispatch, _ = native_save.ManagedTitleSaveHub.attempt(self, {2, 3, 4})
            self.assertEqual(len(dispatch), 1)
            self.assertEqual(writer.fm1_value("ns_managed"), 2)
            self.saved = dict(writer.card.samples)
            self.projects = dict(writer.card.projects)
            self.cutoff = writer.join_cutoff
            writer.close()
        finally:
            self.host = host

    def cold(self, files, named=True, expected_title="AA"):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples = dict(files)
        c.card.projects = {**self.projects, 0: ("Control", project("Control", [0] * 8))}
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.pump(1800)
        c._hub_in([0xFC])
        c.pump(100)
        c.to_bridge("rhythm", [0xCF, 0])
        c.pump(100)
        c.rhythm_tap(3)
        c.pump(3000)
        self.open_songs()
        if named:
            c.fm1_turn("K2", 1)
            c.pump(5000)
            self.assertEqual(c.fm1_value("songs_name_hash"), title_hash(expected_title))
        else:
            c.fm1_turn("SELECT", 1)
            c.pump(300)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        c.fm1_turn("K3", 1)
        c.pump(100)
        self.manual_pack(7)
        c.to_bridge("rhythm", [0xCF, 5])
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
        c.fm1_tap("SEL")
        c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        return c

    def test_complete_managed_revision_opens_actual_frozen_knobs(self):
        c = self.cold(self.saved)
        start = len(c.hub_log)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.fm1_tap("SEL")
        c.pump(12000)
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertEqual(self.last_cutoff(start), self.cutoff,
                         (c.fm1_value("songs_open_status"), text_hash("Song opened")))
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertTrue(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertFalse(c.card.writes)

    def refuse(self, files):
        c = self.cold(files, named=False)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(12000)
        self.assertEqual(c.fm1_value("ns_open"), 6, c.hub_log_text(25))
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertEqual(c.fm1_value("songs_open_pending"), 0)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)
        c.fm1_tap("HOME")
        c.pump(2000)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))

    def test_missing_title_never_applies_buddy_data(self):
        files = dict(self.saved)
        del files[4]
        self.refuse(files)

    def test_same_checksum_wrong_title_never_applies_buddy_data(self):
        files = dict(self.saved)
        name, title = files[4]
        changed = bytearray(title)
        changed[56] = ord("B")
        changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(title), zlib.crc32(changed))
        files[4] = name, bytes(changed)
        self.refuse(files)

    def test_wrong_parts_binding_never_applies_buddy_data(self):
        files = dict(self.saved)
        name, data = files[3]
        changed = bytearray(data)
        changed[60] ^= 1
        files[3] = name, bytes(changed)
        self.refuse(files)

    def test_title_disappears_during_native_recheck(self):
        self.late_title_change(remove=True)

    def test_same_outer_crc_title_swap_during_native_recheck(self):
        self.late_title_change(remove=False)

    def late_title_change(self, remove):
        c = self.cold(self.saved)
        answer = c.card.answer
        changed = []
        start = len(c.hub_log)

        def peer(msg):
            if msg[:8] == knobs.FILES + [1] and c.fm1_value("ns_open") == 8 and not changed:
                name, title = c.card.samples.pop(4)
                if not remove:
                    data = bytearray(title)
                    data[56] = ord("B")
                    data[120:124] = zlib.crc32(data[44:120]).to_bytes(4, "little")
                    self.assertEqual(zlib.crc32(data), zlib.crc32(title))
                    c.card.samples[4] = name, bytes(data)
                changed.append(True)
            return answer(msg)

        c.card.answer = peer
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertTrue(changed)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)

    def test_replaced_knobs_after_preflight_cannot_apply(self):
        c = self.cold(self.saved)
        answer = c.card.answer
        replaced = []
        start = len(c.hub_log)

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:19] == [5, 7, 3] and c.fm1_value("ns_open") == 5
                    and not replaced):
                name, data = c.card.samples[3]
                changed = bytearray(data)
                changed[knobs.CUTOFF_AT + 8] = 37
                c.card.samples[3] = name, bytes(changed)
                replaced.append(True)
            return answer(msg)

        c.card.answer = peer
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertTrue(replaced)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertNotEqual(self.last_cutoff(start), 37)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertFalse(c.card.writes)

    def test_replaced_parts_after_preflight_cannot_apply(self):
        c = self.cold(self.saved)
        answer = c.card.answer
        replaced = []
        start = len(c.hub_log)

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:19] == [5, 7, 2] and c.fm1_value("ns_open") == 5
                    and not replaced):
                name, data = c.card.samples[2]
                changed = bytearray(data)
                changed[-1] ^= 1
                c.card.samples[2] = name, bytes(changed)
                replaced.append(True)
            return answer(msg)

        c.card.answer = peer
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertTrue(replaced)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertNotEqual(self.last_cutoff(start), self.cutoff)
        self.assertFalse(c.card.writes)

    def test_native_changes_during_archive_preflight_refuse(self):
        c = self.cold(self.saved)
        answer = c.card.answer
        replaced = []
        start = len(c.hub_log)

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:19] == [3, 7, 5] and c.fm1_value("ns_open") == 8
                    and not replaced):
                name, data = c.card.projects[5]
                changed = bytearray(data)
                changed[0x28D30] ^= 1
                c.card.projects[5] = name, bytes(changed)
                replaced.append(True)
            return answer(msg)

        c.card.answer = peer
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertTrue(replaced)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)

    def test_multiple_generations_never_guess(self):
        files = dict(self.saved)
        files[10] = ("10_CB Knobs 06-0002.wav", files[3][1])
        self.refuse(files)


for _name in dir(bp_open.BuddyPlaySongOpen):
    if _name.startswith("test_") and _name not in ManagedColdOpen.__dict__:
        setattr(ManagedColdOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
