"""#1231: cold compiled Open consumes real original-publication PCM receipt."""
import unittest
from pathlib import Path
from unittest.mock import patch

import test_managed_auto_recall as auto
import test_managed_original_pcm_identity as original
import test_managed_song_cold_open as cold
import test_song_native_save_handshake_hub as native
from test_managed_parts_intent import mark_reader
from test_protected_native_playable_filter import instrument_candidate_filter


def instrument_reader(folder, base):
    base(folder)
    folder = Path(folder)
    auto.instrument_auto(folder)
    mark_reader(folder)
    instrument_candidate_filter(folder)
    original.instrument_candidate_pcm(folder)

    def replace(f, a, b):
        path = folder / f
        text = path.read_text()
        assert text.count(a) == 1, (f, a)
        path.write_text(text.replace(a, b))

    f = "managed_song_cold_open.h"
    replace(f, "NSO_COMPLETE, NSO_NATIVE };", "NSO_COMPLETE, NSO_NATIVE, NSO_PCM };")
    replace(f, "static struct hpf_state ns_o_parts;",
            "enum { NPC_BYTES=16+128*8 };\n"
            "static struct song_pcm_check ns_o_pcm;\n"
            "static unsigned ns_o_pcm_slot;\n"
            "static struct hpf_state ns_o_parts;")
    replace(f, "if(ns_o.bytes<76 || memcmp(b+44,\"CBK1\",4) || b[48]!=4",
            "if(ns_o.bytes<80+NPC_BYTES || memcmp(b+44,\"CBK1\",4) || b[48]!=5")
    replace(f, 'ns_o_wave("cbks",32u+KS_ROW*b[49])',
            'ns_o_wave("cbks",36u+NPC_BYTES+KS_ROW*b[49])')
    replace(f, "b+76u+KS_ROW*i,b+76u+KS_ROW*j",
            "b+80u+NPC_BYTES+KS_ROW*i,b+80u+NPC_BYTES+KS_ROW*j")
    replace(f, "    memcpy(ns_o.pair,b+52,SRB_PAIR4);",
            "    uint32_t sum=~0u;for(unsigned i=52;i<76+NPC_BYTES;i++)sum=cb_crc32_byte(sum,b[i]);\n"
            "    if(~sum!=ks_le32(b+76+NPC_BYTES))return 0;\n"
            "    memcpy(ns_o.pair,b+52,SRB_PAIR4);")
    replace(f, "static int ns_o_read_byte(unsigned pos,uint8_t b){",
            "static int ns_o_read_byte(unsigned pos,uint8_t b){\n"
            "    if(ns_o.state==NSO_PCM){spc_byte(&ns_o_pcm,pos,direct.declared,b);return 1;}")
    replace(f, "static int ns_o_read_done(void){", """
static int ns_o_pcm_plan(const struct song_native_deps *d){
    const uint8_t *r=ns_o.knob_bytes+76;uint8_t refs[16];
    if(!snd_valid(d) || d->unknown_flips)return 0;
    memcpy(refs,d->flips,16);
    for(unsigned i=0;i<8;i++){
        if(d->base[i]>=128)return 0;
        refs[d->base[i]/8]|=(uint8_t)(1u<<(d->base[i]%8));
    }
    if(memcmp(refs,r,16))return 0;
    for(unsigned i=0;i<128;i++){
        uint32_t size=ks_le32(r+16+8*i),crc=ks_le32(r+20+8*i);
        if(refs[i/8]&(1u<<(i%8))){if(size<44 || snd_pcm_state(d,i)!=2)return 0;}
        else if(size || crc)return 0;
    }
    return 1;
}
static void ns_o_pcm_next(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    const uint8_t *r=ns_o.knob_bytes+76;
    while(ns_o_pcm_slot<128 && !(r[ns_o_pcm_slot/8]&(1u<<(ns_o_pcm_slot%8))))ns_o_pcm_slot++;
    sb_end_read();
    if(ns_o_pcm_slot>=128){ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return;}
    memset(&ns_o_pcm,0,sizeof ns_o_pcm);ns_o.state=NSO_PCM;
    d->check_slot=(uint8_t)ns_o_pcm_slot;d->check_state=1;
    g->stage=SG_PCM;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();
}
static int ns_o_read_done(void){
    if(ns_o.state==NSO_PCM){
        struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
        struct sb_manual_guide *g=sb_guide(d);unsigned slot=ns_o_pcm_slot;
        const uint8_t *r=ns_o.knob_bytes+76;
        if(!ns_o_bound(d,g) || direct_slot()!=slot || direct_file_pack()!=ns_o.pack ||
           !spc_valid(&ns_o_pcm,direct.declared) || direct.declared!=ks_le32(r+16+slot*8) ||
           ~direct.crc!=ks_le32(r+20+slot*8)){ns_o_refuse();return 1;}
        ns_o_pcm_slot++;ns_o_pcm_next(s,d,g);return 1;
    }
""")
    replace(f, "sb_end_read();ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return 1;",
            "if(!ns_o_pcm_plan(d)){ns_o_refuse();return 1;}\n"
            "    ns_o_pcm_slot=0;ns_o_pcm_next(s,d,g);return 1;")
    replace(f, "|| ns_o.state==NSO_NATIVE){", "|| ns_o.state==NSO_NATIVE || ns_o.state==NSO_PCM){")
    replace(f, "ks_pr.version==4", "ks_pr.version==5")
    f = "buddy-play-knob-file.h"
    replace(f, "return version==4?32u:", "return version==5?1076u:version==4?32u:")
    replace(f, "b>4 || (b==4 && !ns_o_allow_knobs())",
            "b>5 || (b>=4 && !ns_o_allow_knobs())")
    # Full byte comparison to the sealed preflight copy already occurs
    # before the live parser sees the version-5 file. Skip receipt bytes.
    replace(f, "if(p<hd){ks_pr.prec[p-8]=b;return;}",
            "if(p<hd){if(p<32)ks_pr.prec[p-8]=b;return;}")


