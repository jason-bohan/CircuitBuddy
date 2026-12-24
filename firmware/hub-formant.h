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
   - The ARP overlay clocks both live keyboards through the same native
     note ledger while leaving the part's own gates independent. Mode
     changes park held keys until a fresh press, as do ownership edges.
   The knob values aren't saved here: the Rhythm keeps Track 8's own settings.
   The hosted ARP order is saved in the confirmed project's parts rack. */
/* Track 8 engine ownership for hf_pack:
   0 unknown, 1 checking, 2 Formant, 3 unverified, 4 sample-only, 5 other published engine. */
enum { HF_UNKNOWN=0, HF_CHECKING=1, HF_FORMANT=2, HF_UNVERIFIED=3, HF_SAMPLES=4, HF_OWNED=5 };
static uint32_t hf_retired_keys; /* held panel sources after retirement: wait for physical release, even on a new link */
static uint32_t hf_keys;   /* FM-1 keys sounding on Track 8's Formant (app.c), to release them there */
static uint8_t hf_state;
static uint8_t hf_pack,hf_flags;
static uint16_t hf_asked;  /* plat_ms() of the question, low 16 bits */
/* Extended ownership state stays in PLAT_POOL so ordinary static RAM usage does not grow. */
static struct {
    uint16_t note_page;  /* leased track page + 1, zero when no sounding or pending Formant note */
    uint8_t tail_pub,tail_queue,ext;
    char owner[17],msg[64];
} hf_ext PLAT_POOL;
struct hf_note_table {
    uint8_t pending,used;
    struct {uint8_t route,pitch;} notes[HN_SRC_COUNT]; /* queued attack; route = channel + 1, bit 7 pending off */
};
_Static_assert(sizeof(struct hf_note_table)<=TRACK_BLOCK*2, "Native note ledger fits one leased page");
static uint16_t hp_lease(void);
static void hp_give(uint16_t page);
static struct hf_note_table *hf_notes(int make){
    if(!hf_ext.note_page){
        if(!make)return 0;
        uint16_t page=hp_lease();
        if(page>=TRACK_POOL)return 0;
        hf_ext.note_page=(uint16_t)(page+1);
        memset(track_pcm[page],0,sizeof(struct hf_note_table));
    }
    return (struct hf_note_table *)track_pcm[hf_ext.note_page-1];
}
static void hf_notes_forget(void){
    if(hf_ext.note_page)hp_give((uint16_t)(hf_ext.note_page-1));
    hf_ext.note_page=0;
}
enum { HF_TAIL_BAD=1, HF_PHASE_BIT=2, HF_WANT=4, HF_OPEN=8, HF_MAP=16, HF_MAP_WAIT=32, HF_GRID=64 };
enum { HF_EXT_HEALTH_BAD=1, HF_EXT_SETTINGS_WAIT=2, HF_EXT_SEEDED=4, HF_EXT_VOWEL_UNKNOWN=8, HF_EXT_ATTACK_UNKNOWN=16, HF_EXT_ARP_PENDING=96 };
static const uint8_t hf_query[]={240,0,32,41,0,96,16,11,247};
#define HF_FORMANT_CRC 0xE5973C87u
#define HF_RINGS_CRC   0x763198EFu
#define HF_303_CRC     0x1441440Du
#define HF_FM_CRC      0xC1AEC46Du

