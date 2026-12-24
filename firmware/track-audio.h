#include "mixer-levels.h"
/* One block table per Resample track. Only occupied blocks consume PCM RAM.
 * Indices 0..5 are assignable tracks, 6 is the standalone sampler.
 * Allocation and publication run on the UI thread before audio sees a count. */
#define TRACK_COUNT 7u
#define TRACK_LOCAL 6u
#define TRACK_BLOCK 128u
#define TRACK_PAGES (CB_FRAMES/TRACK_BLOCK)
/* 383, not 384: one block (5.8 ms) went to Buddy Play's layer takes (#639, direct-rhythm.h). */
#define TRACK_POOL 383u
/* Reference to a verified own WAV: slot+1, size LE24, CRC LE32.
 * High bit of size byte 2 is RAM-only pending recall. No binding survives
 * replacing the PCM (track_begin). Fits the existing spare RAM region. */
#define TAKE_REF_BYTES 8u
#define TAKE_REF_PENDING 128u
struct track_clip {
    uint16_t pages[TRACK_PAGES], reserved, revision;
    volatile unsigned frames;
    float position,stride,gain;
    volatile unsigned playing;
    uint8_t ref[TAKE_REF_BYTES];
};
static struct track_clip track_clips[TRACK_COUNT] PLAT_SPARE;
static int16_t track_pcm[TRACK_POOL][TRACK_BLOCK] PLAT_POOL;
static uint8_t track_used[TRACK_POOL];
static unsigned track_focus=TRACK_LOCAL,track_serial=1,track_capture,track_kind[6];
#define cb_take_count (track_clips[track_focus].frames)
static unsigned track_free(unsigned slot){
    unsigned available=track_clips[slot].reserved;
    for(unsigned i=0;i<TRACK_POOL;i++)available+=!track_used[i];
    return available>TRACK_PAGES?CB_FRAMES:available*TRACK_BLOCK;
}
static void track_shrink(unsigned slot,unsigned pages){
    struct track_clip *c=&track_clips[slot];
    while(c->reserved>pages)track_used[c->pages[--c->reserved]]=0;
}
static void track_begin(unsigned slot,unsigned frames){
    struct track_clip *c=&track_clips[slot];
    c->playing=0;c->frames=0;memset(c->ref,0,sizeof c->ref);
    unsigned need=(frames+TRACK_BLOCK-1)/TRACK_BLOCK;
    track_shrink(slot,need);
    for(unsigned i=0;c->reserved<need && i<TRACK_POOL;i++)
        if(!track_used[i]){track_used[i]=1;c->pages[c->reserved++]=i;}
    track_serial=track_serial%16383+1;c->revision=track_serial;
}
static int16_t *track_at(unsigned slot,unsigned frame){
    return &track_pcm[track_clips[slot].pages[frame/TRACK_BLOCK]][frame%TRACK_BLOCK];
}
static void track_trigger(unsigned slot,unsigned pitch,unsigned velocity){
    struct track_clip *c=&track_clips[slot];if(!c->frames || !velocity)return;
    c->position=0;c->stride=.5f*fm_exp2f(((int)pitch-60)/12.0f);
    c->gain=.65f*velocity/(127.0f*32768.0f);c->playing=1;
}
static float track_sample(void){
    float mix=0;
    for(unsigned s=0;s<TRACK_COUNT;s++){
        struct track_clip *c=&track_clips[s];if(!c->playing)continue;
        unsigned at=(unsigned)c->position;
        if(at>=c->frames){c->playing=0;continue;}
        int a=*track_at(s,at),b=at+1<c->frames?*track_at(s,at+1):a;
        mix+=(a+(b-a)*(c->position-at))*c->gain*mixer_gain[s+2];c->position+=c->stride;
    }
    return mix;
}

/* Extra wavetable lanes each keep their own oscillator envelopes and chorus line.
 * The primary oscillator remains available to the standalone keys and native lane. */
