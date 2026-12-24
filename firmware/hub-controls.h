/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Grid's controls on the hub. The Mixer: the FM-1 hosts the Rhythm (a powered hub or a direct cable)
   and no laptop bridge runs, so the FM-1 answers what web/fm1-bridge.js answers over the
   bridge (docs/LAPTOP_FREE.md, tests/linked/test_hub_mixer_chain.py):
   - AF 95 1, the Mixer button tapped: open or close the Buddy Mixer.
   - AF 94 slot*8+ink: that slot's colour on the mixer.
   - Mixer open, AF 80+k (AF 96 for knob 1 and AF 111 for knob 2 on assigned synths): slot k's
     level. The kit's fader trims every native track from its saved Level (CC 29), like the
     bridge; FM-1 slots change the FM-1's own level.
   - Mixer open, AF 48+k (Mixer held while turning): slot k's pan, on a WTS slot only. Never
     falls through to a level or an editor.
   - Mixer open, AF 93 (a number button): closes the mixer, as the bridge's dashboard does.
   Mixer closed, AF 111 (Start) on an FM-1 Organ page: that organ's Rotor speed.
   AF 92 slot (Mixer held, Note tapped): the ARP of the slot in front, Track 2's WTS or a
   hub engine (hub-engines.h), never Resample.
   The kit: AF 56..66 its pad layout, AF 112 its state flags, AF 110 its bar count.
   With Formant on Track 8 (hub-formant.h) the kit trims Tracks 1-7, as the bridge does.
   While 08blunt.mod's beacon is live these words belong to Buddy Play, which reads them first. */
static int hub_mixer_live(void){return direct.connected;}
/* The rack the mixer draws from: the bridge sends it (SysEx 87); on the hub it comes from
   what the FM-1 holds itself. Slot 1 is the kit, 2 Track 2's WTS, 3-8 their engines. */
static void hub_mixer_forget(void){
    /* The next USB source must publish its own rack; keep engine patches
       and project RAM intact. A display revision is not source ownership. */
    memset(cb_rack,0,sizeof cb_rack);cb_rack_bridge=0;cb_rack_revision++;
    mixer_remote_mask=0;mixer_dirty=1;
}
static void hub_mixer_rack(void){
    if(!direct.connected || direct.bp_mask)return;
    unsigned changed=0,formant=hub_formant_owns(),remote=1u|(formant?128u:0u);
    for(unsigned i=0;i<8;i++){
        unsigned type=i==0?1u:direct.parts_parked?0u:
            i==1?(track_two_bass_armed?4u:2u):i==7 && formant?8u:track_kind[i-2];
        if(cb_rack[3*i]!=type){cb_rack[3*i]=(uint8_t)type;changed=1;}
    }
    if(mixer_remote_mask!=remote){mixer_remote_mask=(uint8_t)remote;changed=1;}
    if(changed){cb_rack_revision++;mixer_dirty=1;}
}
static int hub_mixer_trim(unsigned ch,unsigned percent){
    return cb_rack[3*ch]==8?direct_native_trim(7,8,percent):direct_native_trim(0,hf_state==2?7:8,percent);
}
/* The kit layout: Buddy Grid sends AF 56..66 in order (8 pad positions, shape, edit, save) on
   every change; the FM-1 shows it as the bridge's SysEx 63 does. hub-layout.h keeps the saved one
   and puts it back after Buddy Grid restarts. */