static void hf_say(const char *a,const char *b,const char *c){
    unsigned n=0;
    for(const char *t=a;t && *t && n<sizeof hf_ext.msg-1;t++)hf_ext.msg[n++]=*t;
    for(const char *t=b;t && *t && n<sizeof hf_ext.msg-1;t++)hf_ext.msg[n++]=*t;
    for(const char *t=c;t && *t && n<sizeof hf_ext.msg-1;t++)hf_ext.msg[n++]=*t;
    hf_ext.msg[n]=0;
    direct_status(hf_ext.msg);
}
static int hf_track8_focused(void){
    return hub_focus==7 || (cb_page==CB_SLOT && cb_slot_number==7);
}
static void hf_ask(void){
    if(direct.have_pack){
        if(direct_usb_frame(hf_query,sizeof hf_query)){
            hf_ext.ext&=(uint8_t)~HF_EXT_SETTINGS_WAIT;
            hf_state=HF_CHECKING;hf_asked=(uint16_t)plat_ms();
        }
    }else{
        uint8_t q=73;
        if(direct_send(&q,1,1)){
            hf_ext.ext|=HF_EXT_SETTINGS_WAIT;
            hf_state=HF_CHECKING;hf_asked=(uint16_t)plat_ms();
        }
    }
}
static void hf_leave(void);
static void hf_arp_park(int keep_mode);
static void hf_arp_recall(unsigned mode);
static void hub_formant_forget(void){
    hf_retired_keys|=hf_keys;
    hf_leave();
    hf_arp_park(0);
    hf_state=HF_UNKNOWN;hf_pack=0;hf_flags=0;hf_keys=0;formant_available=0;
    hf_ext.ext=0;hf_ext.owner[0]=0;formant_known=0;hf_notes_forget();
}
/* The reply's bytes past direct.header, as they arrive: 253 bytes in all. */
static void hub_formant_tail(unsigned pos,uint8_t b){
    if(hf_state!=HF_CHECKING && hf_state!=HF_UNVERIFIED)return;
    if(pos==sizeof direct.header){
        hf_flags&=(uint8_t)~(HF_TAIL_BAD|HF_PHASE_BIT);
        hf_ext.ext&=(uint8_t)~HF_EXT_HEALTH_BAD;
        hf_ext.tail_pub=hf_ext.tail_queue=0;
    }
    if(memcmp(direct.header,hf_query,8))return;
    unsigned bad=0;
    if((pos<=146 && (pos-11)%5==0) || (pos>=157 && pos<=247 && (pos-157)%5==0))bad=b>15;
    if(pos==151)hf_ext.tail_pub=b;
    if(pos==152)bad|=b&1;                  /* token */
    if(pos==153)bad|=b==5;                 /* loader */
    if(pos==154)hf_ext.tail_queue=b;
    if(pos==155 || pos==156)bad|=b!=0;     /* busy, excluded */
    if(pos==220 && (b&1))hf_flags|=HF_PHASE_BIT;
    if(pos==221 && !(hf_flags&HF_PHASE_BIT))bad|=b==1 || b==2;   /* the pack phase is loading */
    if(pos>=237 && pos<=241 && (pos==239?(b!=0 && b!=4):b!=(pos==241)))hf_ext.ext|=HF_EXT_HEALTH_BAD;
    if(bad)hf_flags|=HF_TAIL_BAD;
}
static uint32_t hf_word(unsigned at){
    const uint8_t *h=direct.header+at;
    return (uint32_t)h[0]<<28|(uint32_t)h[1]<<21|(uint32_t)h[2]<<14|(uint32_t)h[3]<<7|h[4];
}
static void hf_decode_label(uint32_t w0,uint32_t w1,char *out){
    char raw[9];
    for(unsigned i=0;i<4;i++){raw[i]=(char)((w0>>(8*i))&255u);raw[4+i]=(char)((w1>>(8*i))&255u);}
    raw[8]=0;
    unsigned len=8;
    while(len && !raw[len-1])len--;
    unsigned ok=len>0;
    for(unsigned i=0;ok && i<len;i++){
        unsigned c=(uint8_t)raw[i];
        unsigned alnum=(c>='A' && c<='Z')||(c>='a' && c<='z')||(c>='0' && c<='9');
        ok=i?(alnum||c==' '||c=='.'||c=='_'||c=='-'):alnum;
    }
    if(ok){memcpy(out,raw,len);out[len]=0;}
    else memcpy(out,"published engine",17);
}
static void hf_open(void);
static void hf_decided(void){
    unsigned want=hf_flags&HF_WANT;
    hf_flags&=(uint8_t)~HF_WANT;
    unsigned pending=(hf_ext.ext&HF_EXT_ARP_PENDING)>>5;
    if(pending && (hf_state==HF_FORMANT || hf_state==HF_SAMPLES || hf_state==HF_OWNED))hf_arp_recall(pending);
    if(hf_state==HF_FORMANT){
        if(want)hf_open();
        else if(hf_track8_focused())hf_say("Track 8: ",hf_ext.owner,".");
        return;
    }
    if(!hf_track8_focused())return;
    if(hf_state==HF_OWNED)hf_say("Track 8: ",hf_ext.owner,".");
    else if(hf_state==HF_SAMPLES)direct_status("Track 8: samples only.");
    else if(hf_state==HF_UNVERIFIED)direct_status("Track 8 engine unverified. Try again to check.");
    cb_dirty=1;
}
/* 1 when the frame was the engine status reply. */
static int hub_formant_frame(unsigned n){
    const uint8_t *h=direct.header;
    if(n<11 || memcmp(h,hf_query,8))return 0;
    if(hf_state!=HF_CHECKING && hf_state!=HF_UNVERIFIED)return 1;
    unsigned ok=n==252 && h[8]==69 && h[9]==5 && h[10]<=31 && (h[10]&25)==25 && !(hf_flags&HF_TAIL_BAD);
    for(unsigned at=11;ok && at<112;at+=5)ok=h[at]<=15;
    if(!ok || !direct.have_pack)return 1;
    if(hf_word(11)!=0x31504f45u || (hf_word(16)&255u))return 1;
    uint32_t resident=hf_word(21),res_crc=hf_word(26),candidate=hf_word(31),cand_crc=hf_word(36);
    unsigned pair=resident&255u,kind=(resident>>8)&255u,fault=(resident>>16)&255u;
    if(fault)return 1;
    if(!pair && !kind && !res_crc && !hf_ext.tail_pub && !hf_ext.tail_queue && (candidate&0xffffu)==direct.pack){
        hf_pack=direct.pack;hf_state=HF_SAMPLES;hf_ext.owner[0]=0;formant_available=0;
        hf_decided();
        return 1;
    }
    if(pair==1 && kind && kind==hf_ext.tail_pub && hf_ext.tail_queue==3 && !(hf_ext.ext&HF_EXT_HEALTH_BAD) &&
       res_crc && res_crc==cand_crc && (candidate&255u)==direct.pack && ((candidate>>8)&255u)==kind){
        hf_pack=direct.pack;
        if(res_crc==HF_FORMANT_CRC && kind==6 && hf_word(61)==0x6d726f66u && hf_word(66)==0x746e61u){
            memcpy(hf_ext.owner,"Formant",8);hf_state=HF_FORMANT;formant_available=1;
        }else{
            if(res_crc==HF_FORMANT_CRC && kind==6)memcpy(hf_ext.owner,"Formant",8);
            else if(res_crc==HF_RINGS_CRC && kind==5)memcpy(hf_ext.owner,"Rings",6);
            else if(res_crc==HF_303_CRC && kind==3)memcpy(hf_ext.owner,"303",4);
            else if(res_crc==HF_FM_CRC && kind==1)memcpy(hf_ext.owner,"FM",3);
            else hf_decode_label(hf_word(61),hf_word(66),hf_ext.owner);
            hf_state=HF_OWNED;formant_available=0;
        }
        if(track_kind[5])cb_assign_track(7,0);
        hf_decided();
    }
    return 1;
}
static void hp_formant_retire(void);     /* hub-parts.h */
/* Live controls belong to the applied project, even when the engine remains
   Formant in the same pack. A queued PC invalidates new edits/observations,
   but already sounding notes keep their normal release path until application. */
