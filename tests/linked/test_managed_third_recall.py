"""#1231: Current C and explicit Previous B of actual third writer media."""
import unittest
import zlib
from unittest.mock import patch

import test_managed_parts_intent as intent
import test_managed_previous_open as previous
import test_managed_retained_previous_open as historical
import test_managed_third_append as third
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project
from rhythm_standin import RhythmStandin
from test_hub_song_browser import title_hash
from test_hub_song_open import text_hash


def instrument_third_reader(folder):
    def replace(file, old, new):
        intent.replace_file(folder, file, old, new)

    f = "managed_song_cold_open.h"
    replace(f, "history[3][2],gen,dir_bad,failed_gen;", "history[3][3],gen,dir_bad,failed_gen,failed_previous,latest,previous;")
    replace(f, "ns_o.state=NSO_REFUSED;ns_o.failed_gen=ns_o.gen;",
            "ns_o.state=NSO_REFUSED;ns_o.failed_gen=ns_o.gen;ns_o.failed_previous=ns_o.previous;")
    replace(f, "if(ns_o.state==NSO_REFUSED && ns_o.failed_gen==ns_o.gen){direct_status",
            "if(ns_o.state==NSO_REFUSED && ns_o.failed_gen==ns_o.gen && ns_o.failed_previous==ns_o.previous){direct_status")
    replace(f, 'else if(n==20 && !memcmp(name+12,"0002",4))gen=2;',
            'else if(n==20 && !memcmp(name+12,"0002",4))gen=2;\n'
            '        else if(n==20 && !memcmp(name+12,"0003",4))gen=3;')
    replace(f, "if(gen<1 || gen>2 || slot>=128", "if(gen<1 || gen>3 || slot>=128")
    replace(f, "static int ns_o_bound(struct song_native_deps *d,struct sb_manual_guide *g){", """
static unsigned ns_o_choose_generation(struct song_native_deps *d,unsigned prev){
    unsigned all=ns_o.mask[0]|ns_o.mask[1]|ns_o.mask[2],latest=0;
    for(unsigned gen=1;gen<=3;gen++)if(all&(1u<<(gen-1)))latest=gen;
    ns_o.latest=latest;ns_o.previous=prev;
    if(!prev)return latest;
    const struct st_observer *old=sb_title(d);
    /* Native C may already have changed before its first Parts filename.
       An intact latest title that binds different native bytes is not
       Current; only an explicit Previous with its real locator may open it. */
    if(old && old->valid && sb_title_ctx.history.latest==latest &&
       memcmp(old->record.body+8,d->native_crc,4))return latest;
    return latest>1?latest-1u:0;
}
static int ns_o_bound(struct song_native_deps *d,struct sb_manual_guide *g){""")
    replace(f, "    if(!so_guide_can_open(d,g) || ns_o.dir_bad || ns_o.mask[0]!=3 ||\n"
            "       (ns_o.gen==2 && (ns_o.mask[1]!=3 || ns_o.mask[2]!=3)) ||\n"
            "       (ns_o.gen==1 && (!(ns_o.mask[1]&1) || !(ns_o.mask[2]&1) || (ns_o.mask[2]==3 && ns_o.mask[1]!=3)))){", """
    unsigned all=(1u<<ns_o.latest)-1u,needed=(1u<<ns_o.gen)-1u;
    if(!so_guide_can_open(d,g) || ns_o.dir_bad || !ns_o.gen || ns_o.gen>ns_o.latest || ns_o.latest>3 ||
       ns_o.mask[0]!=all || (!ns_o.previous && (ns_o.mask[1]!=all || ns_o.mask[2]!=all)) ||
       (ns_o.previous && ((ns_o.mask[1]&needed)!=needed || (ns_o.mask[2]&needed)!=needed ||
                          (ns_o.mask[2]&~ns_o.mask[1])))){
""")
    replace(f, "ns_o.gen==1?ns_o.pair[12+i]:d->native_crc[i]", "ns_o.previous?ns_o.pair[12+i]:d->native_crc[i]")
    replace(f, "ns_o.state==NSO_APPLY && ns_o_open_active() && ns_o.gen==1 &&\n       bp_ks.slot[1]==ns_o.slot[1] && bp_ks.gen[1]==1",
            "ns_o.state==NSO_APPLY && ns_o_open_active() && ns_o.previous &&\n       bp_ks.slot[1]==ns_o.slot[1] && bp_ks.gen[1]==ns_o.gen")
    replace(f, "static int ns_o_part_target(struct hpf_state *f){", """
static int ns_o_choose_previous_parts(struct hpf_state *f){
    if(ns_o.state!=NSO_APPLY || !ns_o.previous)return 0;
    unsigned i=f->slot[0]==ns_o.slot[0] && f->gen[0]==ns_o.gen?0:
        f->slot[1]==ns_o.slot[0] && f->gen[1]==ns_o.gen?1:2;
    if(i>1 || f->listed!=ns_o.count[0]){
        f->phase=HPF_IDLE;so_open_no_previous(1);hpf_release();return 1;
    }
    f->tried=(uint8_t)i;f->load_pending=2;return 1;
}
static int ns_o_part_target(struct hpf_state *f){""")
    replace("app.c", '#include "direct-rhythm.h"',
            'struct hpf_state;static int ns_o_choose_previous_parts(struct hpf_state *);\n#include "direct-rhythm.h"')
    replace("hub-parts-file.h", "        if(so_open_wants_previous()){   /* Songs Open previous: the older generation, never the newest */",
            "        if(so_open_wants_previous()){   /* explicit verified historical generation */\n"
            "            if(ns_o_choose_previous_parts(f))return;")
    f = "song-open.h"
    replace(f, "ns_o.gen=so_prev_pick?1:2;", "ns_o.gen=ns_o_choose_generation(d,so_prev_pick);")
    replace(f, "if(ns_o.state==NSO_APPLY && ns_o.gen==1)return ns_o_allow_knobs()", "if(ns_o.state==NSO_APPLY && ns_o.previous)return ns_o_allow_knobs()")
    replace(f, "ks_parts_id.valid && ks_parts_id.gen==1 && ks_parts_id.crc==ns_o.parts.crc", "ks_parts_id.valid && ks_parts_id.gen==ns_o.gen && ks_parts_id.crc==ns_o.parts.crc")
    f = "managed_retained_previous_open.h"
    replace(f, "if(ns_o.gen!=1 || srb_le32(ns_o.pair+12)==ns_o.native)return 0;", "if(!ns_o.previous || srb_le32(ns_o.pair+12)==ns_o.native)return 0;")
    replace(f, "ns_o.pair[2]!=1 || ns_o.pair[3]", "ns_o.pair[2]!=ns_o.gen || ns_o.pair[3]")


