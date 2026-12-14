/* SPDX-License-Identifier: MPL-2.0 */
#include "mixer-levels.h"
#define BASS_SLOTS 7 /* six assignable tracks plus the standalone engine */
#define BASS_VOICES 8
struct bass_patch {uint8_t cutoff,resonance,poly,arp;};
struct bass_lane {
    struct bass_patch patch;
    uint8_t keys[75],owners[75],velocity[75],count;
    unsigned origin;
};
static struct bass_lane bass_lane[BASS_SLOTS];
static unsigned bass_slot=6,bass_clock_steps,bass_pulses,bass_last_clock,bass_clock_seen,bass_restart;
static unsigned bass_start_pending;
static float bass_period=5512.5f; /* sixteenth at 120 BPM, in audio frames */
static void bass_note(unsigned slot,unsigned pitch,unsigned velocity,unsigned owner){
    if(slot>=BASS_SLOTS || pitch<29 || pitch>103)return;
    struct bass_lane *l=&bass_lane[slot];unsigned p=pitch-29,n=l->count;
    if(velocity){if(!n)l->origin=bass_clock_steps;l->owners[p]|=owner;l->velocity[p]=velocity;}
    else{l->owners[p]&=~owner;if(l->owners[p])return;}
    unsigned i=0;while(i<n && l->keys[i]!=p)i++;
    if(i<n){for(;i+1<n;i++)l->keys[i]=l->keys[i+1];n--;}
    if(velocity)l->keys[n++]=p;
    l->count=n;
}
static void bass_release(unsigned owner){
    for(unsigned s=0;s<BASS_SLOTS;s++)for(unsigned p=0;p<75;p++)
        if(bass_lane[s].owners[p]&owner)bass_note(s,p+29,0,owner);
}
static void bass_downbeat(void){
    bass_clock_steps=0;bass_restart++;
    for(unsigned s=0;s<BASS_SLOTS;s++)bass_lane[s].origin=0;
}
static void bass_clock(unsigned status){
    if(status==250){bass_pulses=0;bass_start_pending=1;bass_downbeat();return;}
    if(status==252){bass_clock_seen=0;bass_start_pending=0;return;}
    if(status!=248)return;
    unsigned now=plat_ms(),delta=now-bass_last_clock;
    if(bass_clock_seen && delta>=8 && delta<=100)bass_period+=(delta*264.6f-bass_period)*.12f;
    bass_last_clock=now;bass_clock_seen=1;
    if(!(bass_pulses++%6)){
        /* The first Clock after Start is the downbeat. Re-anchor its gate
         * even if a late first pulse left time for a local step. */
        if(bass_start_pending){bass_start_pending=0;bass_downbeat();}
        else bass_clock_steps++;
    }
}

struct bass_voice {unsigned slot,pitch;float level,phase,sub,low,band,increment,target,g,damp;};
static struct bass_voice bass_voices[BASS_VOICES];
static unsigned bass_active[BASS_VOICES],bass_active_count;
static void bass_block(uint32_t frames){
    static unsigned last_step,last_restart;
    static float elapsed;
    unsigned external=bass_clock_seen && plat_ms()-bass_last_clock<500;
    if(last_restart!=bass_restart){elapsed=0;last_restart=bass_restart;}
    if(external){if(last_step!=bass_clock_steps)elapsed=0;}
    else if(elapsed>=bass_period){elapsed-=bass_period;bass_clock_steps++;}
    last_step=bass_clock_steps;
    unsigned step=bass_clock_steps,used=0;
    unsigned slots[BASS_VOICES],pitches[BASS_VOICES],targets[BASS_VOICES];
    for(unsigned s=0;s<BASS_SLOTS && used<BASS_VOICES;s++){
        struct bass_lane *l=&bass_lane[s];unsigned n=l->count;if(!n)continue;
        if(l->patch.arp){
            unsigned age=step>=l->origin?step-l->origin:step;
            unsigned idx=age%n;
            if(l->patch.arp==2)idx=n-1-idx;
            if(l->patch.arp==3 && n>1){idx=age%(2*n-2);if(idx>=n)idx=2*n-2-idx;}
            unsigned p=0;
            for(;p<75;p++)if(l->owners[p] && idx--==0)break;
            if(p<75){slots[used]=s;pitches[used]=p;targets[used++]=elapsed<bass_period*.73f?l->velocity[p]:0;}
        }else{
            unsigned voices=l->patch.poly?4:1;
            for(unsigned j=0;j<n && j<voices && used<BASS_VOICES;j++){
                unsigned p=l->keys[n-1-j];slots[used]=s;pitches[used]=p;targets[used++]=l->velocity[p];
            }
        }
    }
    elapsed+=frames;
    unsigned reserved=0,match[BASS_VOICES];
    for(unsigned i=0;i<used;i++){
        match[i]=BASS_VOICES;
        for(unsigned v=0;v<BASS_VOICES;v++)if(bass_voices[v].slot==slots[i]+1 && bass_voices[v].pitch==pitches[i]){
            match[i]=v;reserved|=1u<<v;break;
        }
    }
    for(unsigned v=0;v<BASS_VOICES;v++)bass_voices[v].target=0;
    for(unsigned i=0;i<used;i++){
        unsigned v=match[i];
        if(v==BASS_VOICES){
            for(unsigned k=0;k<BASS_VOICES;k++)if(!(reserved&(1u<<k)) &&
               (v==BASS_VOICES || bass_voices[k].level<bass_voices[v].level))v=k;
            reserved|=1u<<v;bass_voices[v]=(struct bass_voice){0};
            bass_voices[v].slot=slots[i]+1;bass_voices[v].pitch=pitches[i];
            bass_voices[v].increment=cb_inc[pitches[i]]/256.0f;
        }
        struct bass_voice *voice=&bass_voices[v];
        struct bass_patch patch=bass_lane[slots[i]].patch;
        float cut=patch.cutoff/127.0f;
        voice->g=.012f+.57f*cut*cut;voice->damp=1.7f-1.43f*patch.resonance/127.0f;
        voice->target=targets[i]/127.0f;
    }
    bass_active_count=0;
    for(unsigned v=0;v<BASS_VOICES;v++)if(bass_voices[v].target || bass_voices[v].level>.0001f)
        bass_active[bass_active_count++]=v;
    else if(!(reserved&(1u<<v)))bass_voices[v].slot=0;
}
static float bass_sample(void){
    float sum=0;
    for(unsigned i=0;i<bass_active_count;i++){
        struct bass_voice *v=&bass_voices[bass_active[i]];
        v->level+=(v->target-v->level)*(v->target?.006f:.003f);
        v->phase+=v->increment;if(v->phase>=1){v->phase-=1;v->sub=1-v->sub;}
        float raw=.68f*(2*v->phase-1)+.32f*(2*v->sub-1);
        v->low+=v->g*v->band;v->band+=v->g*(raw-v->low-v->damp*v->band);
        sum+=.22f*v->level*mixer_gain[v->slot+1]*v->low;
    }
    return sum;
}
