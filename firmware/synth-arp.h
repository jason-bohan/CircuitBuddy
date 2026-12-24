/* SPDX-License-Identifier: MPL-2.0 */
/* Live FM-1 keys and the Rhythm split keyboard share one chord per instrument.
 * Sequence notes retain their own engine owner and never enter this chord. */
struct synth_arp_lane {
    uint8_t slot,kind,mode,held[2][75],count,sounding;
    unsigned origin,step,restart,gate_end;
};
static struct synth_arp_lane synth_arps[10]; /* WTS 2, rack 3–8, local Chord/FM/Organ */

static struct synth_arp_lane *synth_arp_lane(unsigned slot,unsigned kind){
    if(kind!=2 && (kind<5 || kind>8))return 0;
    if(slot==1 && kind==2)return &synth_arps[0];
    if(slot>=2 && slot<=7)return &synth_arps[slot-1];
    if(slot==8 && kind>=5 && kind<=7)return &synth_arps[7+kind-5];
    return 0;
}
static int synth_arp_assigned(unsigned slot,unsigned kind){
    if(!synth_arp_lane(slot,kind))return 0;
    if(slot==1 || slot==8)return 1;
    if(kind==8)return formant_available && !track_kind[slot-2] &&
        (cb_rack_bridge?cb_rack[slot*3]==8:(cb_slot_number==slot && cb_slot_kind==8));
    return track_kind[slot-2]==kind;
}
static unsigned synth_arp_mode(unsigned slot,unsigned kind){
    const struct synth_arp_lane *l=synth_arp_lane(slot,kind);
    return l && l->kind==kind?l->mode:0;
}
static unsigned synth_arp_velocity(const struct synth_arp_lane *l,unsigned p){
    return l->held[0][p]?l->held[0][p]:l->held[1][p];
}
static void synth_arp_output(const struct synth_arp_lane *l,unsigned pitch,unsigned velocity){
    unsigned lane=l->slot-2; /* Local picker slot 8 maps to engine lane 6. */
    switch(l->kind){
    case 2:wts_live[l->slot-1][pitch-29]=velocity;break;
    case 5:chord_note(lane,pitch,velocity,1);break;
    case 6:fm_note(lane,pitch,velocity,1);break;
    case 7:organ_key(lane,pitch,velocity,1);break;
    case 8:{
        if(hub_formant_arp_output(pitch,velocity))break;
        uint8_t m[]={240,125,67,66,109,l->slot,8,pitch,velocity,247};
        plat_sysex_send(m,sizeof m);break;
    }}
}
static void synth_arp_gate_off(struct synth_arp_lane *l){
    if(l->sounding)synth_arp_output(l,l->sounding,0);
    l->sounding=0;
}
static void synth_arp_step(struct synth_arp_lane *l){
    synth_arp_gate_off(l);
    unsigned n=l->count;
    if(!n)return;
    unsigned age=bass_clock_steps-l->origin,index=age%n;
    if(l->mode==2)index=n-1-index;
    if(l->mode==3 && n>1){index=age%(2*n-2);if(index>=n)index=2*n-2-index;}
    for(unsigned p=0;p<75;p++){
        unsigned velocity=synth_arp_velocity(l,p);
        if(!velocity)continue;
        if(index){index--;continue;}
        l->sounding=p+29;synth_arp_output(l,l->sounding,velocity);break;
    }
    l->gate_end=plat_ms()+(unsigned)(bass_period*(0.73f/44.1f));
    l->step=bass_clock_steps;l->restart=bass_restart;
}
static void synth_arp_update(void){
    for(unsigned i=0;i<10;i++){
        struct synth_arp_lane *l=&synth_arps[i];
        if(!l->mode || !l->count)continue;
        if(l->restart!=bass_restart)l->origin=0;
        if(l->restart!=bass_restart || l->step!=bass_clock_steps)synth_arp_step(l);
        else if(l->sounding && (int32_t)(plat_ms()-l->gate_end)>=0)synth_arp_gate_off(l);
    }
}
static void synth_arp_dry(struct synth_arp_lane *l,int enable){
    for(unsigned p=0;p<75;p++){
        unsigned velocity=synth_arp_velocity(l,p);
        if(velocity)synth_arp_output(l,29+p,enable?velocity:0);
    }
}
static void synth_arp_reset(struct synth_arp_lane *l){
    if(l->mode)synth_arp_gate_off(l);
    else if(l->count)synth_arp_dry(l,0);
    memset(l,0,sizeof *l);
}
/* Release only the old Track 2 chord. Keep its arp setting for WTS's return. */
static void synth_arp_park_primary(void){
    struct synth_arp_lane *l=&synth_arps[0];
    if(l->mode)synth_arp_gate_off(l);
    else if(l->count)synth_arp_dry(l,0);
    memset(l->held,0,sizeof l->held);
    l->count=0;
}
static int synth_arp_set(unsigned slot,unsigned kind,unsigned mode){
    if(mode>3 || !synth_arp_assigned(slot,kind))return 0;
    struct synth_arp_lane *l=synth_arp_lane(slot,kind);
    if(l->kind!=kind){synth_arp_reset(l);l->kind=kind;l->slot=slot;}
    if(l->mode==mode)return 1;
    if(l->mode)synth_arp_gate_off(l);else synth_arp_dry(l,0);
    l->mode=mode;l->origin=bass_clock_steps;
    if(mode)synth_arp_step(l);else synth_arp_dry(l,1);
    return 1;
}
static void synth_arp_key(unsigned slot,unsigned kind,unsigned pitch,unsigned velocity,unsigned hand){
    struct synth_arp_lane *l=synth_arp_lane(slot,kind);
    if(!l || pitch<29 || pitch>103 || velocity>127 || hand>1)return;
    if(slot==1 && track_two_bass_armed && velocity)return;
    if(l->kind!=kind){
        if(!velocity)return;
        synth_arp_reset(l);l->kind=kind;l->slot=slot;
    }
    unsigned p=pitch-29,was=synth_arp_velocity(l,p);
    l->held[hand][p]=velocity;
    unsigned now=synth_arp_velocity(l,p);
    if(!was && now)l->count++;
    if(was && !now)l->count--;
    if(!l->mode){
        if(was!=now)synth_arp_output(l,pitch,now);
    }else if(!was && now && l->count==1){
        l->origin=bass_clock_steps;synth_arp_step(l);
    }else if(l->sounding==pitch && !now)synth_arp_gate_off(l);
}
static void synth_arp_release(unsigned hand){
    for(unsigned i=0;i<10;i++){
        struct synth_arp_lane *l=&synth_arps[i];
        if(!l->count)continue;
        for(unsigned p=0;p<75;p++)if(l->held[hand][p])synth_arp_key(l->slot,l->kind,p+29,0,hand);
    }
}
