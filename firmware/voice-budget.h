/* SPDX-License-Identifier: MPL-2.0 */
/* Cross-engine voice budget (M3). docs/WORK_SPLIT.md "Audio budget (M3 software)".
 *
 * Bass (8 voices), FM (6) and Chord (12) are bounded by their own voice pools. The Organ
 * (8 voices on each of 7 lanes) and the WTS lanes (any held pitch on 6 lanes) are not, and
 * together they can ask for more than an audio block holds. Once per block, after every
 * engine has chosen its voices, this sums what is sounding in cost units (host cycles per
 * frame at -O2 -ffp-contract=off, measured by tests/firmware/audio_budget.c) and, while that is
 * over the budget, releases the oldest held Organ or WTS-lane voice. A stolen voice goes
 * through its engine's own release (Organ 18 ms, WTS the same fade as a note-off), so it
 * ends without a click, and the next note-on of that key plays it again. A stolen voice
 * still fading is not counted against the budget, so one overload never steals twice.
 *
 * VB_BUDGET: 70 % of the 256-frame block is 5,714 of the 8,163 device cycles a frame at
 * 360 MHz. Planning the device at twice the host's cycles leaves 2,857 host cycles for the
 * worst block, which ran up to 1.4 times this model's cost on the host. Tune it from the
 * bench (plat_cpu_pct on the phone's STATUS), not from the host. */
#define VB_BUDGET 2000u
#define VB_BASE 100u          /* the render with nothing sounding: chorus, mixer, meter */
#define VB_WTS 16u            /* one primary WTS voice */
#define VB_UNISON_PAIR (2u*VB_WTS) /* two optional detuned voices */
#define VB_WTS_LANE 25u       /* one sounding WTS lane's chorus and filter */
#define VB_WTS_VOICE 20u      /* one voice on a WTS lane */
#define VB_BASS 80u
#define VB_FM 50u
#define VB_CHORD 12u
#define VB_ORGAN_LANE 40u     /* one awake Organ lane's drawbar glide and cabinet */
#define VB_ORGAN 24u          /* one sounding Organ voice */
#define VB_TAKE 10u           /* one playing Resample take */
#define VB_KIT 12u            /* one active Drum Kit voice */

/* Per voice: when its gate opened (the block count, 16 bits: a note held past six minutes may be
 * misjudged as newer, nothing worse) and two flags. About 1.7 KB in all. */
enum { VB_GATE=1, VB_STOLEN=2 };
static unsigned vb_enabled=1,vb_budget=VB_BUDGET,vb_steals,vb_cost_now;
static uint16_t vb_tick,vb_organ_age[ORGAN_LANES][ORGAN_VOICES],vb_wts_age[6][75];
static uint32_t vb_organ_token[ORGAN_LANES][ORGAN_VOICES];
static uint8_t vb_organ_flags[ORGAN_LANES][ORGAN_VOICES],vb_wts_flags[6][75];

/* A voice's bookkeeping for this block; returns 1 if it is sounding and stolen (still fading). */
static unsigned vb_track(uint8_t *flags,uint16_t *age,unsigned gate,unsigned opened,unsigned sounding){
    if(opened){*age=vb_tick;*flags=VB_GATE;}
    else *flags=(uint8_t)((*flags&VB_STOLEN)|(gate?VB_GATE:0));
    if(!sounding){*flags=0;return 0;}
    return (*flags&VB_STOLEN)!=0;
}