struct track_wts_patch {unsigned scan,chorus,tone;};
static struct track_wts_patch track_wts_patch[7];
static unsigned wts_focus;
/* Zero follows the lane patch. A locked voice holds its value through release. */
static uint8_t wts_hit_scan[7][75];
static float wts_wave(float phase,float table,unsigned lock){
    if(lock)table=(lock-1)*(7.f/127.f);
    unsigned a=(unsigned)table,b=a<7?a+1:7,x=(unsigned)phase,y=(x+1)&127;
    float t=phase-x;
    float va=cb_shapes[a][x]+t*(cb_shapes[a][y]-cb_shapes[a][x]);
    float vb=cb_shapes[b][x]+t*(cb_shapes[b][y]-cb_shapes[b][x]);
    return va+(table-a)*(vb-va);
}
struct track_wts_voice {float phase,level;uint8_t velocity;};
struct track_wts {
    struct track_wts_voice voices[75];
    uint8_t active[75];unsigned count,tail,delay_i;
    float delay[512],scan,lfo,filter,coef;
};
static struct track_wts track_wts[6];
static void wts_block(void){
    for(unsigned lane=0;lane<6;lane++){
        struct track_wts *w=&track_wts[lane];
        w->count=0;
        for(unsigned i=0;i<75;i++){
            struct track_wts_voice *v=&w->voices[i];
            if(v->velocity || v->level>.0001f || wts_live[lane+1][i])
                w->active[w->count++]=i;
        }
        if(w->count)w->tail=512;
        if(w->tail)w->coef=1-fm_exp2f(-6.2831853f*(3000+9000*track_wts_patch[lane+1].tone/127.f)/30568.f);
    }
}
/* drag_lane/drag: Tape Drag (wts-tape-drag.h) scales the read speed of WTS lane drag_lane (1..6 here). */
static void wts_sample(const float *increments,unsigned drag_lane,float drag,float *left,float *right){
    for(unsigned lane=0;lane<6;lane++){
        struct track_wts *w=&track_wts[lane];if(!w->tail)continue;
        struct track_wts_patch patch=track_wts_patch[lane+1];
        w->scan+=(patch.scan-w->scan)*.004f;
        float table=w->scan*(7.f/127.f),mono=0;
        const float speed=drag_lane==lane+1?drag:1.f;
        for(unsigned j=0;j<w->count;j++){
            unsigned pitch=w->active[j];
            struct track_wts_voice *v=&w->voices[pitch];
            unsigned vel=wts_live[lane+1][pitch]?wts_live[lane+1][pitch]:v->velocity;
            float goal=vel/127.f;v->level+=(goal-v->level)*(vel?.004f:.0015f);
            mono+=mixer_gain[lane+2]*wts_wave(v->phase,table,wts_hit_scan[lane+1][pitch])*v->level*(.14f/128.f);
            v->phase+=increments[pitch]*speed;if(v->phase>=128)v->phase-=128;
        }
        static const float rates[]={.513f,.513f,.863f,9.75f};
        w->lfo+=rates[patch.chorus]/44100;if(w->lfo>=1)w->lfo-=1;
        float sweep=(4*fm_fabsf(w->lfo-.5f)-1)*(patch.chorus==3?8.82f:81.36f);
        w->filter+=(mono-w->filter)*w->coef;w->delay[w->delay_i]=w->filter;
        if(patch.chorus){
            float pos=w->delay_i+512.f-154.57f;
            float l=pos-sweep,r=pos+sweep;unsigned i=(unsigned)l,k=(unsigned)r;
            *left+=mixer_pan_l[lane]*(mono*.76f+.44f*(w->delay[i&511]+(l-i)*(w->delay[(i+1)&511]-w->delay[i&511])));
            *right+=mixer_pan_r[lane]*(mono*.76f+.44f*(w->delay[k&511]+(r-k)*(w->delay[(k+1)&511]-w->delay[k&511])));
        }else{*left+=mono*mixer_pan_l[lane];*right+=mono*mixer_pan_r[lane];}
        w->delay_i=(w->delay_i+1)&511;if(!w->count)--w->tail;
    }
}
