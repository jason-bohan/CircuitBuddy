/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Grid's FM-1 engines on the hub: the FM-1 hosts the Rhythm (a powered hub or a
   direct cable) and no laptop bridge runs, so the FM-1 answers what web/engine-slots.js
   answers over the bridge (docs/LAPTOP_FREE.md, tests/firmware/test_hub_engines.py):
   - AF 119 10..15, a number 3-8 tapped in Sample: that rack slot in front, its engine
     page, or Choose engine while it has none. AF 119 9 (number 2): the WTS page.
   - AF 108 slot*4+action, a number held: 3 opens Choose engine, 0/1 step it, 2 picks.
     On the FM-1, SELECT steps and SEL picks. A confirmed hosted Formant on physical
     Track 8 opens its own page (hub-formant.h); other logical Formant assignments need the bridge.
   - Drum Kit (kind 1, one step below WTS) plays the Rhythm's own eight drum tracks, as the
     bridge's drum slot does without a Buddy kit: key k plays track (k-29)%8, note 60 on that
     track's channel. The FM-1 shows the pack's kit page. A Buddy kit (16 sounds rendered on
     the FM-1, kit locks) still needs the bridge.
   - A5 24..48 vel (the slot keyboard) and A5 127 63/65 (Up/Down): the slot's engine
     plays live, two octaves below the FM-1's keys, as the bridge plays it.
   Track 2's keyboard plays its WTS (slot 1) the same way, or its Bass once that is chosen.
   - AF 108 7, Track 2 held: the FM-1's Track 2 picker (WTS or Bass). SEL switches on the FM-1
     at once (app.c t2_pick_input); over the bridge it waits for the bridge's result.
   Recorded parts for Tracks 2-8 are in hub-parts.h; Track 2 Bass keeps its own take.
   The rack saves with the project's parts file (hub-parts-file.h, flags bit 3). */
static uint8_t hub_focus;     /* rack slot in front in Buddy Grid: 1 Track 2's WTS, 2..7, 0 none */
static uint32_t hub_pads;     /* slot keyboard keys held, bit = key 0..24 */
static uint8_t hub_pads_at;   /* the FM-1 octave they sounded at */
static const char *const hub_ready[8]={"","Engine: Drum Kit","Engine: WTS","Engine: Resample","Engine: Bass",
                                       "Engine: Chord","Engine: FM","Engine: Organ"};

/* The bridge's drum slot (engine-slots.js kit.drumNote): the Rhythm plays its own track. */
static void hub_drum(unsigned slot,unsigned pitch,unsigned velocity,unsigned source);
static int hub_drum_release(unsigned slot,unsigned source);
/* The hub's kit page for a Drum Kit slot: the dock's read-only view of the pack's kit. */
static void hub_kit_view(void){
    if(!cb_direct_kit || cb_page!=CB_KIT){direct.kit_ready=0;cb_direct_kit=1;cb_enter(CB_KIT);}
    if(direct.known_project && !direct.kit_ready && !direct.kit_loading && !direct.kit_pending && !direct_writing()){
        if(direct.job!=DR_IDLE && !hpf_busy()){hpf_job_cut();direct_end();direct.quiet=plat_ms()+250;}
        direct.kit_pending=1;
    }
    cb_kit_dirty=1;cb_dirty=1;
}
static int hub_kind(unsigned slot){return !direct.parts_parked && slot>=2 && slot<=7 && track_kind[slot-2]>=1 && track_kind[slot-2]<=7;}
static int hub_formant_owns(void);                            /* hub-formant.h */
static int hub_formant_route(void);
/* Formant release ownership follows the originating key or part voice, not a shared pitch. */
enum { HF_SRC_PANEL=0, HF_SRC_PAD=27, HF_SRC_PART=52, HF_SRC_COUNT=58,
       HN_DRUM_PAD=HF_SRC_COUNT,HN_DRUM_PART=HN_DRUM_PAD+25,
       HN_FORMANT_ARP=HN_DRUM_PART+6*6,HN_SRC_COUNT=HN_FORMANT_ARP+1 }; /* six distinct kit-part voice sets */
static void hf_note(unsigned source,unsigned pitch,unsigned velocity);
static void hf_live_key(unsigned source,unsigned pitch,unsigned velocity);
/* Local synth parts use the same independent sequencer gates as bridge notes.
   The Rhythm keyboard is a live hand, never the sequencer's owner. */
