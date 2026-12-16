/* SPDX-License-Identifier: MPL-2.0
 * Laptop-free FM-1 keyboard for the paired native Buddy Play panel module.
 * CC8 and notes go to the channel reported by the Rhythm settings reply.
 */
static unsigned bp_note, bp_channel, bp_lane, bp_previous, bp_pending;
static unsigned bp_send(unsigned cin,unsigned channel,unsigned key,unsigned value){
    if(!plat_midi_out_room(TO_USB))return 0;
    plat_midi_send(cin | ((cin*16u+channel)<<8) | (key<<16) | (value<<24), TO_USB);
    return 1;
}
static int bp_release(void){
    if(bp_note && direct.connected && !bp_send(8,bp_channel,bp_note,0))return 0;
    if(bp_note)cb_dirty=1;
    bp_note=0;
    return 1;
}
static void bp_input(int preset,uint32_t keys,int visible){
    unsigned live=direct.connected && direct.bp_lane && plat_ms()-direct.bp_last<1500u;
    unsigned fresh=keys & ~bp_previous;
    bp_previous=keys;
    if(!live || direct.bp_lane!=bp_lane || cb_page!=CB_BUDDY_PLAY){
        bp_pending=0;
        if(!bp_release())return;
        direct.bp_ready=0;
        bp_lane=live?direct.bp_lane:0;
    }
    if(!visible || direct.bp_ready!=2){
        bp_pending=0;
        if(!bp_release())return;
    }
    if(preset && live && visible && direct.job==DR_IDLE && !direct.quiet){
        if(!bp_release())return;
        cb_enter(CB_BUDDY_PLAY);
        direct.bp_ready=0;
        direct_status("Finding Blunt on card");
        direct_begin(DR_PLAY_SETTINGS);
        fresh=0;
    }
    if(cb_page!=CB_BUDDY_PLAY || !visible)return;
    if(!live){
        if(direct.bp_shown){direct_status("Choose Rhythm track"); direct.bp_shown=0;}
        return;
    }
    direct.bp_shown=1;
    if(direct.bp_ready==1){
        if(!bp_send(11,direct.channels[bp_lane-1],8,direct.bp_slot))return;
        bp_channel=direct.channels[bp_lane-1];direct.bp_ready=2;
        direct_status("Play FM-1 keys");cb_dirty=1;
    }
    if(direct.bp_ready!=2)return;
    bp_pending=(bp_pending & keys) | fresh;
    /* The native sample track is monophonic. A later press steals the key.
       Remember its pitch so OCT changes never strand its note-off. */
    static uint32_t owner;
    if(bp_note && (!(keys&owner) || bp_pending) && !bp_release())return;
    if(bp_pending){
        unsigned k=0;while((bp_pending>>k)>1)++k;
        unsigned pitch=29+12*cb_octave+k;
        if(bp_send(9,bp_channel,pitch,cb_velocity[k]?cb_velocity[k]:96)){
            bp_note=pitch;owner=1u<<k;bp_pending=0;cb_dirty=1;
        }
    }
}
