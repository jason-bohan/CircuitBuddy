/* SPDX-License-Identifier: MPL-2.0 */
/* Formant on the Rhythm's Track 8, from Buddy Grid on the hub. The FM-1 hosts the Rhythm
   (a powered hub or a direct cable) and no laptop bridge runs, so the FM-1 does what
   web/formant-live.js does over the bridge (docs/MIDI_MAP.md section 6):
   - It asks the Rhythm's card which engine owns Track 8 (the Arrhythmia engine status,
     F0 00 20 29 00 60 10 0B F7) and takes Track 8 only when the stock Formant engine is
     loaded, stable and published for that pack, with the same checks as the bridge
     (web/rhythm-engine-status.js, publishedFormant in formant-live.js).
   - Sample + 8 then opens the FM-1's Formant page, seeded from the project's Track 8
     (sample slot = preset, Tune = Vowel, Start = Attack), which the FM-1 reads itself.
   - The FM-1's knobs and SEL, and the Rhythm's knobs (AF 96/80 Vowel, AF 111/81 Attack,
     AF 82..87 the six macros past it), send Track 8's CC 8 and 21..28 on its channel.
     A macro past Attack is sent only once the FM-1 has seen its value from the Rhythm.
   - Buddy Grid's keyboard (A5) plays Track 8 on its channel, as the bridge's notes do.
   - Note on Track 8 opens the FM-1 roll of Track 8's part (hub-parts.h, rack slot 7): the
     Note grid draws it and the Rhythm's clock plays it on Track 8's channel, as the bridge's
     Formant lane does; Sample brings back the Formant page.
   The knob values aren't saved here: the Rhythm keeps Track 8's own settings. */
static uint32_t hf_keys;   /* FM-1 keys sounding on Track 8's Formant (app.c), to release them there */
static uint8_t hf_state;   /* engine status for hf_pack: 0 unknown, 1 asked, 2 Formant, 3 not Formant */
static uint8_t hf_pack,hf_flags;
static uint16_t hf_asked;  /* plat_ms() of the question, low 16 bits */
enum { HF_TAIL_BAD=1, HF_PHASE_BIT=2, HF_WANT=4, HF_OPEN=8, HF_MAP=16, HF_MAP_WAIT=32, HF_GRID=64 };
static const uint8_t hf_query[]={240,0,32,41,0,96,16,11,247};
#define HF_FORMANT_CRC 0xE5973C87u

static void hf_ask(void){
    if(direct_usb_frame(hf_query,sizeof hf_query)){hf_state=1;hf_asked=(uint16_t)plat_ms();}
}
static void hub_formant_forget(void){hf_state=0;hf_flags&=(uint8_t)~(HF_WANT|HF_MAP|HF_MAP_WAIT|HF_GRID);}
/* The reply's bytes past direct.header, as they arrive: 253 bytes in all. */
static void hub_formant_tail(unsigned pos,uint8_t b){
    if(hf_state!=1)return;
    if(pos==sizeof direct.header)hf_flags&=(uint8_t)~(HF_TAIL_BAD|HF_PHASE_BIT);
    if(memcmp(direct.header,hf_query,8))return;
    unsigned bad=0;
    if((pos<=146 && (pos-11)%5==0) || (pos>=157 && pos<=247 && (pos-157)%5==0))bad=b>15;
    if(pos==151)bad|=b!=6;                 /* published voice: Formant */
    if(pos==152)bad|=b&1;                  /* token */
    if(pos==153)bad|=b==5;                 /* loader */
    if(pos==154)bad|=b!=3;                 /* queue */
    if(pos==155 || pos==156)bad|=b!=0;     /* busy, excluded */
    if(pos==220 && (b&1))hf_flags|=HF_PHASE_BIT;
    if(pos==221 && !(hf_flags&HF_PHASE_BIT))bad|=b==1 || b==2;   /* the pack phase is loading */
    if(pos>=237 && pos<=241)bad|=pos==239?(b!=0 && b!=4):b!=(pos==241);   /* health 1 or 0x10001 */
    if(bad)hf_flags|=HF_TAIL_BAD;
}
static uint32_t hf_word(unsigned at){
    const uint8_t *h=direct.header+at;
    return (uint32_t)h[0]<<28|(uint32_t)h[1]<<21|(uint32_t)h[2]<<14|(uint32_t)h[3]<<7|h[4];
}
static void hf_open(void);
static void hf_decided(void){
    if(!(hf_flags&HF_WANT))return;
    hf_flags&=(uint8_t)~HF_WANT;
    if(hf_state==2)hf_open();
    else hub_event(0xaf,119,15);     /* not Formant: Track 8 is a hub engine slot as before */
}
/* 1 when the frame was the engine status reply. */
static int hub_formant_frame(unsigned n){
    const uint8_t *h=direct.header;
    if(n<11 || memcmp(h,hf_query,8))return 0;
    if(hf_state!=1)return 1;
    unsigned ok=n==252 && h[8]==69 && h[9]==5 && h[10]<=31 && (h[10]&25)==25 && (h[10]&24)==24 &&
                !(hf_flags&HF_TAIL_BAD);
    for(unsigned at=11;ok && at<112;at+=5)ok=h[at]<=15;
    if(ok){
        uint32_t resident=hf_word(21),candidate=hf_word(31);
        ok=hf_word(11)==0x31504f45u && !(hf_word(16)&255) &&
           (resident&0xffffffu)==0x601u &&                       /* pair 1, kind 6 (Formant), no fault */
           hf_word(26)==HF_FORMANT_CRC && hf_word(36)==HF_FORMANT_CRC &&
           ((candidate>>8)&255)==6 && (!direct.have_pack || (candidate&255)==direct.pack) &&
           hf_word(61)==0x6d726f66u && hf_word(66)==0x746e61u;   /* "form", "ant" */
        hf_pack=(uint8_t)(candidate&255);
    }
    if(!ok)hf_pack=direct.pack;
    hf_state=ok?2:3;
    formant_available=ok;
    hf_decided();
    return 1;
}
/* Asked once Buddy Grid speaks (its first AF word), and again after a pack change, so the
   answer is in before Track 8 is tapped. A Rhythm without Arrhythmia never answers: not Formant. */