static int hub_local_synth(unsigned slot){
    if(slot==1)return 1;
    unsigned kind=track_kind[slot-2];
    return kind==2 || (kind>=4 && kind<=7);
}
static void hub_note_scan(unsigned slot,unsigned pitch,unsigned velocity,unsigned scan,unsigned source){
    if(!velocity && hub_drum_release(slot,source))return; /* an old kit voice may outlive its engine assignment */
    unsigned kind=slot==1?2u:track_kind[slot-2],part=source>=HF_SRC_PART;
    if(slot==7 && !kind){
        if(hub_formant_owns() || (!velocity && direct.parts_parked==PARTS_QUEUED && hub_formant_route())){
            if(part)hf_note(source,pitch,velocity);else hf_live_key(source,pitch,velocity);
        }
    }   /* the Rhythm's Formant on Track 8 */
    else if(slot!=1 && kind==1)hub_drum(slot,pitch,velocity,source);
    else if(slot==1 && track_two_bass_armed)bass_note(BASS_TRACK_TWO_SLOT,pitch,velocity,part?TRACK_TWO_BASS_OWNER:4);
    else if(kind==4)bass_note(slot-2,pitch,velocity,part?2:4);
    else if(kind==3){if(velocity && !(track_capture && track_focus==slot-2))track_trigger(slot-2,pitch,velocity);}
    else if(kind && pitch>=29 && pitch<=103){
        if(kind==2 && velocity)wts_hit_scan[slot-1][pitch-29]=(uint8_t)scan;
        if(!part)synth_arp_key(slot,kind,pitch,velocity,1);
        else if(kind==2){
            unsigned p=pitch-29;
            if(slot==1)cb_seq_velocity[p]=(uint8_t)velocity;
            else{
                track_wts[slot-2].voices[p].velocity=(uint8_t)velocity;
                if(velocity)cb_slot_voices[p]|=1u<<slot;else cb_slot_voices[p]&=~(1u<<slot);
            }
        }else if(kind==5)chord_note(slot-2,pitch,velocity,2);
        else if(kind==6)fm_note(slot-2,pitch,velocity,2);
        else if(kind==7)organ_key(slot-2,pitch,velocity,2);
    }
}
static void hub_note(unsigned slot,unsigned pitch,unsigned velocity,unsigned source){hub_note_scan(slot,pitch,velocity,0,source);}
static unsigned hub_pitch(unsigned key,unsigned octave){
    return 29u+(unsigned)cb_bound(12*((int)octave-2)+(int)key,103-29);
}
static void hub_pad_note(unsigned slot,unsigned k,unsigned velocity){
    unsigned pitch=hub_pitch(k,hub_pads_at),source=HF_SRC_PAD+k;
    hub_note(slot,pitch,velocity,source);
    hp_key(slot,pitch,velocity,source);
}
static void hub_release(void){
    for(unsigned k=0;k<25;k++)if((hub_pads&(1u<<k)) && hub_focus)hub_pad_note(hub_focus,k,0);
    hub_pads=0;
}
static void hp_drop_focus(void);
static void hub_reset(void){hub_release();hub_focus=0;hp_drop_focus();}
static int hub_track8_is_formant(void);
static int hub_track8_guard(unsigned slot,unsigned kind);
static void hub_formant_open(void);
static void hub_track8_focus_status(void);
/* Choose engine on the hub offers what the FM-1 plays alone: Drum Kit, then WTS to Organ.
   When the active pack publishes Formant on Track 8, Track 8 stays locked to Formant. */