static void hub_formant_project_edge(int applied){
    hf_ext.ext&=(uint8_t)~(HF_EXT_SEEDED|HF_EXT_ARP_PENDING);
    formant_known=0;
    hf_flags&=(uint8_t)~(HF_WANT|HF_MAP|HF_MAP_WAIT);
    if(!applied)return;
    hf_retired_keys|=hf_keys;
    hf_leave();
    if(hf_state==HF_FORMANT){
        for(unsigned k=0;k<27;k++)if(hf_keys&(1u<<k))hf_live_key(HF_SRC_PANEL+k,panel_sent[k],0);
        hf_keys=0;hf_arp_park(0);
        hp_formant_retire();
    }
    if(cb_formant_view(cb_page)){
        formant_remote_close=1;cb_enter(CB_SYNTH);formant_remote_close=0;
        direct_status("Project changed - tap Track 8");
    }
}
/* Retire before direct_finish_frame replaces the pack and channel map: subsequent AF/A5
   words in the same USB drain must not use the old engine. Do not start another read here. */
static void hub_formant_pack_retire(void){
    hf_ext.ext&=(uint8_t)~HF_EXT_ARP_PENDING;
    if(hf_state<HF_FORMANT)return;   /* an in-flight status still checks the reply's pack */
    hub_formant_project_edge(1);
    hf_state=HF_UNKNOWN;hf_ext.owner[0]=0;formant_available=0;
    hf_ext.ext&=(uint8_t)~HF_EXT_SETTINGS_WAIT;
}
/* Asked once Buddy Grid speaks (its first AF word), and again after a pack change, so the
   answer is in before Track 8 is tapped. A Rhythm that does not answer stays unverified. */