static uint8_t hub_layout[11],hub_layout_n;
static void hub_layout_seen(const uint8_t *l);   /* hub-layout.h */
static void hub_layout_kit_state(unsigned v);
static void hub_layout_last_pad(unsigned v);
static void hub_kit_layout(unsigned i,unsigned v){
    if(!i)hub_layout_n=0;
    if(i!=hub_layout_n)return;
    hub_layout[hub_layout_n++]=(uint8_t)v;
    if(i!=10)return;
    uint32_t mask=0;
    for(unsigned k=0;k<8;k++){if(hub_layout[k]>=32 || (mask&(1u<<hub_layout[k])))return;mask|=1u<<hub_layout[k];}
    if(hub_layout[8]>=5 || hub_layout[9]>8)return;
    cb_layout_shape=hub_layout[8];cb_layout_edit=hub_layout[9];memcpy(cb_kit_positions,hub_layout,8);cb_kit_dirty=1;
    hub_layout_seen(hub_layout);
    if(cb_layout_edit && cb_page!=CB_KIT)cb_enter(CB_KIT);
}
/* 1 when a Buddy Grid word was the Mixer's or the kit's. */
static int hub_mixer_event(unsigned status,unsigned key,unsigned v){
    if(status!=0xaf || !hub_mixer_live() || direct.bp_mask)return 0;
    if(key==95){if(v==1){hub_mixer_rack();mixer_toggle();}return 1;}
    if(key==94){
        if(v<64 && mixer_ink[v>>3]!=(v&7)){mixer_ink[v>>3]=(uint8_t)(v&7);mixer_dirty=1;}
        return 1;
    }
    if(key==92){   /* Mixer held + Note: the focused synth's ARP (SysEx 109 over the bridge) */
        unsigned kind=v==1?(track_two_bass_armed?4u:2u):v>=2 && v<=7 && v==hub_focus?(v==7 && hub_formant_owns()?8u:track_kind[v-2]):0u;
        if(kind && kind!=3)cb_arp_remote(v,kind);   /* cb_arp_remote checks the FM-1's own focus too */
        return 1;
    }
    if(key>=56 && key<=66){hub_kit_layout(key-56,v);return 1;}
    if(key==112){
        cb_kit_flags=(uint8_t)(v&15);cb_kit_dirty=1;
        /* This is accepted playing evidence even without realtime MIDI.
           16 is idle in the kit; 0 can just mean the player left its view. */
        if(v&8u)direct_playing_edge();
        hub_layout_kit_state(v);return 0;
    }
    if(key==116)hub_layout_last_pad(v);   /* the kit sound last played; the dock still reads it */   /* SysEx 62 over the bridge */
    if(key==110 && (v==1 || v==2)){  /* the kit's bar count, for the mixer's rack */
        if(cb_rack[1]!=v){cb_rack[1]=(uint8_t)v;cb_rack_revision++;mixer_dirty=1;}
        return 1;
    }
    if(mixer_open!=CB_OVERLAY_MIXER){
        /* Start on an FM-1 Organ page sets that organ's Rotor speed, as the bridge does (SysEx 101, or
           the slot's patch). Saving it with the project needs the bridge. */
        if(key==111 && v>0 && v<128 && cb_page==CB_ORGAN){
            unsigned o=organ_slot,speed=cb_bound((int)organ_speed[o]+(int)v-64,127);
            if(speed!=organ_speed[o]){organ_settings(o,organ_registration[o],speed);cb_dirty=1;}
            return 1;
        }
        return 0;
    }
    hub_mixer_rack();
    if(key>=48 && key<=55){
        if(v>0 && v<128)mixer_pan_turn(key-48,(int)v-64);
        return 1;
    }
    if((key>=80 && key<=87) || key==96 || key==111){
        unsigned slot=key==96?0:key==111?1:key-80;
        if(v>0 && v<128)mixer_turn(slot,(int)v-64);
        return 1;
    }
    if(key==93 && v<16){mixer_overlay(CB_OVERLAY_CLOSED);return 0;}
    return 0;
}

/* Double-tap Stop in Buddy Grid is the panic: the module sends All Notes Off (CC 123), which
   silences the FM-1 as it arrives. The bridge then sends it on every Rhythm channel too, which
   releases a held 303 or engine note on the Rhythm; on the hub the FM-1 does that. The module
   sends its word twice, so a second one within 100 ms sends nothing more. */
static uint16_t hub_panic_at;   /* plat_ms() of the last panic, low 16 bits, never 0 */
static void hub_panic_forget(void){hub_panic_at=0;}
static void hub_panic(void){
    if(!hub_mixer_live())return;
    uint16_t now=(uint16_t)(plat_ms()|1u);
    if(hub_panic_at && (uint16_t)(now-hub_panic_at)<100u)return;
    hub_panic_at=now; /* both words describe the same attempt, including refusal */
    hf_retired_keys|=hf_keys;
    if(plat_midi_out_room(TO_USB)<16){
        hf_panic_release();
        direct_status("USB busy - panic not sent");
        return;
    }
    for(unsigned ch=0;ch<16;ch++)plat_midi_send(11u|((0xb0u+ch)<<8)|(123u<<16),TO_USB);
    hf_notes_forget(); /* the accepted fanout already released these routes */
    direct_status("MIDI Panic: all notes off");
}
