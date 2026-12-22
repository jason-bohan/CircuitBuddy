/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Grid's FM-1 engines on the hub: the FM-1 hosts the Rhythm (a powered hub or a
   direct cable) and no laptop bridge runs, so the FM-1 answers what web/engine-slots.js
   answers over the bridge (docs/LAPTOP_FREE.md, tests/firmware/test_hub_engines.py):
   - AF 119 10..15, a number 3-8 tapped in Sample: that rack slot in front, its engine
     page, or Choose engine while it has none. AF 119 9 (number 2): the WTS page.
   - AF 108 slot*4+action, a number held: 3 opens Choose engine, 0/1 step it, 2 picks.
     On the FM-1, SELECT steps and SEL picks. Drum Kit and Formant need the bridge.
   - A5 24..48 vel (the slot keyboard) and A5 127 63/65 (Up/Down): the slot's engine
     plays live, two octaves below the FM-1's keys, as the bridge plays it.
   Track 2's keyboard plays its WTS (slot 1) the same way, or its Bass once that is chosen.
   - AF 108 7, Track 2 held: the FM-1's Track 2 picker (WTS or Bass). SEL switches on the FM-1
     at once (app.c t2_pick_input); over the bridge it waits for the bridge's result.
   Recorded parts for Tracks 3-8 are in hub-parts.h. Not here: a recorded Track 2 Bass phrase
   and saving the rack with the project. */
static uint8_t hub_focus;     /* rack slot in front in Buddy Grid: 1 Track 2's WTS, 2..7, 0 none */
static uint32_t hub_pads;     /* slot keyboard keys held, bit = key 0..24 */
static uint8_t hub_pads_at;   /* the FM-1 octave they sounded at */
static const char *const hub_ready[8]={"","","Engine: WTS","Engine: Resample","Engine: Bass",
                                       "Engine: Chord","Engine: FM","Engine: Organ"};

static void hub_note(unsigned slot,unsigned pitch,unsigned velocity){
    unsigned kind=slot==1?2u:track_kind[slot-2];
    if(slot==1 && track_two_bass_armed)bass_note(BASS_TRACK_TWO_SLOT,pitch,velocity,TRACK_TWO_BASS_OWNER);
    else if(kind==4)bass_note(slot-2,pitch,velocity,2);
    else if(kind==3){if(velocity)track_trigger(slot-2,pitch,velocity);}
    else if(kind)synth_arp_key(slot,kind,pitch,velocity,1);
}
static unsigned hub_pitch(unsigned key,unsigned octave){
    return 29u+(unsigned)cb_bound(12*((int)octave-2)+(int)key,103-29);
}
static void hub_release(void){
    for(unsigned k=0;k<25;k++)if((hub_pads&(1u<<k)) && hub_focus)hub_note(hub_focus,hub_pitch(k,hub_pads_at),0);
    hub_pads=0;
}
static void hub_reset(void){hub_release();hub_focus=0;}
/* Choose engine on the hub offers what the FM-1 plays alone: WTS to Organ. */
static void hub_step(int sel){cb_slot_kind=2+cb_bound((int)cb_slot_kind-2+sel,5);}
static void hub_choose(void){
    unsigned slot=cb_slot_number,kind=cb_slot_kind;
    if(slot<2 || slot>7 || kind<2 || kind>7)return;
    hub_release();
    cb_assign_track(slot,kind);
    hub_focus=(uint8_t)slot;
    cb_focus_slot(slot,kind);
    direct_status(hub_ready[kind]);
}
/* Track 2 held: the FM-1's picker, with no bridge token (SEL then switches on the FM-1). */
static void hub_t2_open(void){
    if(t2_pick_phase || !t2_pick_focus() || cb_track_fx || mixer_open || cb_arp_is_open() || vz_is_open())return;
    hub_release();track_two_capture_cancel();
    t2_pick_session=plat_usb_session();
    memset(t2_pick_token,0,sizeof t2_pick_token);
    t2_pick_choice=track_two_bass_armed;t2_pick_phase=T2_PICK_READY;cb_dirty=1;
}
static void hub_open(unsigned slot){
    unsigned kind=track_kind[slot-2];
    cb_focus_slot(slot,0);       /* Choose engine, on the slot's engine while it has one */
    cb_slot_kind=kind>=2 && kind<=7?kind:2;
    cb_dirty=1;
}
static int hub_formant_event(unsigned status,unsigned key,unsigned v);
static int hp_event(unsigned status,unsigned key,unsigned v);   /* hub-parts.h: the Note grid on Tracks 3-8 */
/* A Buddy Grid word that the bridge would answer; 1 when it is handled here. */
static int hub_event(unsigned status,unsigned key,unsigned v){
    if(hp_event(status,key,v))return 1;
    if(hub_formant_event(status,key,v))return status==0xaf && key==119?0:1;   /* Formant on Track 8 */
    if(status==0xaf && key==119 && v>=9 && v<=15){
        unsigned slot=v==9?1:v-8;
        if(slot!=hub_focus)hub_release();
        hub_focus=(uint8_t)slot;
        if(slot==1){
            if(cb_slot_number!=1 || cb_slot_kind!=2 || cb_page!=CB_SYNTH){
                t2_pick_close();cb_track_fx=0;wts_focus=0;cb_select_take(TRACK_LOCAL);
                cb_slot_number=1;cb_slot_kind=2;cb_enter(CB_SYNTH);
            }
        }else if(track_kind[slot-2]>=2 && track_kind[slot-2]<=7)cb_focus_slot(slot,track_kind[slot-2]);
        else hub_open(slot);
        return 0;                /* the dock's own row handling still sees it */
    }
    if(status==0xaf && key==108){
        unsigned slot=v>>2,action=v&3;
        if(slot==1){if(action==3 && hub_focus==1)hub_t2_open();return 1;}
        if(slot<2 || slot>7 || slot!=hub_focus)return 1;
        if(action==3)hub_open(slot);
        else if(cb_page==CB_SLOT && cb_slot_number==slot){
            if(action<2){hub_step(action?1:-1);cb_dirty=1;}
            else hub_choose();
        }
        return 1;
    }
    if(status==0xa5 && (hub_focus==1 || (hub_focus>=2 && track_kind[hub_focus-2]>=2 && track_kind[hub_focus-2]<=7))){
        if(key==127){
            if(v==63 || v==65){hub_release();cb_keyboard_octave((int)cb_octave+(v==65?1:-1));}
        }else if(key>=24 && key<=48){
            unsigned k=key-24,bit=1u<<k;
            if(v && !(hub_pads&bit)){
                if(!hub_pads)hub_pads_at=(uint8_t)cb_octave;
                hub_pads|=bit;hub_note(hub_focus,hub_pitch(k,hub_pads_at),v);
            }else if(!v && (hub_pads&bit)){
                hub_pads&=~bit;hub_note(hub_focus,hub_pitch(k,hub_pads_at),0);
            }
        }
        return 1;
    }
    return 0;
}