static void hf_drain_off(void);
static void hub_formant_poll(void){
    hf_drain_off();  /* same link, even if ownership or channel has since changed */
    if(hf_state>=HF_FORMANT && direct.have_pack && direct.pack!=hf_pack)hub_formant_pack_retire();
    if(hf_state==HF_CHECKING && (hf_ext.ext&HF_EXT_SETTINGS_WAIT) && direct.have_pack){
        if(direct_usb_frame(hf_query,sizeof hf_query)){
            hf_ext.ext&=(uint8_t)~HF_EXT_SETTINGS_WAIT;
            hf_asked=(uint16_t)plat_ms();
        }
    }
    if(hf_state==HF_CHECKING && (uint16_t)((uint16_t)plat_ms()-hf_asked)>400u){
        hf_ext.ext&=(uint8_t)~HF_EXT_SETTINGS_WAIT;
        hf_state=HF_UNVERIFIED;hf_pack=direct.pack;hf_ext.owner[0]=0;formant_available=0;
        hf_decided();
    }
    if(hf_state==HF_UNKNOWN && (hf_flags&HF_GRID) && direct.job==DR_IDLE && !direct.quiet && !direct.wanted && !direct.kit_pending)hf_ask();
    if((hf_flags&HF_MAP_WAIT) && direct.known_project && !direct.parts_parked && direct.job==DR_IDLE && !direct.quiet){
        hf_flags=(uint8_t)((hf_flags&~HF_MAP_WAIT)|HF_MAP);
        if(direct.have_map)hub_formant_mapped();else direct_begin(DR_SETTINGS);
    }
}
static int hub_track8_is_formant(void){return hf_state==HF_FORMANT;}
static int hub_track8_samples(void){return hf_state==HF_SAMPLES;}
static void hub_formant_open(void){hf_open();}
static void hub_track8_focus_status(void){
    if(hf_state==HF_OWNED)hf_say("Track 8: ",hf_ext.owner,".");
    else if(hf_state==HF_CHECKING)direct_status("Checking Track 8 engine.");
    else if(hf_state==HF_UNVERIFIED || hf_state==HF_UNKNOWN)direct_status("Track 8 engine unverified. Try again to check.");
}
/* 1 when assigning KIND on SLOT must be refused because of Track 8 ownership or verification. */
static int hub_track8_guard(unsigned slot,unsigned kind){
    if(slot!=7){
        if(kind==8){direct_status("Formant needs one free assignment.");return 1;}
        return 0;
    }
    if(hf_state==HF_SAMPLES)return 0;
    if(hf_state==HF_FORMANT){
        if(kind==8)return 0;
        hf_say("Track 8 is reserved for ","Formant",".");
        return 1;
    }
    if(hf_state==HF_OWNED){
        hf_say("Track 8 is reserved for ",hf_ext.owner,"; no hub controls.");
        return 1;
    }
    if(hf_state==HF_UNVERIFIED || hf_state==HF_UNKNOWN){
        direct_status("Track 8 engine unverified. Try again to check.");
        hf_ask();
    }else{
        direct_status("Checking Track 8 engine.");
    }
    return 1;
}
/* The Rhythm's Formant engine owns Track 8 and no FM-1 engine is assigned to it (rack slot 7):
   Track 8's part (hub-parts.h) then plays Formant on Track 8's channel. */
static int hub_formant_route(void){return hf_state==HF_FORMANT && !track_kind[5];}
static int hub_formant_owns(void){return !direct.parts_parked && hub_formant_route();}
static unsigned hf_channel(void){return direct.channels[7];}
static int hf_unique_channel(void){
    unsigned ch=hf_channel();
    if(ch>=15)return 0;
    for(unsigned i=0;i<7;i++)if(direct.channels[i]==ch)return 0;
    return 1;
}
/* Never aim a new native edit or attack at the project channel or at
   multiple tracks. Exact note-offs below deliberately keep their old route. */
static int hf_target(void){
    if(!direct.connected || hf_channel()>=15){direct_status("Track 8 MIDI unavailable");return 0;}
    if(!hf_unique_channel()){direct_status("Channel shared by tracks");return 0;}
    return 1;
}
/* Commit the display's relative-knob baseline only when this packet queues.
   A refused detent must not become a delayed write to a different project. */
static int hf_cc(unsigned cc,unsigned value){
    unsigned ch=hf_channel();
    if(!hf_target())return 0;
    if(!plat_midi_out_room(TO_USB)){direct_status("USB busy - try again");return 0;}
    plat_midi_send(0x0bu|((0xb0u|ch)<<8)|(cc<<16)|(value<<24),TO_USB);
    return 1;
}
/* MIDI note-off is cleanup, not a new musical edit: preserve the channel and
   pitch of every actually queued attack until its originating source releases.
   A congested source may miss an attack, but cannot cut another source's note
   or strand an existing one. Nothing from this queue crosses a USB link reset. */
static void hf_drain_off(void){
    struct hf_note_table *t=hf_notes(0);
    if(!direct.connected || !t || !t->pending)return;
    for(unsigned i=0;i<HN_SRC_COUNT && t->pending;i++){
        unsigned route=t->notes[i].route;
        if(!(route&128u))continue;
        if(!plat_midi_out_room(TO_USB))return;
        const unsigned ch=(route&127u)-1u;
        plat_midi_send(8u|((0x80u|ch)<<8)|((unsigned)t->notes[i].pitch<<16),TO_USB);
        t->notes[i].route=0;t->pending--;t->used--;
    }
    if(!t->used)hf_notes_forget();
}
/* Formant has one MIDI gate per channel/pitch. Keep the individual
   accepted source entries, but only the final owner needs a wire release.
   A pending-off entry is not an owner; it must drain before a new attack. */
