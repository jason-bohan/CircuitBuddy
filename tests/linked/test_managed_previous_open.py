"""#1231: explicit cold Previous Open of real retained managed writer media."""
import unittest
import zlib
from unittest.mock import patch

import test_managed_current_open as current
import test_managed_parts_intent as intent
from test_hub_song_open import text_hash


def instrument_previous(folder):
    def replace(name, old, new):
        intent.replace_file(folder, name, old, new)

    f = "managed_song_cold_open.h"
    replace(f, "unsigned mask[3];uint8_t loc_seen[16];",
            "unsigned mask[3],history[3][2],gen,dir_bad,failed_gen;"
            "uint8_t loc_seen[16];")
    path = folder / f
    source = path.read_text()
    start = source.index("static void ns_o_row(")
    end = source.index("static int ns_o_bound(", start)
    row = source[start:end]
    replace(f, row, row.replace("ns_o.bad", "ns_o.dir_bad").replace(
        "if(gen==2)ns_o.slot[kind]=slot;", "ns_o.history[kind][gen-1]=slot;"))
    replace(f, "ns_o.state=NSO_REFUSED;\n    if(s",
            "ns_o.state=NSO_REFUSED;ns_o.failed_gen=ns_o.gen;\n    if(s")
    replace(f, "if(ns_o.state==NSO_REFUSED){direct_status",
            "if(ns_o.state==NSO_REFUSED && ns_o.failed_gen==ns_o.gen){direct_status")
    replace(f, "if(!so_guide_can_open(d,g) || ns_o.bad || ns_o.mask[0]!=3 ||\n"
            "       ns_o.mask[1]!=3 || ns_o.mask[2]!=3){",
            "if(!so_guide_can_open(d,g) || ns_o.dir_bad || ns_o.mask[0]!=3 ||\n"
            "       (ns_o.gen==2 && (ns_o.mask[1]!=3 || ns_o.mask[2]!=3)) ||\n"
            "       (ns_o.gen==1 && (!(ns_o.mask[1]&1) || !(ns_o.mask[2]&1) || "
            "(ns_o.mask[2]==3 && ns_o.mask[1]!=3)))){")
    replace(f, "ns_o.native_file=(struct srb_file)",
            "for(unsigned i=0;i<3;i++)ns_o.slot[i]=ns_o.history[i][ns_o.gen-1];\n"
            "    ns_o.native_file=(struct srb_file)")
    for a, b in (
        ("b[50]!=2", "b[50]!=ns_o.gen"),
        ("ns_o.pair[2]==2", "ns_o.pair[2]==ns_o.gen"),
        ("hpf_archive_valid(&ns_o_parts,ns_o.bytes,2)",
         "hpf_archive_valid(&ns_o_parts,ns_o.bytes,ns_o.gen)"),
        ("d->native_crc,2))", "d->native_crc,ns_o.gen))"),
        ("f->gen[f->tried]!=2", "f->gen[f->tried]!=ns_o.gen"),
        ("ks_parts_id.gen==2", "ks_parts_id.gen==ns_o.gen"),
    ):
        replace(f, a, b)
    replace(f, "static int ns_o_knob_target(void){", """
static unsigned ns_o_pick_knob(void){
    if(ns_o.state==NSO_APPLY && ns_o_open_active() && ns_o.gen==1 &&
       bp_ks.slot[1]==ns_o.slot[1] && bp_ks.gen[1]==1)return 1;
    return 0;
}
static int ns_o_knob_target(void){""")
    replace("app.c", '#include "direct-rhythm.h"',
            'static unsigned ns_o_pick_knob(void);\n#include "direct-rhythm.h"')
    replace("buddy-play-knob-file.h", "bp_ks.retry=1;bp_ks.tried=0;   /* started from",
            "bp_ks.retry=1;bp_ks.tried=ns_o_pick_knob();   /* started from")
    f = "song-open.h"
    replace(f, "    if(so_prev_pick){ns_o_refuse();return 1;}\n"
            "    if(ns_o_gate(s,d,g))return 1;",
            "    if(ns_o.state!=NSO_APPLY){\n"
            "        if(so_prev_pick && !so_prev_armed)return so_open_previous_from_guide(s,d,g);\n"
            "        ns_o.gen=so_prev_pick?1:2;\n"
            "    }\n    if(ns_o_gate(s,d,g))return 1;")
    replace(f, "    const uint8_t *r=ks_pr.prec;",
            "    if(ns_o.state==NSO_APPLY && ns_o.gen==1)return ns_o_allow_knobs() && "
            "ks_pr.pver==4 && !memcmp(ks_pr.prec,ns_o.pair,SRB_PAIR4) && "
            "ks_parts_id.valid && ks_parts_id.gen==1 && ks_parts_id.crc==ns_o.parts.crc && "
            "ks_parts_id.size==ns_o.parts.size;\n    const uint8_t *r=ks_pr.prec;")
    replace(f, 'else direct_status("Previous version opened");\n        return;',
            'else direct_status("Previous version opened");\n'
            '        ns_o_finish(so_open.parts,missing);\n        return;')


class ManagedPreviousOpen(current.ManagedCurrentOpen):
    @classmethod
    def setUpClass(cls):
        instrument = current.instrument_current

        def reader(folder):
            instrument(folder)
            instrument_previous(folder)

        with patch.object(current, "instrument_current", side_effect=reader):
            super().setUpClass()

    def previous(self, files, title, after_refusal=False):
        c = self.cold(files, expected_title=title)
        start = len(c.hub_log)
        if after_refusal:
            c.fm1_tap("SEL")
            c.pump(12000)
            self.assertEqual(c.fm1_value("ns_open"), 6)
            self.assertEqual(c.fm1_value("ns_notes"), 0)
            self.assertIsNone(self.last_cutoff(start))
        c.fm1_tap("EDIT")
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertFalse(c.card.writes)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Previous version opened"))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 1)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[2][1]))
        self.assertEqual(self.last_cutoff(start), self.cutoff)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)
        c.close()

    def test_previous_opens_actual_retained_first_revision(self):
        writer = self.prepare_b()
        self.assertEqual(len(self.execute_b(writer)), 1)
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertNotEqual(writer.join_cutoff, self.cutoff)
        second_cutoff = writer.join_cutoff
        files = dict(writer.card.samples)
        writer.close()
        self.previous(files, "AAA")
        for cut in (self.cut_b_parts, self.cut_b_knobs):
            with self.subTest(cut=sorted(cut)):
                self.previous(cut, "AA", after_refusal=True)

        # Previous is not automatically trusted just because its three
        # filenames survived. Corrupt the old title, but preserve its
        # complete WAV checksum, then refuse before applying old notes.
        corrupt = dict(files)
        name, wav = corrupt[4]
        changed = bytearray(wav)
        changed[56] = ord("B")
        changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(wav), zlib.crc32(changed))
        corrupt[4] = name, bytes(changed)
        c = self.cold(corrupt, expected_title="AAA")
        start = len(c.hub_log)
        c.fm1_tap("EDIT")
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertIsNone(self.last_cutoff(start))
        self.assertEqual(c.card.samples, corrupt)
        self.assertFalse(c.card.writes)
        c.close()

        # The successor still opens B on explicit Current, irrespective
        # of whether the earlier title is damaged, without altering media.
        c = self.cold(corrupt, expected_title="AAA")
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 2)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[5][1]))
        self.assertEqual(self.last_cutoff(start), second_cutoff)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, corrupt)



for _name in dir(current.ManagedCurrentOpen):
    if _name.startswith("test_") and _name not in ManagedPreviousOpen.__dict__:
        setattr(ManagedPreviousOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