class ManagedThirdRecall(third.ManagedThirdAppend):
    @classmethod
    def setUpClass(cls):
        instrument = previous.instrument_previous

        def reader(folder):
            instrument(folder)
            historical.instrument_historical(folder)
            instrument_third_reader(folder)

        with patch.object(previous, "instrument_previous", side_effect=reader):
            super().setUpClass()

    def media_c(self):
        c = self.prepare_c()
        answer = c.card.answer
        self.cut_c_native = None

        def observe(msg):
            if (msg[:8] == third.knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:20] == [5, 7, 8, 1] and self.cut_c_native is None):
                self.cut_c_native = dict(c.card.samples)
            return answer(msg)

        c.card.answer = observe
        _, dispatch = self.execute_c(c)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(self.cut_c_native, self.saved)
        result = dict(c.card.projects), dict(c.card.samples), c.join_cutoff
        c.close()
        return result

    def cold_bound(self, projects, files, named=True):
        c = self.c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples = dict(files)
        c.card.projects = {**projects, 0: ("Control", project("Control", [0] * 8))}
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
            self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("AA"))
        else:
            for _ in range(5):
                if c.fm1_value("songs_project") == 5:
                    break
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

    def test_current_c_reopens_actual_third_writer(self):
        projects, files, cutoff = self.media_c()
        c = self.cold_bound(projects, files)
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 3)
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[8][1]))
        self.assertEqual(self.last_cutoff(start), cutoff)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)

    def previous_revision(self, projects, files, *, target, gen, cutoff, archive_slot, named, current_refuses=False):
        c = self.cold_bound(projects, files, named=named)
        frozen = dict(c.card.projects)
        start = len(c.hub_log)
        if current_refuses:
            c.fm1_tap("SEL")
            c.pump(18000)
            self.assertEqual(c.fm1_value("ns_open"), 6)
            self.assertEqual(c.fm1_value("ns_notes"), 0)
            self.assertIsNone(self.last_cutoff(start))
        c.fm1_tap("EDIT")
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.fm1_tap("SEL")
        c.pump(20000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2)
        self.assertEqual(c.fm1_value("rh_target"), target)
        self.assertEqual(c.fm1_value("rh_source"), 5)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.card.writes)
        c.to_bridge("rhythm", [0xCF, target])
        c.pump(1800)
        c.fm1_tap("SEL")
        c.pump(22000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), gen)
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[archive_slot][1]))
        self.assertEqual(self.last_cutoff(start), cutoff)
        self.assertEqual(c.card.projects, frozen)
        self.assertEqual(c.card.samples, files)
        self.assertFalse(c.card.writes)
        self.assertFalse(any(way == "F->R" and m and 0xc0 <= m[0] <= 0xcf
                             for _, way, m in c.hub_log[start:]))
        self.assertGreaterEqual(c.card.reads.count((3, 7, target)), 2)
        c.close()

    def test_previous_b_after_complete_c_and_each_interrupted_publication(self):
        projects, files, _ = self.media_c()
        self.previous_revision(projects, files, target=2, gen=2, cutoff=self.b_cutoff,
                               archive_slot=5, named=True)
        for cut in (self.cut_c_native, self.cut_c_parts, self.cut_c_knobs):
            with self.subTest(cut=sorted(k for k in cut if 8 <= k <= 10)):
                self.previous_revision(projects, cut, target=2, gen=2, cutoff=self.b_cutoff,
                                       archive_slot=5, named=False, current_refuses=True)

    def test_cancel_c_preparation_keeps_a_as_previous_of_unchanged_b(self):
        writer = self.prepare_c()
        requests, dispatch = self.execute_c(writer, cancel=True)
        self.assertEqual([m[8] for m in requests], [0])
        self.assertFalse(dispatch or writer.card.written)
        projects, files = dict(writer.card.projects), dict(writer.card.samples)
        self.assertEqual(projects[5], self.projects[5])
        writer.close()
        current = self.cold_bound(projects, files)
        start = len(current.hub_log)
        current.fm1_tap("SEL")
        current.pump(20000)
        self.assertEqual(current.fm1_value("ns_open"), 7)
        self.assertEqual(current.fm1_value("ns_applied_gen"), 2)
        self.assertEqual(self.last_cutoff(start), self.b_cutoff)
        self.assertFalse(current.card.writes)
        current.close()
        self.previous_revision(projects, files, target=1, gen=1, cutoff=self.cutoff,
                               archive_slot=2, named=True)

    def test_previous_b_refuses_corrupted_or_duplicate_retained_native(self):
        projects, files, _ = self.media_c()
        name, native = projects[2]
        damaged = bytearray(native)
        damaged[0x28D30] ^= 1
        wrong = {**projects, 2: (name, bytes(damaged))}
        free = next(i for i in range(3, 64) if i not in projects)
        duplicate = {**projects, free: (f"{free:02}" + name[2:], native)}
        for bad in (wrong, duplicate):
            with self.subTest(projects=sorted(bad)):
                c = self.cold_bound(bad, files)
                start = len(c.hub_log)
                c.fm1_tap("EDIT")
                c.pump(100)
                c.fm1_tap("SEL")
                c.pump(300)
                c.fm1_tap("SEL")
                c.pump(20000)
                self.assertEqual(c.fm1_value("ns_open"), 6)
                self.assertEqual(c.fm1_value("ns_notes"), 0)
                self.assertIsNone(self.last_cutoff(start))
                self.assertFalse(c.card.writes)
                self.assertEqual(c.card.samples, files)
                c.close()


for _name in dir(third.ManagedThirdAppend):
    if _name.startswith("test_") and _name not in ManagedThirdRecall.__dict__:
        setattr(ManagedThirdRecall, _name, None)


if __name__ == "__main__":
    unittest.main()