class ManagedOriginalPCMOpen(cold.ManagedColdOpen):
    @classmethod
    def setUpClass(cls):
        reader = cold.instrument_reader
        writer = native.instrument
        with patch.object(cold, "instrument_reader", side_effect=lambda folder: instrument_reader(folder, reader)), \
             patch.object(native, "instrument", side_effect=lambda folder, **_kw: original.instrument(folder, writer)):
            super().setUpClass()

    direct_rig = auto.ManagedAutoRecall.direct_rig
    select_target = auto.ManagedAutoRecall.select_target

    def test_parts_only_cut_cannot_bypass_explicit_open(self):
        files = dict(self.saved)
        self.assertEqual(files[2][1][48], 3)
        del files[3]
        del files[4]
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertFalse(c.card.writes)

    def test_cold_current_open_does_not_apply_same_name_replacement(self):
        files = dict(self.saved)
        name, wav = files[1]
        files[1] = name, wav[:-1] + bytes([wav[-1] ^ 1])
        self.refuse(files)

    def test_original_receipt_applies_real_frozen_parts_and_knobs(self):
        super().test_complete_managed_revision_opens_actual_frozen_knobs()

    def test_legacy_v4_is_not_retroactively_certified(self):
        files = dict(self.saved)
        name, raw = files[3]
        changed = bytearray(raw[:76] + raw[1120:])  # drop 1044 receipt bytes
        changed[48] = 4
        changed[4:8] = (len(changed)-8).to_bytes(4, "little")
        changed[40:44] = (int.from_bytes(raw[40:44],"little")-1044).to_bytes(4,"little")
        files[3] = name, bytes(changed)
        self.refuse(files)


for _name in dir(cold.ManagedColdOpen):
    if _name.startswith("test_") and _name not in ManagedOriginalPCMOpen.__dict__:
        setattr(ManagedOriginalPCMOpen, _name, None)

if __name__ == "__main__":
    unittest.main()