/* Account for the base instruments first; return the headroom for optional inserts. */
static unsigned vb_block(unsigned primary){
    unsigned cost=VB_BASE+primary*VB_WTS+bass_active_count*VB_BASS+fm_active_count*VB_FM+chord_active_count*VB_CHORD+kit_active()*VB_KIT;
    unsigned fading=0;   /* voices this budget stole that are still in their release */
    vb_tick++;
    for(unsigned s=0;s<TRACK_COUNT;s++)if(track_clips[s].playing)cost+=VB_TAKE;
    for(unsigned s=0;s<ORGAN_LANES;s++){
        if(organ_awake[s])cost+=VB_ORGAN_LANE;
        for(unsigned v=0;v<ORGAN_VOICES;v++){
            const OrganVoice *o=&organ_lanes[s].voices[v];
            unsigned opened=o->held && (!(vb_organ_flags[s][v]&VB_GATE) || o->token!=vb_organ_token[s][v]);
            unsigned sounding=o->held || o->envelope>0;
            vb_organ_token[s][v]=o->token;
            fading+=VB_ORGAN*vb_track(&vb_organ_flags[s][v],&vb_organ_age[s][v],o->held,opened,sounding);
            if(sounding)cost+=VB_ORGAN;
        }
    }
    for(unsigned l=0;l<6;l++){
        const struct track_wts *w=&track_wts[l];
        unsigned lane=w->tail;   /* (last block's; a lane that starts now counts by its voices) */
        for(unsigned p=0;p<75;p++){
            unsigned gate=w->voices[p].velocity || wts_live[l+1][p];
            unsigned sounding=gate || w->voices[p].level>.0001f;
            fading+=VB_WTS_VOICE*vb_track(&vb_wts_flags[l][p],&vb_wts_age[l][p],gate,
                                          gate && !(vb_wts_flags[l][p]&VB_GATE),sounding);
            if(sounding){cost+=VB_WTS_VOICE;lane=1;}
        }
        if(lane)cost+=VB_WTS_LANE;
    }
    vb_cost_now=cost;
    /* Oldest first: find the longest-held gate, then take every voice that opened in that block
     * (in scan order) until the sum fits, so a burst costs a few scans, not one per steal. */
    while(vb_enabled && cost-fading>vb_budget){
        unsigned oldest=0,found=0;
        for(unsigned s=0;s<ORGAN_LANES;s++)for(unsigned v=0;v<ORGAN_VOICES;v++){
            unsigned held=(uint16_t)(vb_tick-vb_organ_age[s][v]);
            if((vb_organ_flags[s][v]&(VB_GATE|VB_STOLEN))==VB_GATE && (!found || held>oldest)){oldest=held;found=1;}
        }
        for(unsigned l=0;l<6;l++)for(unsigned p=0;p<75;p++){
            unsigned held=(uint16_t)(vb_tick-vb_wts_age[l][p]);
            if((vb_wts_flags[l][p]&(VB_GATE|VB_STOLEN))==VB_GATE && (!found || held>oldest)){oldest=held;found=1;}
        }
        if(!found)break;   /* only bounded engines are left: they fit by construction */
        const uint16_t age=(uint16_t)(vb_tick-oldest);
        for(unsigned s=0;s<ORGAN_LANES && cost-fading>vb_budget;s++)for(unsigned v=0;v<ORGAN_VOICES && cost-fading>vb_budget;v++)
            if((vb_organ_flags[s][v]&(VB_GATE|VB_STOLEN))==VB_GATE && vb_organ_age[s][v]==age){
                organ_lanes[s].voices[v].held=0;vb_organ_flags[s][v]=VB_STOLEN;fading+=VB_ORGAN;vb_steals++;
            }
        for(unsigned l=0;l<6 && cost-fading>vb_budget;l++)for(unsigned p=0;p<75 && cost-fading>vb_budget;p++)
            if((vb_wts_flags[l][p]&(VB_GATE|VB_STOLEN))==VB_GATE && vb_wts_age[l][p]==age){
                track_wts[l].voices[p].velocity=0;wts_live[l+1][p]=0;
                vb_wts_flags[l][p]=VB_STOLEN;fading+=VB_WTS_VOICE;vb_steals++;
            }
    }
    /* Don't spend the headroom created by a steal: those notes are still fading. */
    return !vb_enabled ? WU_LIMIT : cost<vb_budget ? (vb_budget-cost)/VB_UNISON_PAIR : 0;
}