static int hf_source(unsigned source){return source<HF_SRC_COUNT || source==HN_FORMANT_ARP;}
static int hf_peer(const struct hf_note_table *t,unsigned source,unsigned route,unsigned pitch){
    if(!route || (route&128u))return 0;
    for(unsigned i=0;i<HF_SRC_COUNT;i++)
        if(i!=source && t->notes[i].route==route && t->notes[i].pitch==pitch)return 1;
    return source!=HN_FORMANT_ARP && t->notes[HN_FORMANT_ARP].route==route &&
           t->notes[HN_FORMANT_ARP].pitch==pitch;
}
static int hf_drop_shared(struct hf_note_table *t,unsigned source){
    if(!t || !hf_source(source) || !hf_peer(t,source,t->notes[source].route,t->notes[source].pitch))return 0;
    t->notes[source].route=0;t->used--;return 1;
}
/* A failed blanket panic can still retire the exact notes we accepted. Do
   not defer an all-channel CC: new native notes may start before room returns. */
static void hf_panic_release(void){
    struct hf_note_table *t=hf_notes(0);
    if(!t)return;
    for(unsigned i=0;i<HN_SRC_COUNT;i++){
        unsigned route=t->notes[i].route;
        if(route && !(route&128u)){
            if(hf_drop_shared(t,i))continue;  /* one pending off for a shared Formant gate */
            t->notes[i].route=(uint8_t)(route|128u);t->pending++;
        }
    }
    hf_drain_off();
}
/* Shared native ledger: each accepted pad or per-part voice remembers
   its exact original channel, even if native settings change during its gate. */
static void hn_note(unsigned source,unsigned ch,unsigned pitch,unsigned velocity){
    if(!direct.connected || source>=HN_SRC_COUNT)return;
    if(!velocity){
        struct hf_note_table *t=hf_notes(0);
        if(!t)return;
        const unsigned route=t->notes[source].route;
        if(route && !(route&128u)){
            t->notes[source].route=(uint8_t)(route|128u);t->pending++;
        }
        hf_drain_off();
        return;
    }
    hf_drain_off();
    if(ch>=15 || pitch>127 || !plat_midi_out_room(TO_USB))return;
    struct hf_note_table *t=hf_notes(1);
    if(!t){direct_status("Track RAM full");return;}
    if(t->pending || t->notes[source].route)return;
    plat_midi_send(9u|((0x90u|ch)<<8)|(pitch<<16)|(velocity<<24),TO_USB);
    t->notes[source].route=(uint8_t)(ch+1);t->notes[source].pitch=(uint8_t)pitch;t->used++;
}
static void hf_note(unsigned source,unsigned pitch,unsigned velocity){
    if(!hf_source(source))return;
    if(!velocity){
        if(hf_drop_shared(hf_notes(0),source))return;
        hn_note(source,hf_channel(),pitch,0);return;
    }
    if(!direct.known_project || direct.parts_parked ||
       ((source<HF_SRC_PART || source==HN_FORMANT_ARP) && !(hf_ext.ext&HF_EXT_SEEDED)) || !hf_target())return;
    hf_drain_off();
    /* The second source shares an already queued attack, not a new one.
       Keep the same admission checks as hn_note: a dropped note or an
       unresolved older release never becomes a latent owner. */
    struct hf_note_table *t=hf_notes(0);
    unsigned ch=hf_channel();
    if(t && !t->pending && !t->notes[source].route && pitch<=127 &&
       plat_midi_out_room(TO_USB) && hf_peer(t,source,ch+1u,pitch)){
        t->notes[source].route=(uint8_t)(ch+1u);t->notes[source].pitch=(uint8_t)pitch;t->used++;
        return;
    }
    hn_note(source,ch,pitch,velocity);
}
/* The shared live arp is one additional leased native source, independent
   of the recorded part's six gates. A refused tick is never queued late. */