static void hub_step(int sel){
    if(cb_slot_number==7 && hub_track8_is_formant()){cb_slot_kind=8;return;}
    cb_slot_kind=1+cb_bound((int)cb_slot_kind-1+sel,6);
}
static void hub_choose(void){
    unsigned slot=cb_slot_number,kind=cb_slot_kind;
    if(slot<2 || slot>7 || kind<1 || kind>8)return;
    if(hub_track8_guard(slot,kind))return;
    if(direct.parts_parked){direct_status("Project unknown - parts parked");return;}
    if(slot==7 && hub_track8_is_formant()){hub_formant_open();return;}
    if(kind>7)return;
    hub_release();
    if(track_kind[slot-2]!=kind)hp_retire_local(slot);
    cb_assign_track(slot,kind);
    hub_focus=(uint8_t)slot;
    cb_focus_slot(slot,kind);
    if(kind==1)hub_kit_view();
    direct_status(hub_ready[kind]);
}
/* Track 2 held: the FM-1's picker, with no bridge token (SEL then switches on the FM-1). */
static void hub_t2_open(void){
    if(direct.parts_parked){direct_status("Project unknown - parts parked");return;}
    if(t2_pick_phase || !t2_pick_focus() || cb_track_fx || mixer_open || cb_arp_is_open() || vz_is_open())return;
    hub_release();track_two_capture_cancel();
    t2_pick_session=plat_usb_session();
    memset(t2_pick_token,0,sizeof t2_pick_token);
    t2_pick_choice=track_two_bass_armed;t2_pick_phase=T2_PICK_READY;cb_dirty=1;
}
static void hub_open(unsigned slot){
    unsigned kind=direct.parts_parked?0:track_kind[slot-2];
    cb_focus_slot(slot,0);       /* Choose engine, on the slot's engine while it has one */
    cb_slot_kind=kind>=1 && kind<=7?kind:2;
    cb_dirty=1;
}
static int hub_formant_event(unsigned status,unsigned key,unsigned v);
static int hpf_save_request(int rhythm);
static int hp_event(unsigned status,unsigned key,unsigned v);   /* hub-parts.h: the Note grid on Tracks 3-8 */
/* A Buddy Grid word that the bridge would answer; 1 when it is handled here. */
static int hub_event(unsigned status,unsigned key,unsigned v){
    if(status==0xaf && key==75 && v==1){
        if(!direct.bp_mask)hpf_save_request(1);
        return 1;   /* Buddy Grid SAVE/exit, not a native project write or bridge message */
    }
    if(hp_event(status,key,v))return 1;
    if(direct.parts_parked && status==0xa5 && !direct.bp_mask){
        if(direct.parts_parked==PARTS_QUEUED && !v && key>=24 && key<=48){
            unsigned k=key-24,bit=1u<<k;
            if(hub_pads&bit){
                hub_pads&=~bit;
                if(hub_focus)hub_pad_note(hub_focus,k,0);
            }
        }
        return 1;
    }
    if(hub_formant_event(status,key,v))return status==0xaf && key==119?0:1;   /* Formant / Track 8 guard */
    if(status==0xaf && key==119 && v>=9 && v<=15){
        unsigned slot=v==9?1:v-8;
        const unsigned same=slot==hub_focus;
        if(!same)hub_release();
        hub_focus=(uint8_t)slot;
        /* Buddy Grid names its track again after a restart (Go CR, hub-layout.h): the FM-1 roll of
           that track stays up, as it does over the bridge, instead of falling back to the engine page. */
        if(same && slot>=2 && cb_page==CB_ROLL && cb_slot_number==slot)return 0;
        if(slot==1){
            if(direct.parts_parked){direct_status("Project unknown - parts parked");return 0;}
            if(cb_slot_number!=1 || cb_slot_kind!=2 || cb_page!=CB_SYNTH){
                t2_pick_close();cb_track_fx=0;wts_focus=0;cb_select_take(TRACK_LOCAL);
                cb_slot_number=1;cb_slot_kind=2;cb_enter(CB_SYNTH);
            }
        }else if(hub_kind(slot)){
            cb_focus_slot(slot,track_kind[slot-2]);
            if(track_kind[slot-2]==1)hub_kit_view();
        }
        else{
            if(!(same && cb_page==CB_SLOT && cb_slot_number==slot))hub_open(slot);
            if(slot==7)hub_track8_focus_status();
        }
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
    if(status==0xa5 && (hub_focus==1 || hub_kind(hub_focus))){
        if(key==127){
            if(v==63 || v==65){hub_release();cb_keyboard_octave((int)cb_octave+(v==65?1:-1));}
        }else if(key>=24 && key<=48){
            unsigned k=key-24,bit=1u<<k;
            if(v && !(hub_pads&bit)){
                if(!hub_pads)hub_pads_at=(uint8_t)cb_octave;
                hub_pads|=bit;hub_pad_note(hub_focus,k,v);
            }else if(!v && (hub_pads&bit)){
                hub_pads&=~bit;hub_pad_note(hub_focus,k,0);
            }
        }
        return 1;
    }
    return 0;
}