static void hub_formant_poll(void){
    if(hf_state==1 && (uint16_t)((uint16_t)plat_ms()-hf_asked)>400u){
        hf_state=3;hf_pack=direct.pack;formant_available=0;hf_decided();
    }
    if(hf_state>=2 && direct.have_pack && direct.pack!=hf_pack)hub_formant_forget();
    if(!hf_state && (hf_flags&HF_GRID) && direct.job==DR_IDLE && !direct.quiet && !direct.wanted && !direct.kit_pending)hf_ask();
    if((hf_flags&HF_MAP_WAIT) && direct.job==DR_IDLE && !direct.quiet){
        hf_flags=(uint8_t)((hf_flags&~HF_MAP_WAIT)|HF_MAP);
        if(direct.have_map)hub_formant_mapped();else direct_begin(DR_SETTINGS);
    }
}
/* The Rhythm's Formant engine owns Track 8 and no FM-1 engine is assigned to it (rack slot 7):
   Track 8's part (hub-parts.h) then plays Formant on Track 8's channel. */
static int hub_formant_owns(void){return hf_state==2 && !track_kind[5];}
static unsigned hf_channel(void){return direct.channels[7];}
static void hf_cc(unsigned cc,unsigned value){
    unsigned ch=hf_channel();
    if(ch>15 || !plat_midi_out_room(TO_USB))return;
    plat_midi_send(0x0bu|((0xb0u|ch)<<8)|(cc<<16)|(value<<24),TO_USB);
}
static void hf_note(unsigned pitch,unsigned velocity){
    unsigned ch=hf_channel();
    if(ch>15 || !plat_midi_out_room(TO_USB))return;
    plat_midi_send((velocity?9u:8u)|(((velocity?0x90u:0x80u)|ch)<<8)|(pitch<<16)|(velocity<<24),TO_USB);
}
static void hf_leave(void){
    if(!(hf_flags&HF_OPEN))return;
    hf_flags&=(uint8_t)~HF_OPEN;
    for(unsigned k=0;k<25;k++)if(hub_pads&(1u<<k))hf_note(hub_pitch(k,hub_pads_at),0);
    hub_pads=0;
}
/* Track 8's values from the project the FM-1 read; the page opens on them. */
static void hf_show(void){
    hub_release();hub_focus=0;
    /* The Note grid then edits Track 8's part, and leaving its roll comes back here
       (cb_formant_view: slot 7, kind 8, as over the bridge). */
    if(hub_formant_owns()){hub_focus=7;cb_slot_number=7;cb_slot_kind=8;}
    formant_available=1;
    formant_preset=direct.slot[7]<16?direct.slot[7]:127;
    formant_morph=direct.tune8;formant_attack=direct.start[7];formant_saved=1;
    formant_known=0;
    hf_flags|=HF_OPEN;
    if(cb_page!=CB_FORMANT)cb_enter(CB_FORMANT);
    cb_dirty=1;
}
/* The project read for hf_show has finished: 1 when it was ours. */
static int hub_formant_mapped(void){
    if(!(hf_flags&HF_MAP))return 0;
    hf_flags&=(uint8_t)~HF_MAP;
    direct_end();direct_status("Formant: Track 8");
    if(hf_state==2)hf_show();
    return 1;
}
static void hf_open(void){
    if(direct.have_map){hf_show();return;}
    hf_flags|=HF_MAP_WAIT;direct_status("Reading Rhythm project");   /* hub_formant_poll starts it */
}
/* The FM-1's Formant knobs and SEL (formant_control), on the hub: 1 when handled here. */
static int hub_formant_control(unsigned control,int delta){
    if(!(hf_flags&HF_OPEN) || !direct.connected)return 0;
    if(control==3){hf_leave();return 1;}
    if(control<3){
        static const uint8_t cc[]={8,21,22};
        uint8_t *field=control==0?&formant_preset:control==1?&formant_morph:&formant_attack;
        unsigned value=control==0 && *field==127?0u:(unsigned)cb_bound((int)*field+delta,control?127:15);
        if(value==*field)return 1;
        *field=(uint8_t)value;formant_saved=0;hf_cc(cc[control],value);cb_dirty=1;
        return 1;
    }
    unsigned i=control-4;
    if(i>=6)return 1;
    if(!(formant_known&(1u<<i))){
        static const char *const names[6]={"Formant: move Decay on Track 8 once","Formant: move Sustain on Track 8 once",
            "Formant: move Release on Track 8 once","Formant: move Shift on Track 8 once",
            "Formant: move Bandwidth on Track 8 once","Formant: move Breath on Track 8 once"};
        direct_status(names[i]);return 1;
    }
    unsigned value=(unsigned)cb_bound((int)formant_extra[i]+delta,127);
    if(value!=formant_extra[i]){formant_extra[i]=(uint8_t)value;hf_cc(23+i,value);cb_dirty=1;}
    return 1;
}
/* Track 8's own CCs from the Rhythm (its knobs): the page follows them. */
static void hub_formant_cc(unsigned status,unsigned cc,unsigned v){
    if(hf_state!=2 || status!=(0xb0u|hf_channel()) || v>127)return;
    if(cc==8){formant_preset=v<16?(uint8_t)v:127;formant_saved=0;}
    else if(cc==21)formant_morph=(uint8_t)v;
    else if(cc==22)formant_attack=(uint8_t)v;
    else if(cc>=23 && cc<=28){formant_extra[cc-23]=(uint8_t)v;formant_known|=(uint8_t)(1u<<(cc-23));}
    else return;
    if(cb_page==CB_FORMANT)cb_dirty=1;
}
/* A Buddy Grid word for Track 8's Formant; 1 when handled here. */
static int hub_formant_event(unsigned status,unsigned key,unsigned v){
    if(status!=0xaf && status!=0xa5)return 0;
    if(status==0xaf)hf_flags|=HF_GRID;
    if(status==0xaf && key==119 && v>=1 && v<=15){
        if(v!=15){
            if(hf_flags&HF_OPEN){hf_leave();if(cb_page==CB_FORMANT){formant_remote_close=1;cb_enter(CB_SYNTH);formant_remote_close=0;}}
            hf_flags&=(uint8_t)~(HF_WANT|HF_MAP|HF_MAP_WAIT);
            return 0;
        }
        if(hf_state==2){hf_open();return 1;}
        if(hf_state==0){hf_flags|=HF_WANT;hf_ask();return hf_state==1;}
        if(hf_state==1){hf_flags|=HF_WANT;return 1;}
        return 0;
    }
    if(!(hf_flags&HF_OPEN))return 0;
    if(status==0xa5){
        if(key==127){if(v==63 || v==65){hf_leave();hf_flags|=HF_OPEN;cb_keyboard_octave((int)cb_octave+(v==65?1:-1));}}
        else if(key>=24 && key<=48){
            unsigned k=key-24,bit=1u<<k;
            if(v && !(hub_pads&bit)){
                if(!hub_pads)hub_pads_at=(uint8_t)cb_octave;
                hub_pads|=bit;hf_note(hub_pitch(k,hub_pads_at),v);
            }else if(!v && (hub_pads&bit)){hub_pads&=~bit;hf_note(hub_pitch(k,hub_pads_at),0);}
        }
        return 1;
    }
    if(mixer_open==CB_OVERLAY_MIXER || v<1 || v>127)return 0;
    if(key==96 || key==80)return hub_formant_control(1,(int)v-64);
    if(key==111 || key==81)return hub_formant_control(2,(int)v-64);
    if(key>=82 && key<=87)return hub_formant_control(4+key-82,(int)v-64);
    return 0;
}