static int hub_formant_arp_output(unsigned pitch,unsigned velocity){
    if(!direct.connected)return 0;   /* the existing laptop route */
    if(!velocity || (hub_formant_owns() && (hf_flags&HF_OPEN)))
        hf_note(HN_FORMANT_ARP,pitch,velocity);
    return 1;                       /* never fall through to bridge on host */
}
static void hf_arp_park(int keep_mode){
    struct synth_arp_lane *l=&synth_arps[6];
    if(l->kind!=8)return;
    unsigned mode=keep_mode?l->mode:0;
    hf_note(HN_FORMANT_ARP,0,0);
    memset(l,0,sizeof *l);
    if(mode){l->slot=7;l->kind=8;l->mode=(uint8_t)mode;}
}
static void hf_live_key(unsigned source,unsigned pitch,unsigned velocity){
    if(!synth_arp_mode(7,8)){hf_note(source,pitch,velocity);return;}
    if(!direct.connected)return;    /* lost endpoint: the lane is retired separately */
    if(velocity && (!hub_formant_owns() || !direct.known_project ||
       !(hf_ext.ext&HF_EXT_SEEDED) || !hf_target()))return;
    /* At an extreme octave the split keys can clamp onto the same pitch.
       Lifting one must not drop a pitch another pad in that hand still holds. */
    if(!velocity && source>=HF_SRC_PAD && source<HF_SRC_PART)
        for(unsigned k=0;k<25;k++)if(HF_SRC_PAD+k!=source && (hub_pads&(1u<<k)) &&
                                      hub_pitch(k,hub_pads_at)==pitch)return;
    synth_arp_key(7,8,pitch,velocity,source>=HF_SRC_PAD);
}
static unsigned hn_drum_id(unsigned slot,unsigned source){
    if(source>=HF_SRC_PAD && source<HF_SRC_PART)return HN_DRUM_PAD+source-HF_SRC_PAD;
    if(source>=HF_SRC_PART && source<HF_SRC_COUNT && slot>=2 && slot<=7)
        return HN_DRUM_PART+6*(slot-2)+source-HF_SRC_PART;
    return HN_SRC_COUNT;
}
static int hub_drum_release(unsigned slot,unsigned source){
    unsigned id=hn_drum_id(slot,source);
    struct hf_note_table *t=hf_notes(0);
    /* A pending older off is already handled by the poll. Don't swallow
       a later local-engine release merely because its previous kit off is pending. */
    if(!t || id>=HN_SRC_COUNT || !t->notes[id].route || (t->notes[id].route&128u))return 0;
    hn_note(id,0,60,0);return 1;
}
static void hub_drum(unsigned slot,unsigned pitch,unsigned velocity,unsigned source){
    unsigned id=hn_drum_id(slot,source);
    if(id>=HN_SRC_COUNT || !velocity)return;
    unsigned row=(pitch-29u)%8u,ch=direct.channels[row];
    if(!direct.connected || !direct.have_pack || direct.parts_parked || ch>=15){
        direct_status("Check track MIDI channel");return;
    }
    for(unsigned i=0;i<8;i++)if(i!=row && direct.channels[i]==ch){
        direct_status("Channel shared by tracks");return;
    }
    hn_note(id,ch,60,velocity);
}
static void hf_pad_note(unsigned k,unsigned velocity){
    unsigned pitch=hub_pitch(k,hub_pads_at),source=HF_SRC_PAD+k;
    hf_live_key(source,pitch,velocity);
    hp_key(7,pitch,velocity,source);
}
/* A MIDI-map change must not migrate an old held arp chord to a new
   native channel. Its exact accepted off still uses the old ledger route. */
static void hub_formant_arp_channel_edge(void){
    if(!synth_arp_mode(7,8))return;
    hf_retired_keys|=hf_keys;hf_keys=0;
    for(unsigned k=0;k<25;k++)if(hub_pads&(1u<<k))hf_pad_note(k,0);
    hub_pads=0;hf_arp_park(1);
}
/* Retire both hands without converting held dry notes into a recalled chord.
   A recall while another track is focused must not release that track's pads. */
static void hf_arp_retire_live(void){
    hf_retired_keys|=hf_keys;
    for(unsigned k=0;k<27;k++)if(hf_keys&(1u<<k))hf_live_key(HF_SRC_PANEL+k,panel_sent[k],0);
    hf_keys=0;
    if(hf_flags&HF_OPEN){
        for(unsigned k=0;k<25;k++)if(hub_pads&(1u<<k))hf_pad_note(k,0);
        hub_pads=0;
    }
    hf_arp_park(0);
}
static int hf_arp_owner(void){
    return direct.connected && direct.have_pack && direct.known_project &&
           hf_pack==direct.pack && hub_formant_owns();
}
/* A parts read can finish before the async owner reply. Only the applied
   project's confirmed Formant gets an empty lane; never arm a held chord.
   Two spare bits retain a nonzero pending order until ownership resolves. */
