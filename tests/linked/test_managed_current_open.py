"""#1231: cold Current Open of the real second managed writer output."""
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_parts_intent as intent
import test_managed_second_revision as second
from test_hub_song_open import text_hash


def instrument_current(folder):
    """Extend only the copied, opt-in marker reader, not shipped code."""
    def replace(name, old, new):
        intent.replace_file(folder, name, old, new)

    f = "managed_song_cold_open.h"
    replace(f, "    struct srb_file parts,title,native_file;",
            "    unsigned mask[3];uint8_t loc_seen[16];\n"
            "    struct srb_file parts,title,native_file;")
    path = folder / f
    source = path.read_text()
    start = source.index("static void ns_o_row(")
    end = source.index("static int ns_o_bound(", start)
    replace(f, source[start:end], """
static void ns_o_row(struct song_native_deps *d,unsigned slot,const uint8_t *name,unsigned n){
    unsigned kind=3,gen=st_locator(slot,name,n,d->project);
    if(gen)kind=2;
    else if(sb_project_archive(d,name,n)){
        unsigned skip=0,prefix=0;
        while(skip<n && lib_digit(name[skip])){
            if(skip<4)prefix=prefix*10u+name[skip]-'0';
            skip++;
        }
        if(skip && skip<n && name[skip]=='_'){
            if(skip>3 || prefix!=slot)ns_o.bad=1;
            name+=skip+1;n-=skip+1;
        }
        kind=lib_ci(name,"CB Parts ",9)?0:1;
        if(n==20 && !memcmp(name+12,"0001",4))gen=1;
        else if(n==20 && !memcmp(name+12,"0002",4))gen=2;
    }else if(sc_archive_project(name,n,1)==d->project+1u)ns_o.bad=1;
    if(kind>=3)return;
    if(gen<1 || gen>2 || slot>=128 ||
       (ns_o.mask[kind]&(1u<<(gen-1))) ||
       (ns_o.loc_seen[slot/8]&(1u<<(slot%8)))){
        ns_o.bad=1;return;
    }
    ns_o.mask[kind]|=1u<<(gen-1);
    ns_o.loc_seen[slot/8]|=1u<<(slot%8);
    ns_o.count[kind]++;
    if(gen==2)ns_o.slot[kind]=slot;
}
""")
    # Current-only proof for the renamed second revision. Missing newest
    # title must not pick the older one by file order. Keep-name and
    # explicit Previous will need their own selection contract.
    replace(f, "ns_o.count[0]!=1 ||\n       ns_o.count[1]!=1 || ns_o.count[2]!=1",
            "ns_o.mask[0]!=3 ||\n       ns_o.mask[1]!=3 || ns_o.mask[2]!=3")
    replace(f, "b[50]!=1 || b[51]", "b[50]!=2 || b[51]")
    replace(f, "ns_o.pair[2]==1", "ns_o.pair[2]==2")
    replace(f, "hpf_archive_valid(&ns_o_parts,ns_o.bytes,1)",
            "hpf_archive_valid(&ns_o_parts,ns_o.bytes,2)")
    replace(f, "d->native_crc,1))", "d->native_crc,2))")
    replace(f, "f->gen[f->tried]!=1", "f->gen[f->tried]!=2")
    replace(f, "ks_parts_id.gen==1", "ks_parts_id.gen==2")
    replace("song-open.h", "    if(ns_o_gate(s,d,g))return 1;",
            "    if(so_prev_pick){ns_o_refuse();return 1;}\n"
            "    if(ns_o_gate(s,d,g))return 1;")
    replace("app.c", 'else if(!strcmp(what,"direct_job"))*got=direct.job;',
            'else if(!strcmp(what,"direct_job"))*got=direct.job;'
            '\n    else if(!strcmp(what,"ns_applied_crc"))*got=ks_parts_id.crc;'
            '\n    else if(!strcmp(what,"ns_applied_gen"))*got=ks_parts_id.gen;')


class ManagedCurrentOpen(second.ManagedSecondRevision):
    @classmethod
    def setUpClass(cls):
        mark = intent.mark_reader

        def reader(folder: Path):
            mark(folder)
            instrument_current(folder)

        with patch.object(intent, "mark_reader", side_effect=reader):
            super().setUpClass()

    def test_current_opens_actual_second_revision(self):
        writer = self.prepare_b()
        self.assertEqual(len(self.execute_b(writer)), 1)
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertNotEqual(writer.join_cutoff, self.cutoff)
        second_cutoff = writer.join_cutoff
        files = dict(writer.card.samples)
        writer.close()
        c = self.cold(files, expected_title="AAA")
        start = len(c.hub_log)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Song opened"))
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 2)
        self.assertEqual(c.fm1_value("ns_applied_crc") & 0xffffffff, zlib.crc32(files[5][1]))
        self.assertNotEqual(zlib.crc32(files[5][1]), zlib.crc32(files[2][1]))
        self.assertEqual(self.last_cutoff(start), second_cutoff)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, files)
        c.close()
        # Both interrupted images are captured at the actual upload
        # boundaries from the writer, not crafted by the reader.
        for cut in (self.cut_b_parts, self.cut_b_knobs):
            with self.subTest(cut=sorted(cut)):
                self.refuse(cut)
                self.c.close()
        # A duplicate generation and a valid but wrong newest title must
        # also refuse. The latter's whole-file CRC is unchanged.
        duplicate = {**files, 8: files[5]}
        wrong = dict(files)
        name, wav = wrong[7]
        changed = bytearray(wav)
        changed[56] = ord("B")
        changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(changed), zlib.crc32(wav))
        wrong[7] = name, bytes(changed)
        for bad in (duplicate, wrong):
            with self.subTest(bad=sorted(bad)):
                self.refuse(bad)
                self.c.close()

        # A replacement between proof and actual replay must not fall
        # back to A's valid knobs or apply the new unverified values.
        c = self.cold(files, expected_title="AAA")
        answer = c.card.answer
        replaced = []

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg) >= 20
                    and msg[16:19] == [5, 7, 6]
                    and c.fm1_value("ns_open") == 5 and not replaced):
                name, data = c.card.samples[6]
                changed = bytearray(data)
                changed[knobs.CUTOFF_AT + 8] = 37
                c.card.samples[6] = name, bytes(changed)
                replaced.append(True)
            return answer(msg)

        c.card.answer = peer
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertTrue(replaced)
        self.assertEqual(c.fm1_value("ns_open"), 6)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song incomplete"))
        self.assertNotIn(self.last_cutoff(start), (37, self.cutoff, second_cutoff))
        self.assertFalse(c.card.writes)


for _name in dir(second.ManagedSecondRevision):
    if _name.startswith("test_") and _name not in ManagedCurrentOpen.__dict__:
        setattr(ManagedCurrentOpen, _name, None)


if __name__ == "__main__":
    unittest.main()
