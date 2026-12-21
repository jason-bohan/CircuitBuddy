/* SPDX-License-Identifier: MPL-2.0
 * Each explicitly selected native Rhythm sample track owns one held FM-1 key.
 * PRESETS finds every Buddy Play WAV in the loaded pack, then steps through them.
 * Snapshot its channel and pitch so release is independent of octave/settings.
 */
static struct { uint8_t key,pitch,channel; } bp_voice[8]; /* key is one-based */
static unsigned bp_mask,bp_previous,bp_pending;

static unsigned bp_count(unsigned bits){
    unsigned count=0;
    while(bits){bits&=bits-1;count++;}
    return count;
}
static unsigned bp_sounding(void){
    unsigned count=0;
    for(unsigned i=0;i<8;i++)count+=!!bp_voice[i].key;
    return count;
}
static void bp_send(unsigned cin,unsigned channel,unsigned key,unsigned value){
    plat_midi_send(cin | ((cin*16u+channel)<<8) | (key<<16) | (value<<24),TO_USB);
}
static int bp_release(unsigned keep){
    for(unsigned i=0;i<8;i++){
        unsigned key=bp_voice[i].key;
        if(!key || (keep&(1u<<(key-1))))continue;
        if(direct.connected){
            if(!plat_midi_out_room(TO_USB))return 0;
            bp_send(8,bp_voice[i].channel,bp_voice[i].pitch,0);
        }
        bp_voice[i].key=0;cb_dirty=1;
    }
    return 1;
}
static int bp_prepare(int poly){
    for(unsigned i=0;i<8;i++){
        unsigned bit=1u<<i;
        if(!(bp_mask&bit) || (direct.bp_prepared&bit))continue;
        if(plat_midi_out_room(TO_USB)<(poly?4u:1u))return 0;
        unsigned ch=direct.channels[i];
        bp_send(11,ch,8,direct.bp_slot);
        if(poly){
            bp_send(11,ch,12,1); /* Gated */
            bp_send(11,ch,15,0); /* Independent tails, no choke */
            bp_send(11,ch,16,0); /* Chromatic keyboard */
        }
        direct.bp_prepared|=bit;
    }
    return 1;
}
/* Step to the next preset found in this pack, wrapping. 0 if there is no other. */
static int bp_step(int delta){
    for(unsigned n=1;n<BP_NAMES;n++){
        unsigned k=(direct.bp_choice+(delta>0?n:BP_NAMES-n))%BP_NAMES;
        if(direct.bp_found[k]<128){direct.bp_choice=k;direct.bp_slot=direct.bp_found[k];return 1;}
    }
    return 0;
}
static const char *bp_name(void){
    return direct.bp_choice<BP_NAMES?bp_names[direct.bp_choice]:"Preset";
}
static void bp_input(int preset,uint32_t keys,int visible){
    unsigned live=direct.connected && direct.bp_mask && plat_ms()-direct.bp_last<1500u;
    unsigned fresh=keys & ~bp_previous;
    bp_previous=keys;
    if(!live || direct.bp_mask!=bp_mask || cb_page!=CB_BUDDY_PLAY){
        bp_pending=0;
        if(!bp_release(0))return;
        direct.bp_ready=0;
        bp_mask=live?direct.bp_mask:0;
    }
    if(!visible || direct.bp_ready!=2){
        bp_pending=0;
        if(!bp_release(0))return;
    }
    if(preset && live && visible && direct.job==DR_IDLE && !direct.quiet){
        if(!bp_release(0))return;
        if(direct.bp_ready==2 && cb_page==CB_BUDDY_PLAY && bp_step(preset)){
            /* Same pack and tracks: re-select the sample on each track. */
            direct.bp_prepared=0;direct.bp_ready=1;
            direct_status(bp_name());cb_dirty=1;
        }else{
            cb_enter(CB_BUDDY_PLAY);
            direct.bp_ready=0;
            direct_status("Finding presets in pack");
            direct_begin(DR_PLAY_SETTINGS);
        }
        fresh=0;
    }
    if(cb_page!=CB_BUDDY_PLAY || !visible)return;
    if(!live){
        if(direct.bp_shown){direct_status("Choose Rhythm tracks");direct.bp_shown=0;}
        return;
    }
    direct.bp_shown=1;
    unsigned poly=bp_mask&(bp_mask-1);
    if(direct.bp_ready==1){
        if(!bp_prepare(poly))return;
        direct.bp_ready=2;direct_status("Play FM-1 keys");cb_dirty=1;
    }
    if(direct.bp_ready!=2)return;
    bp_pending=(bp_pending & keys) | fresh;
    if(!bp_release(!poly && bp_pending?0:keys))return;
    for(unsigned i=0;i<8 && bp_pending;i++){
        if(!(bp_mask&(1u<<i)) || bp_voice[i].key)continue;
        if(!plat_midi_out_room(TO_USB))return;
        unsigned k=0;
        while(!(bp_pending&(1u<<k)))k++;
        if(!poly)while((bp_pending>>k)>1)k++; /* existing mono high-key priority */
        unsigned pitch=29+12*cb_octave+k,ch=direct.channels[i];
        bp_send(9,ch,pitch,cb_velocity[k]?cb_velocity[k]:96);
        bp_voice[i].key=k+1;bp_voice[i].pitch=pitch;bp_voice[i].channel=ch;
        bp_pending &= ~(1u<<k);cb_dirty=1;
    }
    /* A full chord keeps its voices. Extra keys need a new attack. */
    bp_pending=0;
}