static void hf_arp_recall(unsigned mode){
    hf_ext.ext&=(uint8_t)~HF_EXT_ARP_PENDING;
    if(!direct.connected || !direct.have_pack || !direct.known_project ||
       direct.parts_parked || mode>3)return;
    if(hf_arp_owner()){
        hf_arp_retire_live();
        if(mode){
            struct synth_arp_lane *l=&synth_arps[6];
            synth_arp_reset(l);l->slot=7;l->kind=8;l->mode=(uint8_t)mode;
        }
        cb_dirty=1;
    }else if(hf_state==HF_UNKNOWN || hf_state==HF_CHECKING || hf_state==HF_UNVERIFIED)
        hf_ext.ext|=(uint8_t)(mode<<5);
}
static int hpf_busy(void);
static int hpf_recall_reading(void);
static void hpf_cancel_deferred_recall(void);
static int hf_arp_set(unsigned mode){
    if(!hf_arp_owner() || !(hf_ext.ext&HF_EXT_SEEDED) || !hf_target() || mode>3)return 0;
    if(hpf_busy() || hpf_recall_reading()){direct_status("Rhythm busy - try again");return 0;}
    if(mode==synth_arp_mode(7,8))return 1;
    hpf_cancel_deferred_recall();
    hf_arp_retire_live();
    cb_dirty=1;return synth_arp_set(7,8,mode);
}
static void hf_leave(void){
    if(!(hf_flags&HF_OPEN))return;
    hf_flags&=(uint8_t)~HF_OPEN;
    for(unsigned k=0;k<25;k++)if(hub_pads&(1u<<k))hf_pad_note(k,0);
    hub_pads=0;
    if(synth_arp_mode(7,8)){
        hf_retired_keys|=hf_keys;hf_keys=0;hf_arp_park(1);
    }
}
/* Seed exactly once per confirmed project, not per visit to its Formant page.
   Native CC on the same verified project may update the seed while away. */
static int hf_seed(void){
    if(!direct.known_project || !direct.have_map || direct.parts_parked)return 0;
    if(!(hf_ext.ext&HF_EXT_SEEDED)){
        formant_preset=direct.slot[7]<16?direct.slot[7]:127;
        formant_morph=direct.tune8;formant_attack=direct.start[7];formant_saved=!direct_sample_unknown(7);
        formant_known=0;hf_ext.ext&=(uint8_t)~(HF_EXT_VOWEL_UNKNOWN|HF_EXT_ATTACK_UNKNOWN);hf_ext.ext|=HF_EXT_SEEDED;
    }
    return 1;
}
static void hf_show(void){
    if(!hf_seed())return;
    hub_release();hub_focus=0;
    /* The Note grid then edits Track 8's part, and leaving its roll comes back here
       (cb_formant_view: slot 7, kind 8, as over the bridge). */
    if(hub_formant_owns()){hub_focus=7;cb_slot_number=7;cb_slot_kind=8;}
    formant_available=1;
    hf_flags|=HF_OPEN;
    if(cb_page!=CB_FORMANT)cb_enter(CB_FORMANT);
    cb_dirty=1;
}
/* The project read for hf_show has finished: 1 when it was ours. */
static int hub_formant_mapped(void){
    if(!(hf_flags&HF_MAP))return 0;
    hf_flags&=(uint8_t)~HF_MAP;
    direct_end();direct_status("Formant: Track 8");
    if(hf_state==HF_FORMANT)hf_show();
    return 1;
}
static void hf_open(void){
    if(direct.parts_parked || !direct.known_project){direct_status("Project unknown - parts parked");return;}
    if(direct.have_map){hf_show();return;}
    hf_flags|=HF_MAP_WAIT;direct_status("Reading Rhythm project");   /* hub_formant_poll starts it */
}
/* The FM-1's Formant knobs and SEL (formant_control), on the hub: 1 when handled here. */
static int hub_formant_control(unsigned control,int delta){
    if(direct.connected && direct.parts_parked && control!=3)return 1;
    if(!(hf_flags&HF_OPEN) || !direct.connected)return 0;
    if(control==3){hf_leave();return 1;}
    if(!(hf_ext.ext&HF_EXT_SEEDED) || !direct.known_project || !direct.have_map){
        direct_status("Reading Rhythm project");return 1;
    }
    if(!hf_target())return 1;
    if((control==1 && (hf_ext.ext&HF_EXT_VOWEL_UNKNOWN)) ||
       (control==2 && (hf_ext.ext&HF_EXT_ATTACK_UNKNOWN))){
        direct_status(control==1?"Formant: move Vowel on Track 8":"Formant: move Attack on Track 8");return 1;
    }
    if(control<3){
        static const uint8_t cc[]={8,21,22};
        uint8_t *field=control==0?&formant_preset:control==1?&formant_morph:&formant_attack;
        unsigned value=control==0 && *field==127?0u:(unsigned)cb_bound((int)*field+delta,control?127:15);
        if(value==*field || !hf_cc(cc[control],value))return 1;
        *field=(uint8_t)value;formant_saved=0;cb_dirty=1;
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
    if(value!=formant_extra[i] && hf_cc(23+i,value)){formant_extra[i]=(uint8_t)value;cb_dirty=1;}
    return 1;
}
/* Track 8's own CCs from the Rhythm (its knobs): the page follows them. */
static void hub_formant_cc(unsigned status,unsigned cc,unsigned v){
    if(hf_state!=HF_FORMANT || status!=(0xb0u|hf_channel()) || v>127 ||
       (cc!=8 && (cc<21 || cc>28)) || !hf_seed())return;
    if(hf_channel()>=15)return;
    if(!hf_unique_channel()){
        /* The value might belong to another native track. Preserve last
           confirmed base values but do not edit them from a stale baseline. */
        if(cc==8)formant_preset=127;
        else if(cc==21)hf_ext.ext|=HF_EXT_VOWEL_UNKNOWN;
        else if(cc==22)hf_ext.ext|=HF_EXT_ATTACK_UNKNOWN;
        else if(cc>=23 && cc<=28)formant_known&=(uint8_t)~(1u<<(cc-23));
        formant_saved=0;direct_status("Shared channel - Formant unknown");
    }
    else if(cc==8){formant_preset=v<16?(uint8_t)v:127;formant_saved=0;}
    else if(cc==21){formant_morph=(uint8_t)v;hf_ext.ext&=(uint8_t)~HF_EXT_VOWEL_UNKNOWN;}
    else if(cc==22){formant_attack=(uint8_t)v;hf_ext.ext&=(uint8_t)~HF_EXT_ATTACK_UNKNOWN;}
    else if(cc>=23 && cc<=28){formant_extra[cc-23]=(uint8_t)v;formant_known|=(uint8_t)(1u<<(cc-23));}
    else return;
    if(cb_page==CB_FORMANT)cb_dirty=1;
}
/* A Buddy Grid word for Track 8's Formant or ownership guard; 1 when handled here. */
static int hub_formant_event(unsigned status,unsigned key,unsigned v){
    if(status!=0xaf && status!=0xa5)return 0;
    if(status==0xaf)hf_flags|=HF_GRID;
    if(status==0xaf && key==119 && v>=1 && v<=15){
        if(v!=15){
            if(hf_flags&HF_OPEN){hf_leave();if(cb_page==CB_FORMANT){formant_remote_close=1;cb_enter(CB_SYNTH);formant_remote_close=0;}}
            hf_flags&=(uint8_t)~(HF_WANT|HF_MAP|HF_MAP_WAIT);
            return 0;
        }
        if(hf_state==HF_FORMANT){hf_open();return 1;}
        if(hf_state==HF_UNKNOWN || hf_state==HF_UNVERIFIED){hf_flags|=HF_WANT;hf_ask();}
        else if(hf_state==HF_CHECKING)hf_flags|=HF_WANT;
        return 0;
    }
    if(status==0xaf && key==108 && (v>>2)==7){
        unsigned action=v&3;
        if(hf_state==HF_SAMPLES)return 0;
        if(hf_state==HF_FORMANT){
            if((hf_flags&HF_OPEN) || hf_track8_focused()){
                if(action==3){hf_leave();cb_focus_slot(7,0);cb_slot_kind=8;hub_focus=7;cb_dirty=1;}
                else if(cb_page==CB_SLOT && cb_slot_number==7){
                    if(action<2){cb_slot_kind=8;cb_dirty=1;}
                    else hf_open();
                }
            }
            return 1;
        }
        if(hf_track8_focused() && action==3)hub_track8_guard(7,0);
        return 1;
    }
    if(!(hf_flags&HF_OPEN))return 0;
    if(status==0xa5){
        if(key==127){if(v==63 || v==65){hf_leave();hf_flags|=HF_OPEN;cb_keyboard_octave((int)cb_octave+(v==65?1:-1));}}
        else if(key>=24 && key<=48){
            unsigned k=key-24,bit=1u<<k;
            if(v && !(hub_pads&bit)){
                if(!hub_pads)hub_pads_at=(uint8_t)cb_octave;
                hub_pads|=bit;hf_pad_note(k,v);
            }else if(!v && (hub_pads&bit)){hub_pads&=~bit;hf_pad_note(k,0);}
        }
        return 1;
    }
    if(mixer_open==CB_OVERLAY_MIXER || v<1 || v>127)return 0;
    if(key==96 || key==80)return hub_formant_control(1,(int)v-64);
    if(key==111 || key==81)return hub_formant_control(2,(int)v-64);
    if(key>=82 && key<=87)return hub_formant_control(4+key-82,(int)v-64);
    return 0;
}
